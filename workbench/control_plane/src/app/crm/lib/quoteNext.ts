/**
 * quoteNext: the press of "Make the next version" and of "Copy to a deal" (CRX 10g-5, task 7298).
 *
 * Owning spec: `project-docs/specs/crm_complete.md` §16 10g. No React here. `QuoteNext.tsx` draws it.
 *
 * The rules:
 *
 * 1. **The gateway compares.** It gives both drafts, with the old prices and with the prices of
 *    today. This file sends which one the member took, and no price.
 * 2. **Look, then make.** The write names the drafts that the member saw. When a price changed
 *    meanwhile, nothing is made, and the member sees the new numbers first.
 * 3. **One press makes one quote.** Each request of a press has the same key. After a lost answer,
 *    "Try again" looks first, and the look gives the quote that the key made. Such a press stays
 *    in `lost`, one for each target. So a closed dialog, a closed card or another deal in between
 *    brings no second quote. A change of the account or of the organization drops it.
 * 4. **The press is kept before its write goes out**, because the card can close meanwhile. When the
 *    quote comes and no card is there to say so, the press stays. The next look then says so.
 *
 * Fence: `quoteNext.test.ts`.
 */

import { dayKey } from "@/components/timeline/days";
import type { SearchHit } from "@/components/ui/SearchPicker";
import { accountHasLeft, onAccountLeave } from "@/lib/accountLeave";
import { failureWords } from "@/lib/failureWords";

import { CrmError, listRecords } from "./api";
import { lookNext, makeNext, type Changed, type DraftLine, type NextDraft, type NextPress, type Quote } from "./quotes";
import { isClear } from "./quoteStore";

export type NextKind = "next" | "copy";

export type NextState = {
  /** The open dialog, or null. */
  kind: NextKind | null;
  /** The deal that gets the copy. */
  deal: SearchHit | null;
  busy: "look" | "make" | null;
  draft: NextDraft | null;
  /** Why there is no new quote, or why the numbers show again. */
  words: string;
  /** "Try again" can mend it. */
  again: boolean;
  /** The last copy, for the way to it. */
  copied: { deal: SearchHit; version: number; earlier: boolean } | null;
};

export const NEXT_FIRST: NextState = { kind: null, deal: null, busy: null, draft: null, words: "", again: false, copied: null };

export const NEXT_SAVE_FIRST = "Save the quote first. Then make the next version, or copy it.";
export const LOOK_FAILED = "Could not compare the prices with today. Try again.";
export const NEXT_FAILED = "The quote was not made. Try again.";
export const NEXT_UNSURE = "The server did not answer, so the new quote may be there already. Try again. That never makes a second quote.";
/** Under the buttons, after the dialog closed. */
export const NEXT_CLOSED = "The server did not answer, so the new quote may be there already. Press the same button again to see it. That never makes a second quote.";
export const NEXT_DOUBT = "Your first press may have made the quote.";
export const NOT_AS_SHOWN = "Something changed after we showed these numbers, so nothing was made. Look at the new numbers.";
export const NEXT_OUT = "You are signed out. Sign in again in a new tab, then try again here.";
export const NEXT_NO_RIGHT = "Your account cannot make quotes now. Ask an admin of the CRM.";
export const NEXT_GONE = "This quote or the deal is not in your CRM now. Somebody deleted it.";
export const NEXT_LEFT = "This browser moved to another account, so no quote can be made here. Reload the page.";

/** The gateway reads the key first. So this refusal proves that the key made no quote. */
const MADE_NOTHING = ["copy_other_currency", "quote_not_as_shown", "too_many_quotes", "idem_key_used", "quote_replaced"];

function refusalWords(error: CrmError): string {
  if (error.status === 401) return NEXT_OUT;
  if (error.status === 403) return NEXT_NO_RIGHT;
  if (error.status === 404) return NEXT_GONE;
  return failureWords(error, NEXT_FAILED);
}

/**
 * A press that the page keeps. `out`: its writes with no answer yet. `doubt`: its quote can be there,
 * and no card said so. `landed`: a write made the quote after its card closed.
 */
