/**
 * quoteStore: the open quote of a deal, as a form (CRX 10g-2, task 7295).
 *
 * Owning spec: `project-docs/specs/crm_complete.md` §16 10g.
 *
 * It holds the press of "Make a quote", the open quote and what the member typed, with no
 * React. `RecordSheet` holds one store for each deal, so a look at another tab of the deal
 * keeps the unsaved lines. `RecordQuotes.tsx` and `QuoteEditor.tsx` draw it.
 *
 * The rules:
 *
 * 1. **The gateway owns each number.** A save sends the product, the quantity and the
 *    discount. Nothing here works out a price, a line sum or a subtotal.
 * 2. **One press makes one quote.** A press gets one new key. A lost answer keeps the press,
 *    and "Try again" sends the same one, so a second quote never comes. A plain refusal ends
 *    the press. After a lost answer, only a refusal that proves that the key made no quote does.
 * 3. **The gateway checks each field.** Its 422 names one place, and the message draws there.
 *    Two local checks stay: a discount is a percentage, and the quote has a date.
 * 4. **A failure never drops typed text.** A save that somebody else overtook (409
 *    `quote_changed`) keeps the form, and the member picks which version stays.
 * 5. **A save with no clear answer may have landed** (`unsure`). The form then counts as not
 *    saved. The next save gets a 409, reads the quote, and sees its own lines in it.
 * 6. **An answer belongs to the form that asked.** The member can close a quote while its save
 *    runs. The late answer then changes nothing on the screen, and only the list reads again.
 *
 * 7. **A download ends the changes of a quote** (10g-3). It takes the saved quote only. Nobody types
 *    while it runs, and after it the page shows the quote as the gateway holds it.
 *
 * Fence: `quoteStore.test.ts`.
 */

import { accountHasLeft } from "@/lib/accountLeave";
import { failureWords } from "@/lib/failureWords";

import { CrmError, TRY_AGAIN } from "./api";
import type { Gate } from "./quotePlace";
import * as api from "./quotes";
import {
  discountBp,
  discountText,
  MAX_LINES,
  PARTY_KEYS,
  TERM_KEYS,
  type FromTemplate,
  type LineBody,
  type NewQuote,
  type Party,
  type PartyKey,
  type Quote,
  type QuoteBody,
  type TermKey,
  type Terms,
} from "./quotes";
import type { CatalogProduct } from "./prices";

/** One line of the form. Each value is text, as typed. `id` is null until a save stores the line. */
export type LineDraft = {
  key: string;
  id: string | null;
  kind: "item" | "section" | "note";
  product_id: string | null;
  sku: string | null;
  name: string | null;
  unit: string | null;
  /** The words of a section or a note. */
  text: string;
  qty: string;
  /** The percentage as typed: "7.5". */
  discount: string;
  /** The member pressed "Use today's price". The next save reads that price. */
  today: boolean;
  /** The customer may add this product. It is in no sum of the quote (10j-1). */
  optional: boolean;
};

export type QuoteDraft = {
  /** The quote that this form belongs to. A save of another quote never sends it. */
  quote_id: string;
  quote_date: string;
  valid_until: string;
  bill_to: Party;
  ship_to: Party;
  /** The member turned the tax sum off. It counts only for a quote that has a `tax`. */
  tax_off: boolean;
  /** The own words of the quote. They count only for a quote that has `terms`. */
  terms: Terms;
  lines: LineDraft[];
};

export type Refusal = "invalid" | "conflict" | "fault" | "blocked";

export type QuoteFormState = {
  /** The press of "Make a quote". `unsure`: no clear answer came, so "Try again" sends it again. */
  making: "idle" | "running" | "unsure" | "refused";
  makingText: string;
  /**
   * The template of the last press has products that are gone. The screen shows each of these names, and
   * the member can go on with `from`, which leaves them out.
   */
  gone: { from: FromTemplate; names: string[] } | null;
  /** The quote that the list opens now. The list stays until the answer is there. */
  opening: string | null;
  /**
   * A quote that waits in the list, because the member went on to something else (`openGate`).
   * `made`: it is new. `failed`: the words, when the read of it failed.
   */
  ready: { id: string; version: number | null; made: boolean; form: boolean; failed: string | null } | null;
  /** The quote in the place of the Overview, or the one that did not open there. */
  openId: string | null;
  openFailed: string | null;
  /** The quote as the gateway holds it, as this page last read it. */
  saved: Quote | null;
  draft: QuoteDraft | null;
  /** The message of each bad place: `quote_date`, `bill_to.pin`, `lines`, or `<line key>.qty`. */
  errors: Record<string, string>;
  refusal: Refusal | null;
  refusalText: string;
  /** It goes up at each refused field, so the form moves the focus to it. */
  invalidCount: number;
  /**
   * After a 409: the stored quote, the lines of the form that it does not have, and if this member saved it.
   * `terms`: its new terms that this member did not change here, so each of them stays (`termsOver`).
   */
  conflict: { current: Quote; gone: number; mine: boolean; terms: TermKey[] } | null;
  saving: boolean;
  unsure: boolean;
  /**
   * The download of the open quote. `words`: why there is no file. `mend`: who mends it. `details` is an admin
   * in Settings. `load` is a read of the version that somebody saved meanwhile. `save` is one more save of the same
   * values, which works the tax out again.
   */
  download: { running: boolean; words: string; mend: "details" | "load" | "save" | null };
  /** It goes up as the member loads that version, so the title takes the focus. */
  loads: number;
  /** Words for the list about a quote that is not open. They stay until the member saw the list with them. */
  told: string;
};

