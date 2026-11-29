// AROH-5 (task 4242): the rule that refuses an unverified Google address.
import { describe, expect, it } from "vitest";

import {
  EMAIL_UNVERIFIED_ERROR,
  GOOGLE_EMAIL_VERIFIED_FLAG,
  refusesUnverifiedGoogleEmail,
} from "./googleEmailVerified";

const ON = { [GOOGLE_EMAIL_VERIFIED_FLAG]: "true" };

describe("refusesUnverifiedGoogleEmail", () => {
  it("is off unless the flag is exactly true (Metorite unchanged)", () => {
    for (const value of [undefined, "", "false", "1", "TRUE", " true"]) {
      const env = { [GOOGLE_EMAIL_VERIFIED_FLAG]: value };
      expect(refusesUnverifiedGoogleEmail(env, "google", {})).toBe(false);
    }
  });

  it("admits a Google profile with email_verified true", () => {
    expect(
      refusesUnverifiedGoogleEmail(ON, "google", { email_verified: true }),
    ).toBe(false);
  });

  it("refuses every other email_verified value", () => {
    for (const value of [false, "true", 1, null, undefined]) {
      expect(
        refusesUnverifiedGoogleEmail(ON, "google", { email_verified: value }),
      ).toBe(true);
    }
    expect(refusesUnverifiedGoogleEmail(ON, "google", {})).toBe(true);
  });

  it("refuses a missing or unreadable profile", () => {
    for (const profile of [undefined, null, "x", 7]) {
      expect(refusesUnverifiedGoogleEmail(ON, "google", profile)).toBe(true);
    }
  });

  it("never checks another provider", () => {
    for (const provider of ["microsoft-entra-id", "resend", undefined, null]) {
      expect(refusesUnverifiedGoogleEmail(ON, provider, {})).toBe(false);
    }
  });

  it("names the error code that errorCopy speaks", () => {
    expect(EMAIL_UNVERIFIED_ERROR).toBe("EmailUnverified");
  });
});