type Kept = { press: NextPress; out: number; doubt: boolean; landed: boolean };
/** By the old quote and the deal that gets the new one. */
let lost = new Map<string, Kept>();
let owner = { member: "", org: "" };

/**
 * Whose presses these are. Another member or another organization starts with none. An access read
 * that failed names nobody, so an empty value changes nothing.
 */
export function bindPresses(member: string | undefined, org: string | undefined): void {
  const now = { member: member || owner.member, org: org || owner.org };
  if ((owner.member && now.member !== owner.member) || (owner.org && now.org !== owner.org)) lost = new Map();
  owner = now;
}
onAccountLeave(() => {
  lost = new Map();
});

export type NextStore = {
  get: () => NextState;
  subscribe: (listener: () => void) => () => void;
  /** Open the dialog. The next version compares at once, and a copy asks for the deal first. */
  start: (kind: NextKind) => void;
  /** The deal of the copy. Another deal is another press. */
  pick: (deal: SearchHit | null) => void;
  /** The answer of the member: the prices that the new quote takes. */
  make: (prices: "old" | "new") => Promise<void>;
  /** Look again, with the same key. */
  again: () => Promise<void>;
  /** Close the dialog. It does nothing while a quote is on its way. */
  close: () => void;
};

/**
 * @param quoteId the old quote.
 * @param told `arrived` gets the next version. `replaced`: somebody else made one, so the old quote reads again.
 */
