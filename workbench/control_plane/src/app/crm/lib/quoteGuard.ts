// ── The way out of a quote with unsaved lines (CRX 10g-2, task 7295) ──────
//
// Each view of the CRM is an address, and each move inside the CRM goes through
// `pushView` or `replaceView` (`history.ts`). So the guard sits there: a move that
// leaves the deal of an unsaved quote asks first. `useLeaveGuard` asks for a link,
// a reload and a closed tab. For a change of account it asks through the dialog of
// `lib/accountQuestion.ts`. After "Leave" there, this guard still asks while the act
// runs. It is silent only when the account has left too, because nothing can stay then.
//
// ⚠️ The limit of `useLeaveGuard` stays: the Back button of the browser changes the
// address before a page can ask. So Back closes the deal and drops the unsaved lines.
// A command of the command bar that opens another app does the same.
//
// Fence: `quoteGuard.test.ts` and `useDealQuotes.live.test.tsx`.

import { accountHasLeft } from "@/lib/accountLeave";
import { leaveAgreed } from "@/lib/accountQuestion";
import { mayLeave } from "@/lib/studio/useLeaveGuard";

/** The deal whose open quote holds unsaved changes. */
let held: string | null = null;

export function holdQuote(dealId: string): void {
  held = dealId;
}

/** Nothing is at risk now. With *dealId*, only the hold of that deal goes. */
export function releaseQuote(dealId?: string): void {
  if (dealId === undefined || held === dealId) held = null;
}

/** True when *href* shows something else than the deal that holds the quote. */
export function leavesQuote(href: string): boolean {
  if (held === null) return false;
  const url = new URL(href, "https://crm.invalid");
  return url.pathname !== "/crm" || url.searchParams.get("deal") !== held;
}

/**
 * True when the member may go to *href*. It asks once: a yes releases the hold, so the
 * move that follows does not ask again. It asks nothing after the member chose "Leave" and
 * the account has left. With no "Leave", such as a change in another tab, it asks: the
 * member can still copy the text.
 */
export function mayLeaveQuote(href: string, ask?: (question: string) => boolean): boolean {
  if (!leavesQuote(href) || (leaveAgreed() && accountHasLeft())) return true;
  if (!mayLeave(true, ask)) return false;
  held = null;
  return true;
}
