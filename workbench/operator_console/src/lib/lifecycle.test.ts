// The head of a customer page: its tabs, its acts and what needs a person.

import { describe, expect, it } from "vitest";

import type { OrgRow } from "./format";
import { dateFact, headActs, needs, paysBy, planFact, statusWords, tabFrom, tabHref } from "./lifecycle";

const NOW = new Date("2026-12-28T06:00:00Z");
const ORG = (over: Partial<OrgRow> = {}): OrgRow => ({
  slug: "acme", name: "Acme", status: "active", subscription_status: "active", provider: "manual",
  trial_ends_at: null, current_period_end: "2027-01-15T00:00:00Z", export_until: null,
  credit_balance: "0", mrr_paise: 1_250_000, live_keys: 1, seats: [], ...over,
});
const acts = (status: string, slug = "acme") => headActs({ slug, status });

describe("the tabs", () => {
  it("accept a known tab and fall back to the overview", () => {
    expect(tabFrom("billing")).toBe("billing");
    expect(tabFrom(["people"])).toBe("people");
    // `access` is an old address. The overview holds the keys now.
    for (const t of ["access", "nonsense", undefined]) expect(tabFrom(t)).toBe("overview");
  });
  it("keep the period, and carry nothing else of the address", () => {
    expect(tabHref("acme", "overview")).toBe("/customers/acme");
    expect(tabHref("acme", "people", { range: "90d", tab: "billing", other: "x" })).toBe(
      "/customers/acme?tab=people&range=90d");
    expect(tabHref("a/b", "billing", { from: "2026-01-01", to: "2026-02-01" })).toBe(
      "/customers/a%2Fb?tab=billing&from=2026-01-01&to=2026-02-01");
  });
});

describe("the acts of a state", () => {
  it("offers only the moves that the state allows", () => {
    expect(acts("trial").map((a) => a.target)).toEqual(["active", "suspended", "cancelled"]);
    expect(acts("active").map((a) => a.target)).toEqual(["suspended", "cancelled"]);
    expect(acts("cancelled").map((a) => a.target)).toEqual(["active", "deleted"]);
  });
  it("🔴 takes the typed short ID for a delete and a purge, and for nothing else", () => {
    for (const s of ["trial", "active", "past_due", "suspended", "cancelled", "deleted"]) {
      for (const a of acts(s)) {
        const worst = a.target === "deleted" || a.target === "purge";
        expect(a.typed, `${s} to ${a.target}`).toBe(worst);
        if (worst) expect(a.danger).toBe(true);
      }
    }
  });
  it("purges only a deleted customer, and never a tombstone", () => {
    expect(acts("deleted").map((a) => a.target)).toEqual(["purge"]);
    expect(acts("active").some((a) => a.target === "purge")).toBe(false);
    expect(acts("deleted", "acme-purged-0a1b2c")).toEqual([]);
  });
  it("🔴 says that a suspend keeps the sign-in, so that they can pay", () => {
    const line = acts("active")[0].line;
    expect(line).toContain("Sign-in and payment stay");
  });
  it("says what the purge does not reach", () => {
    expect(acts("deleted")[0].line).toMatch(/Invoices.*stay/);
  });
});

describe("what needs a person", () => {
  const text = (o: OrgRow) => needs(o, NOW).map((n) => n.text);
  it("says nothing for a healthy paying customer", () => {
    expect(text(ORG())).toEqual([]);
  });
  it("catches a paid plan under a trial account, the old two-activate trap", () => {
    expect(text(ORG({ status: "trial" }))[0]).toContain("End the trial");
  });
  it("names the state that stops them, and the end of the export", () => {
    expect(text(ORG({ status: "suspended" }))[0]).toContain("Sign-in still works");
    expect(text(ORG({ status: "cancelled", export_until: "2027-01-05T00:00:00Z" }))[0]).toContain("until 5 Jan");
    expect(text(ORG({ status: "deleted", slug: "acme-purged-0a1b2c" }))[0]).toContain("Purged");
  });
});

describe("the facts", () => {
  it("shows what they pay, and the state beside it when it is not healthy", () => {
    expect(planFact(ORG())).toEqual({ value: "₹12,500 / month", small: null, tone: null });
    expect(planFact(ORG({ subscription_status: "past_due" }))).toMatchObject({ small: "Overdue", tone: "danger" });
    expect(planFact(ORG({ status: "trial", subscription_status: null, mrr_paise: 0 })).value).toBe("Trial");
  });
  it("names the day that matters next", () => {
    expect(dateFact(ORG(), NOW)).toEqual({ label: "Renews", value: "15 Jan" });
    expect(dateFact(ORG({ status: "trial", trial_ends_at: "2026-12-30T00:00:00Z" }), NOW)).toEqual({ label: "Ends", value: "30 Dec" });
    expect(dateFact(ORG({ status: "cancelled" }), NOW)).toEqual({ label: "Export ends", value: "—" });
  });
  it("says how they pay, and a word for the state", () => {
    expect([paysBy(null), paysBy("manual"), paysBy("razorpay"), paysBy("x")]).toEqual(["Nothing yet", "Bank", "Razorpay", "x"]);
    expect(statusWords({ slug: "acme", status: "past_due" })).toBe("Past due");
  });
});