export function createNextStore(quoteId: string, told: { arrived: (quote: Quote) => void; copied: () => void; replaced: () => void }): NextStore {
  let state = NEXT_FIRST;
  let press: NextPress | null = null;
  const target = (deal?: string) => `${quoteId}:${deal ?? ""}`;
  const keptFor = (deal?: string) => lost.get(target(deal))?.press;
  /** What the page keeps of this press. Another card can have a newer press for the same target. */
  const kept = () => {
    const found = press && lost.get(target(press.deal_id));
    return found && found.press.idem_key === press?.idem_key ? found : undefined;
  };
  const inDoubt = () => kept()?.doubt === true;
  const drop = () => press && kept() && lost.delete(target(press.deal_id));
  /** The gateway said that this key made no quote. A write that is still on its way can make one. */
  const madeNothing = () => {
    const own = kept();
    if (own && own.out > 0) own.doubt = own.landed = false;
    else drop();
  };
  /** An answer of an older look changes nothing. */
  let turn = 0;
  const listeners = new Set<() => void>();
  const set = (patch: Partial<NextState>) => {
    state = { ...state, ...patch };
    for (const listener of listeners) listener();
  };
  const fresh = (deal?: SearchHit): NextPress => ({ idem_key: crypto.randomUUID(), today: dayKey(new Date()), ...(deal ? { deal_id: deal.id } : {}) });

  /** *earlier*: a look found the quote, so an older press made it. */
  const done = (quote: Quote, earlier = false) => {
    const { deal } = state;
    const own = kept();
    if (listeners.size > 0) drop();
    // No card draws this store, so the member does not know of the quote yet.
    else if (own) own.doubt = own.landed = true;
    press = null;
    set({ ...NEXT_FIRST, copied: deal ? { deal, version: quote.version, earlier } : null });
    if (deal) told.copied();
    else told.arrived(quote);
  };

  const failed = (error: unknown, writing = false) => {
    const own = kept();
    if (!isClear(error) || error.status === 408) {
      if (writing && own) own.doubt = true;
      return set({ busy: null, draft: null, words: inDoubt() ? NEXT_UNSURE : LOOK_FAILED, again: true });
    }
    if (error.code === "idem_key_used") drop();
    else if (error.status === 422 || MADE_NOTHING.includes(error.code ?? "")) madeNothing();
    // A plain refusal proves nothing about an older write with this key.
    else if (writing && own && own.out === 0 && !own.doubt) drop();
    if (error.code === "quote_replaced") {
      press = null;
      set(NEXT_FIRST);
      return told.replaced();
    }
    if (error.code === "idem_key_used" && press) press = { ...press, idem_key: crypto.randomUUID() };
    const words = refusalWords(error);
    set({ busy: null, draft: null, words: inDoubt() ? `${NEXT_DOUBT} ${words}` : words, again: ![403, 404].includes(error.status) && error.code !== "copy_other_currency" });
  };

  const look = async (words = ""): Promise<void> => {
    if (!press) return;
    if (accountHasLeft()) return set({ busy: null, draft: null, words: NEXT_LEFT, again: false });
    const mine = ++turn;
    // A dialog can stay open over midnight, and the gateway takes the day of now only.
    press = { ...press, today: dayKey(new Date()) };
    set({ busy: "look", draft: null, words, again: false });
    const landed = kept()?.landed;
    try {
      const { made, draft } = await lookNext(quoteId, press);
      if (turn !== mine) return;
      if (made) return done(made, true);
      // The quote was there before this look, so somebody deleted it.
      if (landed) madeNothing();
      set({ busy: null, draft });
    } catch (error) {
      if (turn === mine) failed(error);
    }
  };

  return {
    get: () => state,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    start: (kind) => {
      if (state.busy) return;
      // After a lost answer the same press goes on, so a new look at the dialog makes no second quote.
      if (kind === "copy" && state.deal && inDoubt()) {
        set({ kind, copied: null });
        return void look();
      }
      press = kind === "next" ? keptFor() ?? fresh() : null;
      set({ ...NEXT_FIRST, kind });
      void look();
    },
    pick: (deal) => {
      if (state.busy === "make") return;
      turn++;
      press = deal ? keptFor(deal.id) ?? fresh(deal) : null;
      set({ deal, busy: null, draft: null, words: "", again: false });
      void look();
    },
    make: async (prices) => {
      const { draft } = state;
      if (!press || !draft || state.busy) return;
      if (accountHasLeft()) return set({ words: NEXT_LEFT, draft: null, again: false });
      // The map of this moment: the account can change before the answer.
      const mine = lost;
      const own = kept() ?? { press, out: 0, doubt: false, landed: false };
      mine.set(target(press.deal_id), own);
      // The gateway gives the quote of the first write, so the prices of this answer are not in it.
      const earlier = own.out > 0 || own.landed;
      own.out++;
      set({ busy: "make", words: "" });
      let made: Quote;
      try {
        made = await makeNext(quoteId, press, draft, prices);
      } catch (error) {
        own.out--;
        // A look under the next account must not carry a key of this one.
        if (lost !== mine) return set({ busy: null, draft: null, words: NEXT_LEFT, again: false });
        if (error instanceof CrmError && error.code === "quote_not_as_shown") {
          madeNothing();
          return look(NOT_AS_SHOWN);
        }
        return failed(error, true);
      }
      own.out--;
      done(made, earlier);
    },
    again: () => (state.busy ? Promise.resolve() : look()),
    close: () => {
      if (state.busy === "make") return;
      turn++;
      if (inDoubt()) set({ kind: null, busy: null, draft: null, words: NEXT_CLOSED, again: false });
      else {
        press = null;
        set(NEXT_FIRST);
      }
    },
  };
}

// ── What the comparison shows ──────────────────────────────────────────────

export type Difference = { at: number; name: string; gone: boolean; changed: Changed[]; old: Item; now: Item };
type Item = Extract<DraftLine, { kind: "item" }>;

/** The lines that differ, in their order. Each value is of the gateway. */
export function differences(draft: NextDraft): Difference[] {
  return draft.notes.flatMap((note, at) => {
    const [old, now] = [draft.old.lines[at], draft.new.lines[at]];
    if (old?.kind !== "item" || now?.kind !== "item" || (!note.gone && note.changed.length === 0)) return [];
    return [{ at, name: old.name || old.sku || "A product", gone: note.gone, changed: note.changed, old, now }];
  });
}

/** The deals that a search finds. The gateway shows only those that this member can open. */
export async function findDeals(query: string, not: string): Promise<SearchHit[]> {
  const q = query.trim();
  if (!q) return [];
  const { rows } = await listRecords("deals", { q, page_size: 10 });
  return rows
    .filter((row) => row.id !== not)
    .map((row) => ({ id: String(row.id), name: String(row.name ?? ""), hint: typeof row.organization_name === "string" ? row.organization_name : undefined }));
}
