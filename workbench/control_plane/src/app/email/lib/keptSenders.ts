/**
 * What the Email Cleaner says after "Keep" (task 28).
 *
 * Keep records a decision and moves no mail. The pill was the only change on
 * the screen, so a member read the button as broken. The words say what the
 * decision means for the mail.
 *
 * ⚠️ "Resubscribe" is the same call. The mail of a blocked sender went to
 * Archive when the member blocked them, and Keep brings none of it back. So
 * a sender who was blocked gets words about new mail only.
 */
import type { SenderStat } from "./types";

type Kept = Pick<SenderStat, "name" | "email" | "status">;

/** `kept` holds each sender as it was BEFORE the Keep. */
export function keptSendersTitle(kept: readonly Kept[]): string {
  const who = kept.length === 1 ? kept[0].name || kept[0].email : `${kept.length} senders`;
  const wasBlocked = kept.some(
    (s) => s.status === "UNSUBSCRIBED" || s.status === "AUTO_ARCHIVED",
  );
  return wasBlocked
    ? `Kept ${who}: their new mail is no longer archived`
    : `Kept ${who}: their mail stays in your Inbox`;
}
