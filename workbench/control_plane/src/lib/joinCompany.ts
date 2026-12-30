/**
 * The browser side of the join by a mail domain (SGN-4d-2, task 6947,
 * `signin_and_joining.md` §3.2): the two calls, and the rules of the screen.
 * `JoinCompany.tsx` draws it. `lib/signinJoin.ts` is the server side.
 *
 * ⚠️ A fault never reads as "no company". Each answer that is not one of the
 * words that we know is `could-not-check`.
 *
 * Fence: `joinCompany.test.ts`.
 */
import type { CompaniesAnswer, JoinAnswer, OpenCompany } from "@/lib/signinJoin";

export type { OpenCompany };
/** The end of one press. */
export type PressWord = JoinAnswer["join"];

export const COMPANIES_PATH = "/api/join/companies";
export const JOIN_PATH = "/api/join";
/** Longer than the server waits (`lib/signinJoin.ts`), so its own answer comes first. */
const LIST_MS = 45_000;
const PRESS_MS = 90_000;

/** Each word of a press. A new word of the server fails the build here. */
const PRESS_WORDS: Record<PressWord, true> = {
  open: true, "seat-waiting": true, requested: true, "ask-admin": true, "try-again": true,
  "not-ready": true, "not-open": true, "sign-in-again": true, off: true, "could-not-check": true,
};

function isCompany(row: unknown): row is OpenCompany {
  const c = (row && typeof row === "object" ? row : {}) as Record<string, unknown>;
  return typeof c.id === "string" && typeof c.name === "string" && typeof c.owner === "string" &&
    typeof c.members === "number";
}

/** The companies that this person can join. It never throws. */
export async function readCompanies(): Promise<CompaniesAnswer> {
  try {
    const res = await fetch(COMPANIES_PATH, { cache: "no-store", signal: AbortSignal.timeout(LIST_MS) });
    const body = (res.ok ? await res.json() : null) as { answer?: unknown; companies?: unknown } | null;
    const answer = body?.answer;
    if (answer === "none" || answer === "off" || answer === "sign-in-again") return { answer };
    const companies = body?.companies;
    if (answer === "choose" && Array.isArray(companies) && companies.length > 0 && companies.every(isCompany)) {
      return { answer, companies };
    }
  } catch {
    // The line below: nobody answered.
  }
  return { answer: "could-not-check" };
}

/** The press on Join. It sends the company and nothing else. It never throws. */
export async function pressJoin(company: string): Promise<PressWord> {
  try {
    const res = await fetch(JOIN_PATH, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company }),
      signal: AbortSignal.timeout(PRESS_MS),
    });
    const join = res.ok ? ((await res.json()) as { join?: unknown } | null)?.join : null;
    if (typeof join === "string" && Object.hasOwn(PRESS_WORDS, join)) return join as PressWord;
  } catch {
    // The line below: the join may be written all the same.
  }
  return "could-not-check";
}

/**
 * The one more line on the no-company screen. `sign-in`: the session holds no
 * proof of its address. `unchecked`: nobody could read the list.
 */
export type NoCompanyNote = "sign-in" | "unchecked" | null;

/** What the person sees. `none` is the no-company screen of before. */
export type JoinView =
  | { at: "wait" }
  | { at: "list" }
  | { at: "fault"; again: boolean }
  | { at: "none"; note: NoCompanyNote }
  | { at: "word"; company: OpenCompany; word: PressWord };

export interface JoinState {
  view: JoinView;
  /** The last list that came. A word goes back to it with no second read. */
  companies: OpenCompany[];
  /** The id of the company that the person joins, `list` for a read, or null. */
  busy: string | null;
  /** The person pressed Join on this page. The press may have written a row. */
  pressed: boolean;
}

export const FIRST_STATE: JoinState = { view: { at: "wait" }, companies: [], busy: null, pressed: false };
/** `busy` while the list is read. No company has this id: an id is a UUID. */
export const READING = "list";

/**
 * Does the join screen stay when the access read says `invited`?
 *
 * ⚠️ A press can end with an invited row: `seat-waiting`, `try-again` and
 * `ask-admin` do. The app reads the access every two minutes, and the invited
 * screen says "Sign in again to open it", which is false for this person. So the
 * screen stays after a press. Before a press the row is an invitation, and the
 * invited screen is right. The no-company screen never stays, because the person
 * holds a row.
 */
export function staysWhenInvited({ pressed, view }: JoinState): boolean {
  return pressed && view.at !== "none";
}