export const SAVE_UNSURE =
  "The server did not answer, so the save may have landed. What you typed is still here. Try again to make sure.";
export const SAVE_FAILED = "Not saved. What you typed is still here. Try again.";
export const CHANGED = "Not saved. This quote changed after you opened it.";
export const CHANGED_UNREAD =
  "Not saved. This quote changed after you opened it, and we cannot read the new version now. What you typed is still here. Try again.";
export const SIGNED_OUT = "Not saved. You are signed out. Sign in again in a new tab, then save here. What you typed is still here.";
export const NO_RIGHT = "Not saved. Your account cannot change quotes now. Ask an admin of the CRM. What you typed is still here.";
export const GONE =
  "Not saved. This quote is not in your CRM now. Somebody deleted it, or its deal. Copy what you need before you leave.";
export const ACCOUNT_LEFT =
  "Not saved. This browser moved to another account. Copy what you need, then reload the page.";
export const MAKE_LEFT = "This browser moved to another account, so no quote can be made here. Reload the page.";
/** After a lost answer, the server refused the same press. */
export const MAKE_DOUBT = "Your first press may have made a quote. Look in the list, or try again.";
export const MAKE_DOUBT_OUT = "Your first press may have made a quote. You are signed out. Sign in again in a new tab, then try again here.";
export const MAKE_DOUBT_MIRROR = "Your first press may have made a quote. Look in the list. Zoho owns this CRM now, so no new quote can come here.";
export const PRODUCT_GONE = "This product is not in your Products now. Remove this line, or add another product.";
export const PRODUCT_GONE_TODAY = "This product is not in your Products now, so it has no price of today. Press Cancel to keep the old price, or remove this line.";
export const OTHER_QUOTE = "Not saved. This form belongs to another quote. Copy what you need, then open the quote again.";
export const LINE_IS_NEW =
  "Not saved yet. Your last save landed without the line that you put back. That line now gets the price of today. Save again to add it.";
export const ISSUED =
  "Not saved. Somebody downloaded this quote, so it does not change now. Copy what you need, then open the quote again and make the next version.";
export const replacedWords = (version: number) =>
  `Not saved. Version ${version} takes the place of this quote, so it does not change now. Copy what you need, then open version ${version} in the list.`;
export const NO_DATE = "Choose the date of the quote.";
export const BAD_DISCOUNT = "Write a percentage from 0 to 100, with at most two decimals.";

export const FIRST: QuoteFormState = {
  making: "idle",
  makingText: "",
  gone: null,
  opening: null,
  ready: null,
  openId: null,
  openFailed: null,
  saved: null,
  draft: null,
  errors: {},
  refusal: null,
  refusalText: "",
  invalidCount: 0,
  conflict: null,
  saving: false,
  unsure: false,
  download: { running: false, words: "", mend: null },
  loads: 0,
  told: "",
};

let last = 0;
const newKey = () => `line${++last}`;

const party = (from: Partial<Party> | undefined): Party =>
  Object.fromEntries(PARTY_KEYS.map((k) => [k, from?.[k] ?? ""])) as Party;

const termsOf = (quote: Quote): Terms => Object.fromEntries(TERM_KEYS.map((k) => [k, quote.terms?.[k] ?? ""])) as Terms;

/** The form of a stored quote. A line keeps the key that *keys* gives it, so the focus stays in it. */
export function draftOf(quote: Quote, keys: readonly string[] = []): QuoteDraft {
  return {
    quote_id: quote.id,
    quote_date: quote.quote_date,
    valid_until: quote.valid_until ?? "",
    bill_to: party(quote.bill_to),
    ship_to: party(quote.ship_to),
    tax_off: quote.tax?.off ?? false,
    terms: termsOf(quote),
    lines: quote.lines.map((line, n) => {
      const base = { ...BLANK_LINE, key: keys[n] ?? newKey(), id: line.id, kind: line.kind };
      if (line.kind !== "item") return { ...base, text: line.text };
      return {
        ...base,
        product_id: line.product_id,
        sku: line.sku,
        name: line.name,
        unit: line.unit,
        qty: line.qty,
        discount: discountText(line.discount_bp),
        optional: line.optional ?? false,
      };
    }),
  };
}

