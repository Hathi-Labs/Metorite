/**
 * What the Email Cleaner says after "Keep" (task 28).
 *
 * Keep records a decision and moves no mail. The pill was the only change on
 * the screen, so a member read the button as broken. The words say what the
 * decision means for the mail.
 */
export function keptSendersTitle(names: readonly string[]): string {
  return names.length === 1
    ? `Kept ${names[0]}: their mail stays in your Inbox`
    : `Kept ${names.length} senders: their mail stays in your Inbox`;
}
