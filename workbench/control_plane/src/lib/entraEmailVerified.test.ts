// Task 6349: the rule that refuses an Entra address of an unverified domain.
import { describe, expect, it } from "vitest";

import {
  ENTRA_DOMAIN_UNVERIFIED_ERROR,
  ENTRA_PROVIDER_ID,
  ENTRA_VERIFIED_DOMAIN_FLAG,
  refusesUnverifiedEntraEmail,
} from "./entraEmailVerified";

const ON = { [ENTRA_VERIFIED_DOMAIN_FLAG]: "true" };
const ENTRA = "microsoft-entra-id";
const CONSUMER_TID = "9188040d-6c67-4c5b-b112-36a304b66dad";

describe("refusesUnverifiedEntraEmail", () => {
  it("is off unless the flag is exactly true (Metorite unchanged)", () => {
    for (const value of [undefined, "", "false", "1", "TRUE", " true"]) {
      const env = { [ENTRA_VERIFIED_DOMAIN_FLAG]: value };
      expect(refusesUnverifiedEntraEmail(env, ENTRA, {})).toBe(false);
      expect(refusesUnverifiedEntraEmail(env, ENTRA, null)).toBe(false);
    }
  });

  it("admits an Entra profile with xms_edov true", () => {
    expect(
      refusesUnverifiedEntraEmail(ON, ENTRA, {
        email: "a@example.com",
        xms_edov: true,
      }),
    ).toBe(false);
  });

  it("refuses every other xms_edov value", () => {
    for (const value of [false, "true", "True", 1, null, undefined]) {
      expect(
        refusesUnverifiedEntraEmail(ON, ENTRA, { xms_edov: value }),
      ).toBe(true);
    }
    expect(
      refusesUnverifiedEntraEmail(ON, ENTRA, { email: "a@example.com" }),
    ).toBe(true);
  });

  it("gives the personal-account tenant no exception", () => {
    expect(
      refusesUnverifiedEntraEmail(ON, ENTRA, { tid: CONSUMER_TID }),
    ).toBe(true);
    expect(
      refusesUnverifiedEntraEmail(ON, ENTRA, {
        tid: CONSUMER_TID,
        xms_edov: true,
      }),
    ).toBe(false);
  });

  it("refuses a missing or unreadable profile", () => {
    for (const profile of [undefined, null, "x", 7, true]) {
      expect(refusesUnverifiedEntraEmail(ON, ENTRA, profile)).toBe(true);
    }
  });

  it("never checks another provider", () => {
    for (const provider of ["google", "resend", "microsoft", undefined, null]) {
      expect(refusesUnverifiedEntraEmail(ON, provider, {})).toBe(false);
    }
  });

  it("names the provider id of @auth/core and the error code of errorCopy", () => {
    expect(ENTRA_PROVIDER_ID).toBe(ENTRA);
    expect(ENTRA_DOMAIN_UNVERIFIED_ERROR).toBe("EntraDomainUnverified");
  });
});