const BLANK_LINE: Omit<LineDraft, "key" | "kind"> = {
  id: null,
  product_id: null,
  sku: null,
  name: null,
  unit: null,
  text: "",
  qty: "",
  discount: "",
  today: false,
  optional: false,
};

/** The values of a form, to compare two of them. The name of a product is no value of a save. */
const plain = (d: QuoteDraft) =>
  JSON.stringify([
    d.quote_date,
    d.valid_until,
    d.tax_off,
    TERM_KEYS.map((k) => d.terms[k]),
    PARTY_KEYS.map((k) => [d.bill_to[k], d.ship_to[k]]),
    d.lines.map((l) => [l.id, l.kind, l.kind === "item" ? [l.product_id, l.qty, discountBp(l.discount) ?? l.discount, l.today, l.optional] : l.text]),
  ]);

/** The form holds something that is not known to be saved. */
export function isDirty(state: QuoteFormState): boolean {
  if (!state.saved || !state.draft) return false;
  return state.unsure || state.conflict !== null || plain(state.draft) !== plain(draftOf(state.saved));
}

/** The words with no hidden mark and no run of spaces, so a cleaned text equals its source. */
const loose = (text: string) => text.replace(/[\u200B\u200E\u200F\u2060\uFEFF\u202A-\u202E\u2066-\u2069]/g, "").replace(/[\s\p{Cc}]+/gu, " ").trim();
const code = (text: string) => loose(text).replace(/[ -]/g, "").toUpperCase();
const number = (text: string) => text.trim().replace(/^0+(?=\d)/, "").replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");

/** *quote* holds what *sent* asked for: the save landed, and only its answer was lost. */
export function holds(quote: Quote, sent: QuoteDraft): boolean {
  const same = (a: Party, b: Party) =>
    PARTY_KEYS.every((k) => (k === "gstin" ? code(a[k]) === code(b[k]) : loose(a[k]) === loose(b[k])));
  const got = draftOf(quote);
  return (
    got.quote_date === sent.quote_date &&
    got.valid_until === sent.valid_until &&
    same(got.bill_to, sent.bill_to) &&
    same(got.ship_to, sent.ship_to) &&
    (!quote.tax || got.tax_off === sent.tax_off) &&
    (!quote.terms || TERM_KEYS.every((k) => loose(got.terms[k]) === loose(sent.terms[k]))) &&
    got.lines.length === sent.lines.length &&
    got.lines.every((a, n) => {
      const b = sent.lines[n];
      if (a.kind !== b.kind || (b.id !== null && a.id !== b.id)) return false;
      if (a.kind !== "item") return loose(a.text) === loose(b.text);
      return a.product_id === b.product_id && number(a.qty) === number(b.qty) && discountBp(a.discount) === discountBp(b.discount) && a.optional === b.optional;
    })
  );
}

function bodyOf(saved: Quote, draft: QuoteDraft): QuoteBody {
  return {
    updated_at: saved.updated_at,
    quote_date: draft.quote_date,
    valid_until: draft.valid_until || null,
    bill_to: draft.bill_to,
    ship_to: draft.ship_to,
    ...(saved.tax ? { tax_off: draft.tax_off } : {}),
    ...(saved.terms ? { terms: draft.terms } : {}),
    lines: draft.lines.map((l): LineBody => {
      const id = l.id === null ? {} : { id: l.id };
      if (l.kind !== "item") return { ...id, kind: l.kind, text: l.text };
      return {
        ...id,
        ...(l.product_id ? { product_id: l.product_id } : {}),
        kind: "item",
        qty: l.qty.trim(),
        discount_bp: discountBp(l.discount) ?? 0,
        use_today_price: l.today,
        ...(saved.optional_count === undefined ? {} : { optional: l.optional }),
      };
    }),
  };
}

/** The gateway answered this on purpose, so the write did not land. A bare 502 or a lost line did not say. */
export function isClear(error: unknown): error is CrmError {
  return error instanceof CrmError && (error.status < 500 || typeof error.detail?.code === "string");
}

export const TEMPLATE_GONE = "Your CRM does not have these products of the template now:";
const GONE_NO_NAME = "A product with no name";
/** The gateway reads the template after the key, so none of these comes for a key that made a quote. */
const TEMPLATE_REFUSALS = ["template_not_found", "template_product_gone", "template_unreadable"];

/** What *error* says about products that are gone: the next press, which keeps the ids of before, and the names. */
function goneOf(press: NewQuote, error: unknown): QuoteFormState["gone"] {
  if (!press.template_id || !(error instanceof CrmError) || error.code !== "template_product_gone") return null;
  const said = (Array.isArray(error.detail?.products) ? error.detail.products : []) as { product_id?: unknown; sku?: unknown; name?: unknown }[];
  const gone = said.filter((p): p is { product_id: string; sku?: string; name?: string } => typeof p?.product_id === "string");
  if (!gone.length) return null;
  return {
    from: { template_id: press.template_id, without_gone: [...new Set([...(press.without_gone ?? []), ...gone.map((p) => p.product_id)])] },
    names: gone.map((p) => p.name || p.sku || GONE_NO_NAME),
  };
}

