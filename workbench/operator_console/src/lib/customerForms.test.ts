// The bodies and the refusals of the forms on the customer page.

import { describe, expect, it } from "vitest";

import {
  asksAbsent, countBlocked, countBody, creditsBlocked, creditsBody, halfStarted, keyFrom,
  planBlocked, planBody, receiptText, type CreditForm,
} from "./customerForms";

const credits = (over: Partial<CreditForm> = {}): CreditForm => ({ credits: "500", kind: "grant", ref: "", paid: "", ...over });

describe("credits", () => {
  it("🔴 a bank payment needs its reference, because nobody can check it without one", () => {
    expect(creditsBlocked(credits({ kind: "manual" }))).toBe("Type the bank reference");
    expect(creditsBlocked(credits({ kind: "manual", ref: "  " }))).not.toBeNull();
    expect(creditsBlocked(credits({ kind: "manual", ref: "UTR1" }))).toBeNull();
    expect(creditsBlocked(credits())).toBeNull();
  });
  it("needs a number, and an amount that is money", () => {
    for (const bad of ["", " ", "0", "ten"]) expect(creditsBlocked(credits({ credits: bad })), bad).not.toBeNull();
    // A correction can take credits away. A payment cannot.
    expect(creditsBlocked(credits({ kind: "adjustment", credits: "-50" }))).toBeNull();
    for (const paid of ["-1", "1.234", "x"]) {
      expect(creditsBlocked(credits({ kind: "manual", ref: "U", paid })), paid).toBe("Check the amount");
    }
  });
  it("sends the credits as text, and the paid amount only for a bank payment", () => {
    expect(creditsBody("acme", credits({ credits: " 0.10 ", paid: "9" }))).toEqual({ org_slug: "acme", credits: "0.10", reason: "grant" });
    expect(creditsBody("acme", credits({ kind: "manual", ref: " UTR1 ", paid: "600.50" }))).toEqual({
      org_slug: "acme", credits: "500", reason: "manual", ref: "UTR1", price_paid_inr: "600.50" });
  });
});

describe("the seat count", () => {
  const seats = [{ plan_slug: "core", purchased: 9, assigned: 4, available: 5, oversubscribed: false }];
  const form = (count: string, reason = "growth") => ({ plan: "core", count, reason });
  it("never goes below the seats in use, and always says why", () => {
    expect(countBlocked(form("3"), seats)).toContain("4 in use");
    expect(countBlocked(form("4"), seats)).toBeNull();
    for (const bad of ["", "2.5", "-1", "x"]) expect(countBlocked(form(bad), seats), bad).not.toBeNull();
    expect(countBlocked(form("9", " x "), seats)).toBe("Say why");
    expect(countBody("acme", form("12", " growth "))).toEqual({ org_slug: "acme", plan_slug: "core", seats: 12, reason: "growth" });
  });
});

describe("the paid plan", () => {
  const form = { plan: "core", seats: "5", credits: "", reference: "" };
  it("sends the seats as a number, and an empty field not at all", () => {
    expect(planBody("acme", form)).toEqual({ org_slug: "acme", plan_slug: "core", seats: 5 });
    expect(planBody("acme", { ...form, credits: " 100 ", reference: " N1 " })).toMatchObject({ credits: "100", reference: "N1" });
    expect(planBlocked(form)).toBeNull();
    for (const seats of ["", "0", "1.5"]) expect(planBlocked({ ...form, seats }), seats).not.toBeNull();
    expect(planBlocked({ ...form, plan: "" })).not.toBeNull();
  });
  it("🔴 a half start says that the plan DID start, and keeps the reason", () => {
    expect(halfStarted("Not now.")).toMatch(/^The plan started\..*admin.*Not now\.$/);
  });
});

describe("the new key and the purge", () => {
  it("reads a whole key only", () => {
    const key = { prefix: "cc_live_fixture", token: "cc_live_fixture_notarealsecret" };
    expect(keyFrom(key)).toEqual(key);
    for (const bad of [null, "x", {}, { prefix: "p" }, { prefix: "", token: "t" }]) expect(keyFrom(bad)).toBeNull();
  });
  it("🔴 asks again only for an explicit mark", () => {
    expect(asksAbsent('{"needs_accept_absent":true}')).toBe(true);
    for (const t of ["", "null", "{}", '{"needs_accept_absent":"true"}', "<html>"]) expect(asksAbsent(t), t).toBe(false);
  });
  it("keeps a receipt that is not JSON word for word", () => {
    expect(receiptText('{"a":1}')).toBe('{\n  "a": 1\n}');
    expect(receiptText("plain")).toBe("plain");
  });
});
