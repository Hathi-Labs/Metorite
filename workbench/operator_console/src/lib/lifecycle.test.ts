// The head of a customer page: its tabs, its acts and what needs a person.

import { describe, expect, it } from "vitest";

import type { OrgRow } from "./format";
import { customerMoney } from "./money";
import type { OrgUsageRow } from "./usage";
import { dateFact, estimateWhy, headActs, needs, paysBy, perDayTip, planFact, statusWords, tabFrom, tabHref } from "./lifecycle";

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
  it("🔴 says what the purge does not reach", () => {
    const line = acts("deleted")[0].line;
    expect(line).toMatch(/^Permanent\. Chat, email, WhatsApp, meetings, My Tasks and CRM stay\.$/);
    expect(line).not.toContain("Invoices");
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
    // The Console stores `trial`. The page once showed that code as it was.
    for (const subscription_status of [null, "trial"]) {
      expect(planFact(ORG({ status: "trial", subscription_status, mrr_paise: 0 })).value).toBe("Trial");
    }
  });
  it("🔴 an active plan with no payment on record says so beside its price", () => {
    expect(planFact(ORG({ provider: null, current_period_end: null }))).toEqual({
      value: "₹12,500 / month", small: "Not paid", tone: null,
    });
  });
  it("says credits below zero one time, with or without the usage read", () => {
    const words = (use: OrgUsageRow | null) => needs(ORG({ credit_balance: "-20" }), NOW, use).map((n) => n.text);
    expect(words(null)).toEqual(["Credits below zero"]);
    expect(words(USE({ balance: "-20" }))).toEqual(["Below zero, still served"]);
  });
  it("says who asked for credits, how many and when", () => {
    const credit_request = { credits: 5000, at: "2026-12-29T06:40:00Z", by: "a@x.example" };
    const [n] = needs(ORG({ credit_request }), NOW).map((x) => x.text);
    expect(n).toMatch(/^Asked for 5,000 credits: a@x\.example, /);
  });
  it("does not say No credits beside Blocked at zero", () => {
    const org = ORG({ credit_balance: "0", credit_notice: "out" });
    expect(needs(org, NOW, null).map((n) => n.text)).toEqual(["No credits"]);
    const walled = USE({ balance: "0", refusals: 3, calls: 0 });
    expect(needs(org, NOW, walled).map((n) => n.text)).toEqual(["Blocked at zero"]);
  });
  it("names the day that matters next", () => {
    expect(dateFact(ORG(), NOW)).toEqual({ label: "Renews", value: "15 Jan", small: null });
    expect(dateFact(ORG({ status: "trial", trial_ends_at: "2026-12-30T00:00:00Z", current_period_end: null }), NOW)).toEqual({ label: "Ends", value: "30 Dec", small: null });
    expect(dateFact(ORG({ status: "cancelled" }), NOW)).toMatchObject({ label: "Export ends", value: "—" });
  });
  it("🔴 shows the paid period beside a trial end, when both exist", () => {
    expect(dateFact(ORG({ status: "trial", trial_ends_at: "2026-12-30T00:00:00Z" }), NOW)).toEqual({
      label: "Ends", value: "30 Dec", small: "paid to 15 Jan" });
    expect(dateFact(ORG({ status: "deleted" }), NOW).small).toBeNull();
  });
  it("says how they pay, and a word for the state", () => {
    expect([paysBy(null), paysBy("manual"), paysBy("razorpay"), paysBy("x")]).toEqual(["Nothing yet", "Bank", "Razorpay", "x"]);
    expect(statusWords({ slug: "acme", status: "past_due" })).toBe("Past due");
  });
});

const USE = (over: Partial<OrgUsageRow> = {}): OrgUsageRow => ({
  slug: "acme", name: "Acme", calls: 10, credits: "100", members: 1, costUsd: "1", balance: "500", lastSeen: null,
  marginRatio: null, runwayDays: 30, silent: false, refusals: 0, unbilledCalls: 0, unbilledTokens: 0,
  paidCredits: "100", paidValueInr: "100", unpricedPaidCredits: "0", freeCredits: "0", unbackedCredits: "0",
  costedShare: "1", creditsLast7Days: "70", ...over,
});

describe("what the use says", () => {
  const text = (u: Partial<OrgUsageRow>) => needs(ORG(), NOW, USE(u)).map((n) => n.text);
  it("🔴 names a customer who is blocked, silent, or served below zero", () => {
    expect(text({})).toEqual([]);
    expect(text({ balance: "-20" })).toEqual(["Below zero, still served"]);
    expect(text({ balance: "-20", aiStopsAtZero: true })).toEqual(["Below zero, AI stopped"]);
    expect(text({ balance: "0", refusals: 3, calls: 0 })).toEqual(["Blocked at zero"]);
    // Refused for another reason: the balance is not the cause.
    expect(text({ balance: "9", refusals: 3, calls: 0 })).toEqual(["Every AI call refused"]);
    expect(text({ silent: true })).toEqual(["No AI use lately"]);
  });
  const money = (u: Partial<OrgUsageRow>) => customerMoney({
    row: USE(u), price: { inrPerCredit: 1, inrPerUsd: 85 }, seatsMonthlyInr: 0, seatsBought: null, windowDays: 30, drawsSince: null, now: NOW });
  it("🔴 says why a figure is an estimate, for each note of the money model", () => {
    const why = (u: Partial<OrgUsageRow>) => estimateWhy(money(u).estimateNotes);
    expect(money({}).estimateNotes).toEqual([]);
    expect(why({ costedShare: "0.5" })).toBe("No cost on some calls");
    expect(why({ unpricedPaidCredits: "40" })).toBe("No price on some credits");
    expect(why({ paidCredits: "0" })).toBe("No source for older credits");
  });
  it("says the credits a day, and nothing when that is not known", () => {
    expect(perDayTip(money({}))).toBe("Uses 10 a day, over 7 days");
    expect(perDayTip(money({ creditsLast7Days: null }))).toBeUndefined();
    expect(perDayTip(null)).toBeUndefined();
  });
});