/** This refusal proves that the key of the press made no quote. The gateway reads the key before the cap. */
const madeNothing = (error: CrmError, press: NewQuote) =>
  // A gateway of before the templates refuses the body itself, and it does not look for the key.
  (error.status === 422 && !(press.template_id && !error.code)) || ["too_many_quotes", "idem_key_used", ...TEMPLATE_REFUSALS].includes(error.code ?? "");

/** What the member does next, when the gateway refused a press whose first answer got lost. */
const doubtWords = (error: CrmError) =>
  error.status === 401 ? MAKE_DOUBT_OUT : error.code === "mirror_mode_quote" ? MAKE_DOUBT_MIRROR : MAKE_DOUBT;

/** Why there is no file. */
function downloadWords(error: unknown): string {
  if (!isClear(error)) return api.DOWNLOAD_UNSURE;
  if (error.status === 401) return api.DOWNLOAD_OUT;
  if (error.status === 403) return api.DOWNLOAD_NO_RIGHT;
  if (error.status === 404) return api.DOWNLOAD_GONE;
  return failureWords(error, api.DOWNLOAD_FAILED);
}

export type Undo = () => boolean;

export type QuoteStore = {
  get: () => QuoteFormState;
  subscribe: (listener: () => void) => () => void;
  /**
   * A press of "Make a quote". It opens the new quote. A press while one runs does nothing, and
   * a press after no clear answer sends the same press again.
   */
  make: (currency: string, gate?: Gate, from?: FromTemplate) => Promise<void>;
  /** The same press again, after no clear answer. */
  makeAgain: (gate?: Gate) => Promise<void>;
  /** Read a quote and open it. *gate* says at the answer if the member still waits for it. *version* names it in words. */
  open: (id: string, gate?: Gate, version?: number | null) => Promise<void>;
  /** Make the PDF of the open quote and save the file. A form with unsaved changes gets words, and no request goes out. */
  download: () => Promise<void>;
  /** After a download that found a newer version: show that version. A form that changed meanwhile stays. */
  loadNew: () => Promise<void>;
  /** The next version of the open quote is there, so it takes the place of that one on the screen. */
  arrive: (quote: Quote, from: string) => void;
  /** Something else changed the quotes of the deal: read the list again. */
  reread: () => void;
  /** The quote is gone, so the list offers it no more. */
  forget: (id: string) => void;
  /** Back to the list. The caller asked about unsaved lines first. */
  close: () => void;
  /** The quote that the member just closed, once. The list gives its row the focus. */
  takeBack: () => string | null;
  setDay: (name: "quote_date" | "valid_until", value: string) => void;
  setParty: (side: "bill_to" | "ship_to", name: PartyKey, value: string) => void;
  setTaxOff: (off: boolean) => void;
  /** Only an admin does this. The gateway refuses it from another member. */
  setTerm: (name: TermKey, value: string) => void;
  setLine: (key: string, patch: Partial<Pick<LineDraft, "text" | "qty" | "discount" | "today" | "optional">>) => void;
  /** Add a line at the end. It gives the key of the line, or null when the quote is full. */
  addItem: (product: CatalogProduct) => string | null;
  addText: (kind: "section" | "note") => string | null;
  move: (key: string, step: 1 | -1) => void;
  /** Remove a line. The undo puts it back, and answers false when the form moved on. */
  remove: (key: string) => Undo;
  /** Save the form. It throws an `Error` with plain words when it did not land. */
  save: () => Promise<void>;
  /** After a 409: save the form over the version of the other member. */
  keepMine: () => Promise<void>;
  /** After a 409: show their version. The undo gives the typed form back. */
  takeTheirs: () => Undo;
  /** Who the member is now, and how the list of the deal reads again. */
  bind: (me: string | null, changed: () => void) => void;
};

/**
 * The store of the quotes of the deal *dealId*. `bind` gives it the address of the member, which
 * tells a save of this page from one of somebody else.
 */
