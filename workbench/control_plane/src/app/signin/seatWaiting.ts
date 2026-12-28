/**
 * The memory of the last sign-in in this tab, for the waiting card (SGN-7, task
 * 6620, `signin_and_joining.md` §3.2).
 *
 * A person with no free seat has no session, so the page does not know them.
 * "Check again" is a new sign-in, and it needs the provider of the last one. It
 * lives in `sessionStorage`: this tab only, and gone with it. It is a
 * convenience and never a proof. The landing decides each time, so a wrong or a
 * missing value costs one press.
 *
 * ⚠️ Never keep the proof of the address in a cookie. That is a second session.
 *
 * Fence: `seatWaiting.test.tsx`.
 */
import type { ConfiguredProvider } from "@/authPosture";
import { OTP_EMAIL_STORAGE_KEY, canonicalOtpIdentifier } from "@/lib/emailOtp";

/** The provider id of the last press in this tab. */
export const LAST_PROVIDER_KEY = "cc-signin-provider";
/** "1" after Sign out on the card: the next provider asks which account. */
export const ASK_ACCOUNT_KEY = "cc-signin-ask-account";

export type ProviderId = ConfiguredProvider["id"];

/** What "Check again" repeats. `email` is there for the email code only. */
export type LastSignIn = { id: ProviderId; email?: string };

/** The storage of this tab, or null when the browser refuses it. */
function tab(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

function read(key: string): string {
  try {
    return tab()?.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) tab()?.removeItem(key);
    else tab()?.setItem(key, value);
  } catch {
    // Private mode, or a strict storage policy. The card then shows the
    // provider buttons in place of "Check again".
  }
}

/**
 * Remember the provider of this press, and give the options of its `signIn`.
 * `ask` is for a press that must show the account picker anyway.
 */
export function pressProvider(id: ProviderId, ask = false): { prompt: "select_account" } | undefined {
  const asked = read(ASK_ACCOUNT_KEY) === "1";
  write(ASK_ACCOUNT_KEY, null);
  write(LAST_PROVIDER_KEY, id);
  return ask || asked ? { prompt: "select_account" } : undefined;
}

/**
 * The last sign-in of this tab, or null. A stored id counts only when this
 * deployment offers it, and the email code counts only with its address.
 */
export function lastSignIn(providers: ConfiguredProvider[]): LastSignIn | null {
  const stored = read(LAST_PROVIDER_KEY);
  const provider = providers.find((p) => p.id === stored);
  if (!provider) return null;
  if (provider.kind !== "email") return { id: provider.id };
  const email = canonicalOtpIdentifier(read(OTP_EMAIL_STORAGE_KEY));
  return email.includes("@") ? { id: provider.id, email } : null;
}

/**
 * Forget the person of this tab. The next provider press then asks which
 * account to use. Without that, Google signs the same person straight back in.
 */
export function forgetSignIn(): void {
  write(LAST_PROVIDER_KEY, null);
  write(OTP_EMAIL_STORAGE_KEY, null);
  write(ASK_ACCOUNT_KEY, "1");
}
