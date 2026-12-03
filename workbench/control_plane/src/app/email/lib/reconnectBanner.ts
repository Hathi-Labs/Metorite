/**
 * The words of the reconnect banner when the sign-in of a mailbox failed
 * (task 4211).
 *
 * The gateway sets `needsReconnect` from the one classifier of a sign-in
 * failure (`email_ingestion.auth_failure`). The banner then says who stopped
 * the access, which mailbox, and since when no new mail came in. It never
 * shows the raw sync error, such as "Provider authentication failed".
 * Any other sync error keeps the old two lines of the banner.
 */
import type { EmailAccount } from "./types";
import { productName } from "@/lib/brand";

/** Who stopped the access, for each provider. */
const STOPPED_BY: Readonly<Record<EmailAccount["provider"], string>> = {
  gmail: "Google",
  microsoft: "Microsoft",
  imap: "The mail server",
};

/**
 * The day of `iso` as "7 Nov", or "7 Nov 2025" in an earlier year. A
 * reader in India and a reader in the US read it as the same day. Null for
 * a value that is not a date.
 */
export function bannerDate(iso: string | undefined | null, now: Date = new Date()): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  const sameYear = at.getFullYear() === now.getFullYear();
  return at.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" }),
  });
}

/**
 * The one sentence of the banner for a mailbox whose sign-in failed.
 *
 * `canReconnect` is true when the banner draws the reconnect button
 * (`reconnectAction` gives `kind: "button"`). The sentence then ends with
 * the step. Otherwise the line beside the banner gives the step.
 */
export function reconnectSentence(
  account: Pick<EmailAccount, "provider" | "emailAddress" | "lastSyncedAt">,
  opts: { canReconnect: boolean; now?: Date },
): string {
  const who = STOPPED_BY[account.provider] ?? STOPPED_BY.imap;
  const since = bannerDate(account.lastSyncedAt, opts.now);
  const cause = since
    ? `${who} stopped ${productName()}'s access to ${account.emailAddress}, so no new mail has come in since ${since}.`
    : `${who} stopped ${productName()}'s access to ${account.emailAddress}, so no new mail comes in.`;
  return opts.canReconnect ? `${cause} Reconnect to sign in again.` : cause;
}
