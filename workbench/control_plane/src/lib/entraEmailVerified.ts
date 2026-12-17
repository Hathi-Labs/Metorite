// Refuse a Microsoft Entra sign-in whose email domain Microsoft did not verify.
//
// Board: task 6349. The gap is the "nOAuth" account takeover. Auth.js copies
// the id_token `email` claim into the session, and the gateway binds the
// tenant on that address alone. The issuer is `organizations`, so ANY Entra
// directory can sign in. An admin of any directory can set the `mail` of a
// user to the address of a victim, and the token then carries that address.
// So the address must come from a domain that its owner verified before it
// names a member.
//
// Microsoft says this in the optional `xms_edov` claim ("email domain owner
// verified"), a boolean:
// https://learn.microsoft.com/en-us/entra/identity-platform/optional-claims-reference
// The Entra app must emit it. Token configuration → Add optional claim → ID →
// `xms_edov`. `deploy/gcp/README.md` §5d is the operator note.
//
// ⚠️ **Ships dark.** Only the exact string `"true"` arms it, the same idiom as
// `googleEmailVerified.ts`. Unset, Metorite signs people in exactly as before.
// ⚠️ Arm it only after the Entra app emits `xms_edov`. With the flag on and no
// claim, this refuses EVERY Microsoft sign-in.
//
// ⚠️ **A pure function on purpose.** vitest in this tree runs in node, and
// `import("@/auth")` dies inside next-auth before a callback can run. So the
// rule lives here, where `entraEmailVerified.test.ts` runs it, and
// `signin.test.ts` pins that the `signIn` callback calls it before the
// resolve gate.

export const ENTRA_VERIFIED_DOMAIN_FLAG = "AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN";

//: The `?error=` code of the refusal. `signin/errorCopy.ts` holds its copy.
export const ENTRA_DOMAIN_UNVERIFIED_ERROR = "EntraDomainUnverified";

//: The provider id of `@auth/core/providers/microsoft-entra-id`.
export const ENTRA_PROVIDER_ID = "microsoft-entra-id";

// True when this sign-in must be REFUSED.
//
// ⚠️ **Only a boolean `true` passes.** A string `"true"`, `false`, a missing
// claim or a profile that is not an object refuses. Microsoft sends a boolean,
// so anything else is a claim that we cannot read, and an unknown fails closed.
//
// ⚠️ **Personal Microsoft accounts get no exception.** Their tenant id is
// 9188040d-6c67-4c5b-b112-36a304b66dad. The optional-claims reference above
// says that an address of a Microsoft account (MSA) counts as domain verified.
// So a personal account that sends `xms_edov: true` passes, and one that does
// not send it is refused. We do not admit the consumer tenant id on its own:
// that would trust a claim that Microsoft does not document as proof. The
// issuer `organizations` (auth.ts) also admits no personal account today, so
// this refusal costs nothing on a current deploy.
//
// ⚠️ **Only the `microsoft-entra-id` provider is checked.** Google has its own
// rule (`googleEmailVerified.ts`), and the email code proves the address by
// its own round trip.
//
// `profile` is the claim set of the id_token: `@auth/core` 0.41.2
// `lib/actions/callback/oauth/callback.js` sets it from
// `getValidatedIdTokenClaims`.
export function refusesUnverifiedEntraEmail(
  env: Record<string, string | undefined>,
  provider: string | undefined | null,
  profile: unknown,
): boolean {
  if (env[ENTRA_VERIFIED_DOMAIN_FLAG] !== "true") return false;
  if (provider !== ENTRA_PROVIDER_ID) return false;
  if (!profile || typeof profile !== "object") return true;
  return (profile as { xms_edov?: unknown }).xms_edov !== true;
}
