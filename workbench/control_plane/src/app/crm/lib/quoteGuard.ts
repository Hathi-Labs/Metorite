// ── The way out of a quote with unsaved lines (CRX 10g-2, task 7295) ──────
//
// Each view of the CRM is an address, and each move inside the CRM goes through
// `pushView` or `replaceView` (`history.ts`). So the guard sits there: a move that
// leaves the deal of an unsaved quote asks first. `useLeaveGuard` asks for a link,
// a reload and a closed tab, and `onAccountAsk` for a change of account.
//
// ⚠️ The limit of `useLeaveGuard` stays: the Back button of the browser changes the
// address before a page can ask. So Back closes the deal and drops the unsaved lines.
// A command of the command bar that opens another app does the same.
//
// Fence: `quoteGuard.test.ts`.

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
 * move that follows does not ask again.
 */
export function mayLeaveQuote(href: string, ask?: (question: string) => boolean): boolean {
  if (!leavesQuote(href)) return true;
  if (!mayLeave(true, ask)) return false;
  held = null;
  return true;
}