export function createQuoteStore(dealId: string): QuoteStore {
  let state = FIRST;
  let me: string | null = null;
  let changed = () => {};
  let press: NewQuote | null = null;
  /** An answer of this press got lost, so its quote can be there. */
  let doubt = false;
  let closed: string | null = null;
  /** The form on the screen, by number. An answer and an undo of an older form change nothing. */
  let form = 0;
  /** What went out with no clear answer. The gateway may hold any of these. */
  let unanswered: QuoteDraft[] = [];
  /** `told` came while a quote was open or on its way, so the member did not see it yet. */
  let unseen = false;
  const listeners = new Set<() => void>();
  const set = (patch: Partial<QuoteFormState>) => {
    state = { ...state, ...patch };
    for (const listener of listeners) listener();
  };

  /** The part of `told` that a fresh state keeps. */
  const keep = () => (unseen ? { told: state.told } : {});
  /** Add *words* to `told`. Older words that nobody saw stay in front. */
  const withWords = (words: string) => (unseen && state.told ? `${state.told} ${words}` : words);
  const tell = (words: string) => {
    const told = withWords(words);
    unseen = state.openId !== null || state.opening !== null || state.making === "running";
    set({ told });
  };

  const show = (quote: Quote) => {
    form++;
    unanswered = [];
    // A press with no clear answer stays, so the list still offers "Try again".
    const waits = press === null ? {} : { ...making() };
    const ready = state.ready?.id === quote.id ? null : state.ready;
    set({ ...FIRST, ...waits, ...keep(), loads: state.loads, ready, openId: quote.id, saved: quote, draft: draftOf(quote) });
  };

  /** The last press of "Make a quote" has its own life beside the form. */
  const making = () => ({ making: state.making, makingText: state.makingText, gone: state.gone });

  /** A press of "Make a quote" ended with no form, so the member sees the list. An open quote hides it still. */
  const listStays = () => {
    if (state.openId === null && state.opening === null) unseen = false;
  };

  const send = async (gate: Gate = () => "open") => {
    if (press === null || state.making === "running") return;
    if (accountHasLeft()) return set({ making: "refused", makingText: MAKE_LEFT, gone: null });
    const at = form;
    const asked = press;
    set({ making: "running", makingText: "", gone: null, told: "" });
    try {
      const quote = await api.makeQuote(dealId, asked);
      press = null;
      const may = form === at ? gate() : "away";
      if (may === "open") show(quote);
      else {
        listStays();
        set({ making: "idle", ready: { id: quote.id, version: quote.version, made: true, form: may === "form", failed: null } });
      }
    } catch (error) {
      // A refusal below 500 ends the press. After anything else, the quote can be there.
      const answered = isClear(error) && error.status !== 408;
      const refused = error instanceof CrmError && error.status < 500 && error.status !== 408 && (!doubt || madeNothing(error, asked));
      // One sentence only: "it was not made" and "it may be there" do not stand together.
      const gone = refused ? goneOf(asked, error) : null;
      const words = gone ? TEMPLATE_GONE : !answered ? api.MAKE_UNSURE : refused || !doubt ? failureWords(error, api.MAKE_FAILED) : doubtWords(error);
      if (refused) press = null;
      else if (!answered) doubt = true;
      listStays();
      set({ making: refused ? "refused" : "unsure", makingText: words, gone });
    } finally {
      changed();
    }
  };

  /**
   * An edit clears the message of its own place only. A message that goes away by another edit hides
   * a value that the gateway refused. The last day depends on both dates, and the message of a whole
   * line on each value of that line. The reason of the last refusal goes with the last message.
   */
  const edit = (draft: QuoteDraft, clears: (place: string) => boolean) => {
    if (state.download.running) return;
    const errors = Object.fromEntries(Object.entries(state.errors).filter(([place]) => !clears(place)));
    const mended = state.refusal === "invalid" && Object.keys(errors).length === 0;
    set({ draft, errors, ...(mended ? { refusal: null, refusalText: "" } : {}) });
  };

  const add = (line: Omit<LineDraft, "key">): string | null => {
    const { draft } = state;
    if (!draft || draft.lines.length >= MAX_LINES || state.download.running) return null;
    const key = newKey();
    edit({ ...draft, lines: [...draft.lines, { ...line, key }] }, () => false);
    return key;
  };

  const refuse = (refusal: Refusal, words: string, patch: Partial<QuoteFormState> = {}) => {
    set({ saving: false, refusal, refusalText: words, ...patch });
    return new Error(words);
  };
  const invalid = (place: string, words: string) =>
    refuse("invalid", `Not saved. ${words}`, { errors: { [place]: words }, invalidCount: state.invalidCount + 1 });

  /** `lines.3.qty` as the place of the form: `<key of that line>.qty`. */
  const placeOf = (field: string, sent: QuoteDraft): string => {
    const found = /^lines\.(\d+)(?:\.(\w+))?$/.exec(field);
    if (!found) return field;
    const line = sent.lines[Number(found[1])];
    if (!line) return "lines";
    const part = { qty: "qty", discount_bp: "discount", text: "text" }[found[2] ?? ""];
    return `${line.key}.${part ?? "line"}`;
  };

  /** A form that showed no tick holds no choice, so the stored one stays. Else a later save turns the GST on again. */
  const taxOff = (now: QuoteDraft, quote: Quote) => (state.saved?.tax ? now.tax_off : draftOf(quote).tax_off);

  /**
   * The terms of the form over *quote*. A word that the member did not change here is the one of *quote*. Most members
   * may not change a term, so their old words would stop the save.
   */
  const termsOver = (now: QuoteDraft, quote: Quote): Terms => {
    const [was, is] = [state.saved && termsOf(state.saved), termsOf(quote)];
    return Object.fromEntries(TERM_KEYS.map((k) => [k, !state.saved?.terms || now.terms[k] === was?.[k] ? is[k] : now.terms[k]])) as Terms;
  };
  /** A form of a gateway that gave no mark holds no choice, so the stored mark stays. */
  const markOver = (line: LineDraft, stored: boolean | undefined) => (state.saved?.optional_count === undefined ? stored ?? false : line.optional);

  /**
   * The save of *sent* is in the gateway as *quote*. Words that came during the save stay. True:
   * a product line lost its stored price, because an Undo put it back after that save went out.
   */
  const landed = (quote: Quote, sent: QuoteDraft): boolean => {
    const clean = draftOf(quote, sent.lines.map((l) => l.key));
    const now = state.draft ?? clean;
    const stored = new Map(clean.lines.map((l) => [l.key, l]));
    const asked = new Set(sent.lines.filter((l) => l.today).map((l) => l.key));
    const draft =
      now === sent
        ? clean
        : {
            ...now,
            tax_off: taxOff(now, quote),
            terms: state.saved?.terms ? now.terms : clean.terms,
            lines: now.lines.map((l) => {
              const is = stored.get(l.key);
              // The gateway refuses the id of a line that it dropped. Such a line goes in as a new one.
              if (!is) return l.id === null ? l : { ...l, id: null, today: false };
              return { ...l, id: is.id, name: is.name, sku: is.sku, unit: is.unit, today: l.today && !asked.has(l.key), optional: markOver(l, is.optional) };
            }),
          };
    const renewed = now.lines.some((l) => l.kind === "item" && l.id !== null && !stored.has(l.key));
    unanswered = [];
    set({ saving: false, saved: quote, draft, errors: {}, refusal: null, refusalText: "", conflict: null, unsure: false, download: FIRST.download });
    return renewed;
  };

  /** Somebody saved after this page read. It returns when that was a save of this page, so the caller goes on. */
  const overtaken = async (id: string, at: number): Promise<void> => {
    let current: Quote;
    try {
      current = await api.readQuote(id);
    } catch (error) {
      if (form !== at) return;
      if (error instanceof CrmError && error.status === 404) throw refuse("blocked", GONE);
      throw refuse("fault", CHANGED_UNREAD);
    }
    if (form !== at) return;
    const mine = me !== null && current.updated_by?.toLowerCase() === me.toLowerCase();
    const ours = me === null || mine ? unanswered.find((sent) => holds(current, sent)) : undefined;
    if (ours) {
      // The price of that line changes, so the member sees it before a save takes it.
      if (landed(current, ours)) throw refuse("blocked", LINE_IS_NEW);
      return;
    }
    const kept = new Set(current.lines.map((l) => l.id));
    // Somebody downloaded it, so no version of this form can land.
    if (current.issued_at) throw refuse("blocked", ISSUED, { unsure: false });
    if (current.replaced_by) throw refuse("blocked", replacedWords(current.replaced_by.version), { unsure: false });
    const gone = (state.draft?.lines ?? []).filter((l) => l.id !== null && !kept.has(l.id)).length;
    unanswered = [];
    const [was, is, typed] = [state.saved && termsOf(state.saved), termsOf(current), state.draft?.terms];
    const terms = TERM_KEYS.filter((k) => is[k] !== was?.[k] && typed?.[k] === was?.[k]);
    throw refuse("conflict", CHANGED, { conflict: { current, gone, mine, terms }, unsure: false });
  };

  const save = async (): Promise<void> => {
    const { saved, draft } = state;
    if (!saved || !draft || state.saving || state.download.running) return;
    if (draft.quote_id !== saved.id) throw refuse("blocked", OTHER_QUOTE);
    if (accountHasLeft()) throw refuse("blocked", ACCOUNT_LEFT);
    if (!draft.quote_date) throw invalid("quote_date", NO_DATE);
    const wrong = draft.lines.find((l) => l.kind === "item" && discountBp(l.discount) === null);
    if (wrong) throw invalid(`${wrong.key}.discount`, BAD_DISCOUNT);
    // The form of this save. After each wait, an answer for a form that is closed changes nothing.
    const at = form;
    set({ saving: true, errors: {}, refusal: null, refusalText: "", conflict: null });
    try {
      const quote = await api.saveQuote(saved.id, bodyOf(saved, draft));
      if (form === at) landed(quote, draft);
      changed();
    } catch (error) {
      if (form !== at) return changed();
      if (!isClear(error)) {
        unanswered.push(draft);
        throw refuse("fault", SAVE_UNSURE, { unsure: true });
      }
      if (error.status === 409 && ["quote_changed", "quote_issued", "quote_replaced"].includes(error.code ?? "")) {
        try {
          await overtaken(saved.id, at);
        } finally {
          changed();
        }
        if (form !== at) return;
        // More was typed after the save that landed, so one more save goes on top of it.
        if (isDirty(state)) await save();
        return;
      }
      if (error.status === 401) throw refuse("fault", SIGNED_OUT);
      if (error.status === 403) throw refuse("blocked", NO_RIGHT);
      if (error.status === 404) throw refuse("blocked", GONE);
      const words = failureWords(error, SAVE_FAILED);
      if (error.status === 422 && error.field) {
        const place = placeOf(error.field, draft);
        // The words of the gateway name an id, which no member knows.
        if (error.code !== "product_not_found" && error.code !== "product_invalid") throw invalid(place, words);
        const line = draft.lines.find((l) => place === `${l.key}.line`);
        throw invalid(place, line?.id && line.today ? PRODUCT_GONE_TODAY : PRODUCT_GONE);
      }
      const again = error.status >= 500 || error.status === 408 || error.status === 429;
      throw refuse(again ? "fault" : "blocked", words === TRY_AGAIN ? SAVE_FAILED : `Not saved. ${words}`);
    }
  };

  const download = async (): Promise<void> => {
    const { saved } = state;
    if (!saved || state.saving || state.download.running) return;
    const say = (words: string, mend: QuoteFormState["download"]["mend"] = null) => set({ download: { running: false, words, mend } });
    if (isDirty(state)) return say(api.SAVE_FIRST);
    if (accountHasLeft()) return say(api.DOWNLOAD_LEFT);
    const at = form;
    set({ download: { running: true, words: "", mend: null } });
    let words = "";
    let error: unknown = null;
    try {
      await api.downloadQuote(saved, () => !accountHasLeft());
      if (accountHasLeft()) words = api.DOWNLOAD_LEFT;
    } catch (failure) {
      error = failure;
      words = downloadWords(failure);
    }
    // A file came, or its answer got lost: the quote can be downloaded now. Read it again.
    const now = saved.issued_at !== null || (error !== null && isClear(error)) ? null : await api.readQuote(saved.id).catch(() => null);
    if (saved.issued_at === null || error !== null) changed();
    // The member is somewhere else now. A file that came needs no words, and nothing moves the focus.
    if (form !== at) return words ? tell(`Version ${saved.version}: ${words}`) : undefined;
    const issued = now?.issued_at ? now : error === null && saved.issued_at === null ? { ...saved, issued_at: new Date().toISOString() } : null;
    if (issued) show(issued);
    const code = error instanceof CrmError ? error.code : undefined;
    say(words, code === "company_details_missing" ? "details" : code === "quote_changed" || code === "quote_replaced" ? "load" : code === "quote_tax_changed" && saved.issued_at === null ? "save" : null);
  };

  const loadNew = async (): Promise<void> => {
    const { saved } = state;
    if (!saved || state.saving || state.download.running || isDirty(state)) return;
    const at = form;
    set({ download: { ...state.download, running: true } });
    try {
      const quote = await api.readQuote(saved.id);
      if (form !== at) return;
      show(quote);
      set({ loads: state.loads + 1 });
    } catch (error) {
      if (form !== at) return;
      const gone = error instanceof CrmError && error.status === 404;
      set({ download: { running: false, words: gone ? api.DOWNLOAD_GONE : failureWords(error, api.LOAD_FAILED), mend: gone ? null : "load" } });
    }
  };

  return {
    get: () => state,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    make: async (currency, gate, from) => {
      if (state.making === "running") return;
      if (state.making !== "unsure" || press === null) {
        press = { ...api.newPress(currency), ...from };
        doubt = false;
      }
      await send(gate);
    },
    makeAgain: send,
    forget: (id) => {
      if (state.ready?.id === id) set({ ready: null });
    },
    arrive: (quote, from) => {
      if (state.openId === from && !isDirty(state)) {
        show(quote);
        set({ loads: state.loads + 1 });
      } else set({ ready: { id: quote.id, version: quote.version, made: true, form: false, failed: null } });
      changed();
    },
    reread: () => changed(),
    download,
    loadNew,
    open: async (id, gate = () => "open", version = null) => {
      if (state.opening === id) return;
      const at = ++form;
      // An editor that failed to load reads again in its place. The list stays until the answer.
      set({ ...FIRST, ...keep(), ...making(), ready: state.ready, opening: id, openId: state.openId });
      const wait = (version: number | null, failed: string | null, form: boolean) => {
        unseen = false;
        set({ opening: null, ready: { id, version, made: state.ready?.id === id && state.ready.made, form, failed } });
      };
      try {
        const quote = await api.readQuote(id);
        if (form !== at) return;
        const may = gate();
        if (may === "open") show(quote);
        else wait(quote.version, null, may === "form");
      } catch (error) {
        if (form !== at) return;
        const words = failureWords(error, api.OPEN_FAILED);
        const gone = error instanceof CrmError && error.status === 404;
        const ready = gone && state.ready?.id === id ? null : state.ready;
        if (gate() === "open") set({ opening: null, openId: id, openFailed: words, ready });
        else if (gone) {
          const known = version ?? (state.ready?.id === id ? state.ready.version : null);
          const told = withWords(api.goneText(known));
          unseen = false;
          set({ opening: null, ready, told });
          changed();
        }
        else wait(null, words, false);
      }
    },
    close: () => {
      form++;
      closed = state.openId;
      unanswered = [];
      set({ ...FIRST, ...keep(), ...making(), ready: state.ready });
      // The list is back on the screen, with the words in it.
      unseen = false;
      changed();
    },
    takeBack: () => {
      const id = closed;
      closed = null;
      return id;
    },
    setDay: (name, value) => {
      if (state.draft) edit({ ...state.draft, [name]: value }, (p) => p === name || p === "valid_until");
    },
    setParty: (side, name, value) => {
      if (state.draft) edit({ ...state.draft, [side]: { ...state.draft[side], [name]: value } }, (p) => p === `${side}.${name}`);
    },
    setTaxOff: (off) => {
      if (state.draft) edit({ ...state.draft, tax_off: off }, () => false);
    },
    setTerm: (name, value) => {
      if (state.draft) edit({ ...state.draft, terms: { ...state.draft.terms, [name]: value } }, (p) => p === `terms.${name}`);
    },
    setLine: (key, patch) => {
      if (!state.draft) return;
      const lines = state.draft.lines.map((l) => (l.key === key ? { ...l, ...patch } : l));
      edit({ ...state.draft, lines }, (p) => p === `${key}.line` || Object.keys(patch).some((k) => p === `${key}.${k}`));
    },
    addItem: (p) => add({ ...BLANK_LINE, kind: "item", product_id: p.id, sku: p.sku, name: p.name, unit: p.unit, qty: "1" }),
    addText: (kind) => add({ ...BLANK_LINE, kind }),
    move: (key, step) => {
      if (!state.draft) return;
      const lines = [...state.draft.lines];
      const at = lines.findIndex((l) => l.key === key);
      const to = at + step;
      if (at < 0 || to < 0 || to >= lines.length) return;
      [lines[at], lines[to]] = [lines[to], lines[at]];
      edit({ ...state.draft, lines }, () => false);
    },
    remove: (key) => {
      const { draft, saved } = state;
      const at = draft?.lines.findIndex((l) => l.key === key) ?? -1;
      if (!draft || at < 0) return () => false;
      const line = draft.lines[at];
      const below = new Set(draft.lines.slice(at + 1).map((l) => l.key));
      /** The messages of the line go with it, and an Undo brings both back. */
      const marks = Object.fromEntries(Object.entries(state.errors).filter(([p]) => p.startsWith(`${key}.`)));
      const words = state.refusalText;
      edit({ ...draft, lines: draft.lines.filter((l) => l.key !== key) }, (p) => p === "lines" || p.startsWith(`${key}.`));
      const own = form;
      return () => {
        const now = state.draft;
        // After a save the gateway has dropped the line and its price, so it cannot come back as it was.
        if (!now || form !== own || state.saved !== saved || state.saving || now.lines.length >= MAX_LINES) return false;
        if (state.download.running) return false;
        if (now.lines.some((l) => l.key === key)) return true;
        const before = now.lines.findIndex((l) => below.has(l.key));
        const lines = [...now.lines];
        lines.splice(before < 0 ? lines.length : before, 0, line);
        edit({ ...now, lines }, () => false);
        if (Object.keys(marks).length > 0) {
          const told = state.refusal ? {} : { refusal: "invalid" as const, refusalText: words };
          set({ errors: { ...state.errors, ...marks }, ...told });
        }
        return true;
      };
    },
    save,
    keepMine: async () => {
      const { conflict, draft } = state;
      if (!conflict || !draft) return;
      const kept = new Map(conflict.current.lines.map((l) => [l.id, l]));
      // The gateway refuses the id of a line that they removed. It goes in as a new line.
      const lines = draft.lines.map((l) => {
        const is = l.id === null ? undefined : kept.get(l.id);
        if (l.id !== null && !is) return { ...l, id: null, today: false };
        return is?.kind === "item" ? { ...l, optional: markOver(l, is.optional) } : l;
      });
      const over = { tax_off: taxOff(draft, conflict.current), terms: termsOver(draft, conflict.current) };
      set({ saved: conflict.current, draft: { ...draft, ...over, lines }, conflict: null });
      await save();
    },
    takeTheirs: () => {
      const { conflict } = state;
      if (!conflict) return () => false;
      const before = state;
      show(conflict.current);
      const [own, after] = [form, state.draft];
      return () => {
        if (form !== own || state.draft !== after || state.saving || state.download.running) return false;
        form++;
        // A press of "Make a quote" can end meanwhile, so its state is not of that moment.
        set({ ...before, ...making() });
        return true;
      };
    },
    bind: (member, refresh) => {
      me = member;
      changed = refresh;
    },
  };
}