/**
 * The acts of the screen. One runs at a time, so a double press sends one
 * request. Nothing here repeats by itself: each read and each press has a person
 * behind it, but for the one read when the screen opens.
 */
export function joinActs(show: (patch: Partial<JoinState>) => void) {
  let running = false;
  let faults = 0;
  const once = async (start: Partial<JoinState>, act: () => Promise<Partial<JoinState>>) => {
    if (running) return;
    running = true;
    show(start);
    const patch = await act();
    running = false;
    show({ ...patch, busy: null });
  };
  return {
    /** Read the list: when the screen opens, and then only by a press. */
    read: () =>
      once({ busy: READING }, async () => {
        const said = await readCompanies();
        if (said.answer === "choose") return { view: { at: "list" }, companies: said.companies };
        if (said.answer === "could-not-check") {
          faults += 1;
          return { view: { at: "fault", again: faults > 1 } };
        }
        return { view: { at: "none", note: said.answer === "sign-in-again" ? "sign-in" : null } };
      }),
    /**
     * Press Join. A second press after a lost answer ends well (`signin_join.py`).
     * `openCompany` reads the access of the person again. When it finds the
     * company, `AccessGate` draws the app and this screen is gone.
     */
    press: (company: OpenCompany, openCompany: () => Promise<void>) =>
      once({ busy: company.id, pressed: true }, async () => {
        const word = await pressJoin(company.id);
        // A read that failed leaves the word `open` on the screen, with an act.
        if (word === "open") await openCompany().catch(() => undefined);
        return { view: { at: "word", company, word } };
      }),
    /** Go back to the list that came before, with no read. */
    back: () => show({ view: { at: "list" } }),
    /** After a second fault the person can go on without the list. */
    skip: () => show({ view: { at: "none", note: "unchecked" } }),
  };
}

/** What the main act of a word does. */
export type WordAct = "press" | "back" | "read" | "sign-in";

/**
 * The words of one screen. `{name}` and `{owner}` stand for the company that the
 * person pressed. The screen puts each one in its own `<bdi>`, because the text
 * comes from another company and can run from right to left.
 */
export interface WordCopy {
  title: string;
  next: string;
  act: WordAct;
  label: string;
  /** A second act, to the other companies. Only where the press wrote no member row. */
  back?: true;
}

/**
 * The words of the screen after a press. Each one says only what the gateway did
 * (`signin_join.JoinWord`). `ask-admin` gives no reason, because the reason is for
 * the admins of the company.
 *
 * ⚠️ A person can hold a row in company A and press on company B. The gateway then
 * answers for the row in A (`signin_join.word_of`), and it does not say so. So
 * `open`, `seat-waiting`, `ask-admin` and `try-again` name no company as the one
 * that answered.
 */
export function wordCopy(word: PressWord): WordCopy {
  switch (word) {
    case "open":
      return { title: "You are a member now", next: "Your company did not open yet. Try to open it again.", act: "press", label: "Open my company" };
    case "seat-waiting":
      return { title: "There is no free seat for you yet", next: "The admins can see that you wait. After they add a seat, press Check again.", act: "press", label: "Check again" };
    case "requested":
      return { title: "{name} has your request", next: "Ten people joined it by mail address in one day, and that is the limit. After an admin approves your request, press Check again.", act: "press", label: "Check again", back: true };
    case "ask-admin":
      return { title: "Only an admin can let you in", next: "Write to {owner}, the owner of {name}, and ask for access.", act: "back", label: "Back to the list" };
    case "try-again":
      return { title: "We could not finish this now", next: "Wait a minute, then press Try again.", act: "press", label: "Try again" };
    case "not-ready":
      return { title: "{name} cannot take new members yet", next: "Your account is not the cause. Try again later, or write to {owner}.", act: "press", label: "Try again" };
    case "not-open":
      return { title: "You cannot join {name} by your address now", next: "This changed after we made the list.", act: "read", label: "See the new list" };
    case "off":
      return { title: "Nobody can join by mail address now", next: "Ask an admin of {name} to invite you.", act: "read", label: "Continue" };
    case "sign-in-again":
      return { title: "Sign in again to join {name}", next: "We must check first that this address is yours.", act: "sign-in", label: "Sign in again" };
    case "could-not-check":
      return { title: "We did not get an answer", next: "You may be a member already. Press Try again to make sure.", act: "press", label: "Try again" };
  }
}
