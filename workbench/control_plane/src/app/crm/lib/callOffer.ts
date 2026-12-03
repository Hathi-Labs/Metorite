// "Log this call" after a tap on a phone number (CRM-X10a, spec section 21.7).
//
// A tap on a phone link still dials, and the record then offers a button. The
// button does not log anything. The member taps it, and the record opens the
// Timeline with the Call composer in focus. The member writes what was said
// and logs it with a second, deliberate tap.
//
// The pending call lives in the state of the record page, not in the browser
// store: it is a prompt for a minute, not a choice to keep. Pure, so the rules
// have tests without a browser.

/** A phone the member tapped, and the record it was tapped on. */
export type PendingCall = { id: string; phone: string };

/** The offer for the open record, or null. A tap on another record gives none. */
export function offerFor(pending: PendingCall | null, recordId: string): PendingCall | null {
  return pending && pending.id === recordId ? pending : null;
}

/** The words of the offer. The phone is shown as the member read it. */
export function offerLine(phone: string): string {
  return `Called ${phone}?`;
}

/** The label of the button. The same words as the spec. */
export const OFFER_LABEL = "Log this call";

/**
 * The number that the Timeline reads as `callRequest`. It is the sum of the
 * two counters: the command bar's job and the taps on the offer. Each counter
 * only grows, so a bump of either one gives a number that the Timeline has
 * not read before, and each source asks again. A zero means no ask.
 */
export function callAskNumber(fromJob: number, fromOffer: number): number {
  return fromJob + fromOffer;
}
