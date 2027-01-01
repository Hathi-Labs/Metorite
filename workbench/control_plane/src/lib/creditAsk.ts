/**
 * Asking for credits (task 7139): the words and the calls, with no screen.
 *
 * Spec: `operator_console_money.md` §3c. Until a customer can pay here, an admin
 * sends us a request, and a member asks an admin. Neither moves a credit.
 */

/** The part of the billing summary that these screens read. Each field is absent
 *  while the credit limit is off, and then nothing of this shows. */
export type CreditState = {
  creditNotice?: "low" | "out" | null;
  creditContact?: string | null;
  /** The open request of this company. A top-up closes it. */
  creditRequest?: { credits: number; at: string } | null;
  /** How many members asked an admin since the last top-up. */
  creditAsks?: number;
  inrPerCredit?: string | null;
  credits?: { balanceCredits?: number };
};

/** The credit limit is on for this company. */
export const limitOn = (s: CreditState | null): boolean => s !== null && "creditNotice" in s;

/** An open page reads the state again after this event. */
export const CREDITS_CHANGED = "credits:changed";

/** What a person can choose at once. They are no price list: any number is legal. */
export const AMOUNTS = [1000, 5000, 10000] as const;
export const MOST_CREDITS = 1_000_000;

/** Why the request cannot go, or null. */
export function amountBlocked(typed: string): string | null {
  const n = Number(typed);
  if (!typed.trim() || !Number.isInteger(n) || n < 1) return "Type a whole number";
  return n > MOST_CREDITS ? "Type a smaller number" : null;
}

/** "3 people asked for more AI credits.", or null for nobody. */
export function asksText(n: number | undefined): string | null {
  if (!n || n < 1) return null;
  return `${n === 1 ? "1 person" : `${n} people`} asked for more AI credits.`;
}

/** "Request sent on 29 Dec: 5,000 credits." The day is the day in India. */
export function requestText(r: { credits: number; at: string }): string {
  const day = new Date(r.at).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    timeZone: "Asia/Kolkata",
  });
  return `Request sent on ${day}: ${r.credits.toLocaleString("en-IN")} credits.`;
}

/** Send one ask. Null when it went, or one sentence that says why not. */
export async function sendAsk(path: "credit-request" | "credit-ask", body?: object): Promise<string | null> {
  try {
    const r = await fetch(`/api/billing/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    });
    if (r.ok) {
      window.dispatchEvent(new Event(CREDITS_CHANGED));
      return null;
    }
  } catch {
    // The same sentence as a refusal below: the person can try again.
  }
  return "The request did not go. Try again in a minute.";
}
