// The landing call at sign-in: what the workbench tells the gateway, and how
// it reads the answer (SGN-1, task 6614).
//
// Spec: `project-docs/specs/signin_and_joining.md` §4.1 and §4.3. The gateway
// decides where a person lands. This file sends the claims of the identity
// provider, and it decides nothing about a company, a seat or a proof.
//
// ⚠️ **Ships dark.** `SIGNIN_LANDING_ENABLED` must be exactly `"true"` here AND
// on the gateway. With one side off, the old path of `auth.ts` runs unchanged.
//
// ⚠️ **Pure functions on purpose.** vitest cannot import `@/auth`
// (`entraEmailVerified.ts` says why). `signinClaims.test.ts` runs these.

import { EMAIL_OTP_PROVIDER_ID } from "@/lib/emailOtp";

export const SIGNIN_LANDING_FLAG = "SIGNIN_LANDING_ENABLED";

/** The word of a gateway whose flag is off. Twin of `acb_auth.landing.LANDING_OFF`. */
export const LANDING_OFF = "off";

const UNAVAILABLE = "/signin?error=ConsoleUnavailable";

export function landingIsOn(env: Record<string, string | undefined>): boolean {
  return env[SIGNIN_LANDING_FLAG] === "true";
}

export interface LandingClaims {
  provider: string;
  email_verified: boolean;
  xms_edov: boolean;
}

function claimsOf(profile: unknown): Record<string, unknown> {
  return profile && typeof profile === "object" ? (profile as Record<string, unknown>) : {};
}

/**
 * The claims of the provider. Only a boolean `true` is a proof, so a string
 * `"true"`, a 1 and a missing claim all go out as `false`.
 */
export function landingClaims(provider: string | null | undefined, profile: unknown): LandingClaims {
  const claims = claimsOf(profile);
  return {
    provider: provider ?? "",
    email_verified: claims.email_verified === true,
    xms_edov: claims.xms_edov === true,
  };
}

/**
 * The address that the claims are about. For Google and Microsoft it is the
 * `email` claim itself, never `user.email`: the proof covers that claim only.
 * The email code carries no profile, and it proved `user.email`.
 */
export function landingAddress(
  provider: string | null | undefined,
  profile: unknown,
  user: { email?: string | null } | null | undefined,
): string {
  const address = provider === EMAIL_OTP_PROVIDER_ID ? user?.email : claimsOf(profile).email;
  return typeof address === "string" ? address.trim() : "";
}

/**
 * The gateway's answer as a value of the `signIn` callback: `true` admits, and
 * a string redirects with the reason. `null` means that the gateway has its
 * flag off, so the caller runs the old path.
 *
 * An answer that we cannot read refuses. `signup_eligible` is not read: a
 * refusal of the landing never opens the sign-up funnel.
 */
export function landingVerdict(answer: unknown): true | string | null {
  const a = claimsOf(answer);
  if (typeof a.landing !== "string") return UNAVAILABLE;
  if (a.landing === LANDING_OFF) return null;
  if (a.admit === true) return true;
  if (typeof a.code !== "string" || !a.code) return UNAVAILABLE;
  return `/signin?error=${encodeURIComponent(a.code)}`;
}
