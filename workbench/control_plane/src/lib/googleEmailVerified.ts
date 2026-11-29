// Refuse a Google sign-in whose address Google did not verify — AROH-5.
//
// Board: task 4242 (AROH-5), epic 4236. AROH-0 point 4 found the gap: the
// Auth.js Google provider admits any Google account, and the `signIn`
// callback then resolves the address to a member. A Google account can carry
// an address that Google never proved, so `email_verified` must be `true`
// before that address names a member.
//
// ⚠️ **Ships dark.** Only the exact string `"true"` arms it, the same equality
// idiom as the other flags of `auth.ts`. Unset, Metorite signs people in
// exactly as before. Aroh sets it.
//
// ⚠️ **A pure function on purpose.** vitest in this tree runs in node, and
// `import("@/auth")` dies inside next-auth before a callback can run
// (`signin.test.ts` says why). So the rule lives here, where
// `googleEmailVerified.test.ts` runs it, and `signin.test.ts` pins that the
// `signIn` callback calls it before the resolve hop.

export const GOOGLE_EMAIL_VERIFIED_FLAG = "AUTH_GOOGLE_REQUIRE_EMAIL_VERIFIED";

//: The `?error=` code of the refusal. `signin/errorCopy.ts` holds its copy.
export const EMAIL_UNVERIFIED_ERROR = "EmailUnverified";

// True when this sign-in must be REFUSED.
//
// ⚠️ **Only a boolean `true` passes.** A string `"true"`, a missing claim or a
// profile that is not an object refuses. Google sends a boolean, so anything
// else is a claim that we cannot read, and an unknown fails closed.
//
// ⚠️ **Only the `google` provider is checked.** Microsoft Entra sends no
// `email_verified` claim, and the email code proves the address by its own
// round trip. Checking them here would refuse every one of them.
export function refusesUnverifiedGoogleEmail(
  env: Record<string, string | undefined>,
  provider: string | undefined | null,
  profile: unknown,
): boolean {
  if (env[GOOGLE_EMAIL_VERIFIED_FLAG] !== "true") return false;
  if (provider !== "google") return false;
  if (!profile || typeof profile !== "object") return true;
  return (profile as { email_verified?: unknown }).email_verified !== true;
}
