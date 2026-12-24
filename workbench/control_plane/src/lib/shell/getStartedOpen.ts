/**
 * Help → Get started (HLP-1, `onboarding.md` §6): bring the card back on My Day.
 *
 * The menu only ASKS. The card is the one writer of the `setup` pref, so it
 * clears `hidden_at` itself, through its own save queue. A write from the menu
 * would lose to a card that is already on screen: `mergePref` keeps the newest
 * `hidden_at` that is not null.
 *
 * The ask waits in the session store of the tab until a card takes it. My Day may
 * still have to mount after the move to "/", and after a release that move can be
 * a full page load, which drops a module variable. An ask ends after a minute, so
 * it never opens a card much later, or for the next account in this tab.
 * Fence: `getStartedOpen.test.ts`.
 */
import { getStartedCardOn, getStartedCardOnServer } from "./getStartedFlag";
import { myDayOn, myDayOnServer } from "./myDayFlag";
import { shellBarOn } from "./registry";
import { shellNavOn } from "./shellNav";

/** Tells a card that is on screen now to look for an ask. */
export const OPEN_GET_STARTED = "cc-open-get-started";

const ASK_KEY = "cc-get-started-ask";
const ASK_MS = 60_000;

/** A browser that refuses the store throws. The press then only goes to My Day. */
function store(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

/** Ask for the card, then go to My Day. */
export function openGetStarted(go: (href: string) => void): void {
  try {
    store()?.setItem(ASK_KEY, String(Date.now()));
  } catch {
    // A full store: the member still reaches My Day.
  }
  window.dispatchEvent(new Event(OPEN_GET_STARTED));
  go("/");
}

/** True once for each ask. The card calls it when it can answer. */
export function takeGetStartedAsk(): boolean {
  const s = store();
  const at = Number(s?.getItem(ASK_KEY) ?? NaN);
  s?.removeItem(ASK_KEY);
  const age = Date.now() - at;
  return age >= 0 && age < ASK_MS;
}

/** Whether Help offers the row: My Day must be on, and it must draw the card. */
export const getStartedOffered = (): boolean => myDayOn() && getStartedCardOn();
/** The same, as the server render sees it. */
export const getStartedOfferedOnServer = (): boolean => myDayOnServer() && getStartedCardOnServer();

/**
 * Whether each frame draws the row. The classic frame has another account foot,
 * and the phone menu lists the row only with the shell nav. The hide toast names
 * the row only when this is true.
 */
export const getStartedRowDrawn = (): boolean => getStartedOffered() && shellBarOn() && shellNavOn();
