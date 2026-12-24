/**
 * Help → Get started (HLP-1, `onboarding.md` §6): bring the card back on My Day.
 *
 * The menu only ASKS. The card is the one writer of the `setup` pref, so it
 * clears `hidden_at` itself, through its own save queue. A write from the menu
 * would lose to a card that is already on screen: `mergePref` keeps the newest
 * `hidden_at` that is not null.
 *
 * The ask waits in this module until a card takes it. My Day may still have to
 * mount after the move to "/". Fence: `getStartedOpen.test.ts`.
 */
import { getStartedCardOn, getStartedCardOnServer } from "./getStartedFlag";
import { myDayOn, myDayOnServer } from "./myDayFlag";

/** Tells a card that is on screen now to look for an ask. */
export const OPEN_GET_STARTED = "cc-open-get-started";

let asked = false;

/** Ask for the card, then go to My Day. */
export function openGetStarted(go: (href: string) => void): void {
  asked = true;
  window.dispatchEvent(new Event(OPEN_GET_STARTED));
  go("/");
}

/** True once for each ask. The card calls it when it can answer. */
export function takeGetStartedAsk(): boolean {
  const was = asked;
  asked = false;
  return was;
}

/** Whether Help offers the row: My Day must be on, and it must draw the card. */
export const getStartedOffered = (): boolean => myDayOn() && getStartedCardOn();
/** The same, as the server render sees it. */
export const getStartedOfferedOnServer = (): boolean => myDayOnServer() && getStartedCardOnServer();
