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

/** What the person sees. `none` is the no-company screen of before. */
export type JoinView =
  | { at: "wait" }
  | { at: "list" }
  | { at: "fault"; again: boolean }
  | { at: "none"; signInAgain: boolean }
  | { at: "word"; company: OpenCompany; word: PressWord };

export interface JoinState {
  view: JoinView;
  /** The last list that came. A word goes back to it with no second read. */
  companies: OpenCompany[];
  /** The id of the company that the person joins, `list` for a read, or null. */
  busy: string | null;
}

export const FIRST_STATE: JoinState = { view: { at: "wait" }, companies: [], busy: null };
/** `busy` while the list is read. No company has this id: an id is a UUID. */
export const READING = "list";

/**
 * The acts of the screen. One runs at a time, so a double press sends one
 * request. Nothing here repeats by itself: each read and each press has a person
 * behind it, but for the one read when the screen opens.
 */
export function joinActs(show: (patch: Partial<JoinState>) => void) {
  let running = false;
  let faults = 0;
  const once = async (busy: string, act: () => Promise<Partial<JoinState>>) => {
    if (running) return;
    running = true;
    show({ busy });
    const patch = await act();
    running = false;
    show({ ...patch, busy: null });
  };
  return {
    /** Read the list: when the screen opens, and then only by a press. */
    read: () =>
      once(READING, async () => {
        const said = await readCompanies();
        if (said.answer === "choose") return { view: { at: "list" }, companies: said.companies };
        if (said.answer === "could-not-check") {
          faults += 1;
          return { view: { at: "fault", again: faults > 1 } };
        }
        return { view: { at: "none", signInAgain: said.answer === "sign-in-again" } };
      }),
    /**
     * Press Join. A second press after a lost answer ends well (`signin_join.py`).
     * `openCompany` reads the access of the person again. When it finds the
     * company, `AccessGate` draws the app and this screen is gone.
     */
    press: (company: OpenCompany, openCompany: () => Promise<void>) =>
      once(company.id, async () => {
        const word = await pressJoin(company.id);
        // A read that failed leaves the word `open` on the screen, with an act.
        if (word === "open") await openCompany().catch(() => undefined);
        return { view: { at: "word", company, word } };
      }),
    /** Go back to the list that came before, with no read. */
    back: () => show({ view: { at: "list" } }),
    /** After a second fault the person can go on without the list. */
    skip: () => show({ view: { at: "none", signInAgain: false } }),
  };
}

/** What the main act of a word does. */
export type WordAct = "press" | "back" | "read" | "sign-in";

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
 */
export function wordCopy(word: PressWord, { name, owner }: Pick<OpenCompany, "name" | "owner">): WordCopy {
  switch (word) {
    case "open":
      return { title: "You are a member now", next: "Your company did not open yet. Try to open it again.", act: "press", label: "Open my company" };
    case "seat-waiting":
      return { title: `${name} has no free seat for you yet`, next: "Its admins can see that you wait. After they add a seat, press Check again.", act: "press", label: "Check again" };
    case "requested":
      return { title: `${name} has your request`, next: "Ten people joined it by mail address in one day, and that is the limit. After an admin approves your request, press Check again.", act: "press", label: "Check again", back: true };
    case "ask-admin":
      return { title: `Only an admin of ${name} can let you in`, next: `Write to ${owner} and ask for access.`, act: "back", label: "Back to the list" };
    case "try-again":
      return { title: "We could not finish this now", next: "Wait a minute, then press Try again.", act: "press", label: "Try again" };
    case "not-ready":
      return { title: `${name} cannot take new members yet`, next: `Your account is not the cause. Try again later, or write to ${owner}.`, act: "press", label: "Try again" };
    case "not-open":
      return { title: `You cannot join ${name} by your address now`, next: "This changed after we made the list.", act: "read", label: "See the new list" };
    case "off":
      return { title: "Nobody can join by mail address now", next: `Ask an admin of ${name} to invite you.`, act: "read", label: "Continue" };
    case "sign-in-again":
      return { title: `Sign in again to join ${name}`, next: "We must check first that this address is yours.", act: "sign-in", label: "Sign in again" };
    case "could-not-check":
      return { title: "We did not get an answer", next: "You may be a member already. Press Try again to make sure.", act: "press", label: "Try again" };
  }
}
