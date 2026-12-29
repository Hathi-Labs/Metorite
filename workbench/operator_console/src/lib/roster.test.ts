// The customer roster — WS-31, the operator UX rebuild.
//
// ⚠️ The subject is what an operator SEES FIRST. The old page listed customers
// in arrival order with four lifecycle counts, and answered neither question a
// person opens it with: *is anything wrong*, and *with whom*.
//
// This app's suite has no React renderer, so the ordering and the flags are
// pure functions and this file is the fence.

import { describe, expect, it } from "vitest";

import type { OrgRow, SeatRow } from "./format";
import type { CustomerMoney } from "./money";
import {
  attentionFlags,
  filterRoster,
  matchesQuery,
  isDeleted,
  moneyNote,
  nextSort,
  sortBy,
  sortRoster,
} from "./roster";

const NOW = new Date("2026-08-29T00:00:00Z");
const inDays = (n: number) =>
  new Date(NOW.getTime() + n * 86400_000).toISOString();

// ⚠️ `oversubscribed` is the SERVER's flag, not something `seatsTotals`
// derives — it ORs the flag across plans while summing the counts. The fixture
// therefore sets it explicitly, and the default mirrors the server's own rule
// so a test cannot accidentally assert against an impossible row.
const SEATS = (
  purchased: number,
  assigned: number,
  oversubscribed = assigned > purchased,
): SeatRow[] => [
  {
    plan_slug: "core",
    purchased,
    assigned,
    available: Math.max(0, purchased - assigned),
    oversubscribed,
  },
];

const ORG = (over: Partial<OrgRow> = {}): OrgRow => ({
  slug: "acme",
  name: "Acme Ltd",
  status: "active",
  subscription_status: "active",
  provider: "manual",
  trial_ends_at: null,
  current_period_end: "2030-01-15",
  export_until: null,
  credit_balance: "0",
  mrr_paise: 100_000,
  seats: SEATS(10, 4),
  ...over,
});

describe("what wants a human today", () => {
  it("🔴 flags credits below zero, and the Alerts filter counts it", () => {
    const owing = ORG({ slug: "owing", credit_balance: "-0.5" });
    expect(attentionFlags(owing, NOW)).toEqual([{ kind: "owing", label: "Credits below zero", tone: "danger" }]);
    const rows = [ORG({ slug: "zero", credit_balance: "0" }), owing, ORG({ slug: "ok", credit_balance: "12" })];
    expect(filterRoster(rows, "", "attention", NOW).map((o) => o.slug)).toEqual(["owing"]);
    expect(attentionFlags(ORG({ status: "deleted", credit_balance: "-5" }), NOW)).toEqual([]);
  });

  it("🔴 says No credits and Low credits only on the word of the Console", () => {
    const labels = (over: Partial<OrgRow>) => attentionFlags(ORG(over), NOW).map((f) => f.label);
    expect(labels({ credit_balance: "0" })).toEqual([]);
    expect(labels({ credit_balance: "0", credit_notice: "out" })).toEqual(["No credits"]);
    expect(labels({ credit_balance: "300", credit_notice: "low" })).toEqual(["Low credits"]);
    const credit_request = { credits: 5000, at: "2026-12-29T06:40:00Z", by: "a@x.example" };
    expect(labels({ credit_balance: "300", credit_request })).toEqual(["Asked for credits"]);
    expect(labels({ status: "deleted", credit_balance: "300", credit_request })).toEqual([]);
    // Below zero says more, so it stands alone.
    expect(labels({ credit_balance: "-1", credit_notice: "out" })).toEqual(["Credits below zero"]);
    expect(labels({ status: "deleted", credit_balance: "0", credit_notice: "out" })).toEqual([]);
  });

  it("says nothing about a healthy paying customer", () => {
    expect(attentionFlags(ORG(), NOW)).toEqual([]);
  });

  it("flags a trial about to end", () => {
    const f = attentionFlags(
      ORG({ status: "trial", trial_ends_at: inDays(3) }),
      NOW,
    );
    expect(f.map((x) => x.kind)).toContain("trial-ending");
    expect(f[0].label).toBe("Ends in 3 days");
  });

  it("distinguishes an EXPIRED trial from one merely ending", () => {
    // 🔴 Different actions. One is a sales call this week; the other is a
    // customer already locked out who thinks we are broken.
    const f = attentionFlags(
      ORG({ status: "trial", trial_ends_at: inDays(-2) }),
      NOW,
    );
    expect(f[0].kind).toBe("trial-expired");
    expect(f[0].tone).toBe("danger");
  });

  it("does not flag a trial that is comfortably far off", () => {
    expect(
      attentionFlags(ORG({ status: "trial", trial_ends_at: inDays(30) }), NOW),
    ).toEqual([]);
  });

  it("🔴 flags an ACTIVE customer who is oversubscribed", () => {
    // ⚠️ The whole reason attention is not a status. This customer is active,
    // paying, and using six seats nobody is billed for.
    const f = attentionFlags(ORG({ seats: SEATS(4, 10) }), NOW);
    expect(f[0].kind).toBe("oversubscribed");
    expect(f[0].label).toContain("6");
  });

  it("🔴 does not print '0 unpaid seats' when the flag and the sum disagree", () => {
    // ⚠️ `seatsTotals` ORs `oversubscribed` across plans while SUMMING the
    // counts. An org over on one plan and under on another is genuinely
    // oversubscribed with a difference of zero — and the first version of this
    // label subtracted, so it rendered "0 unpaid seats" and, on the
    // under-heavy case, a negative number.
    const f = attentionFlags(ORG({ seats: SEATS(10, 10, true) }), NOW);
    expect(f[0].kind).toBe("oversubscribed");
    expect(f[0].label).toBe("Seats over");
    expect(f[0].label).not.toContain("0 unpaid");
  });

  it("still quantifies when the sum agrees with the flag", () => {
    const f = attentionFlags(ORG({ seats: SEATS(4, 10) }), NOW);
    expect(f[0].label).toBe("6 unpaid seats");
  });

  it("leads with the thing that costs money when several apply", () => {
    // Ordering is contractual: the caller renders these in order and a row with
    // three chips must lead with the most expensive.
    const f = attentionFlags(
      ORG({
        status: "trial",
        subscription_status: "past_due",
        trial_ends_at: inDays(1),
        seats: SEATS(1, 5),
      }),
      NOW,
    );
    expect(f[0].kind).toBe("past-due");
    expect(f).toHaveLength(3);
  });
});

describe("a full customer", () => {
  it("is an alert on a trial, and none on a paid plan", () => {
    // A full trial is the moment to sell. A paid customer uses what it bought.
    const trial = ORG({ status: "trial", trial_ends_at: inDays(60), seats: SEATS(5, 5) });
    expect(attentionFlags(trial, NOW).map((f) => f.label)).toEqual(["No free seat"]);
    expect(attentionFlags(ORG({ seats: SEATS(5, 5) }), NOW)).toEqual([]);
  });
  it("🔴 a plan that ended under an active account is an alert", () => {
    expect(attentionFlags(ORG({ subscription_status: "canceled" }), NOW)[0].label).toBe("Plan cancelled");
    // A cancelled account says it by its state.
    expect(attentionFlags(ORG({ status: "cancelled", subscription_status: "canceled" }), NOW)).toEqual([]);
  });
});

describe("deleted customers", () => {
  const rows = [ORG(), ORG({ slug: "gone", status: "deleted", seats: SEATS(1, 9) })];
  it("are in their own list, and in no other", () => {
    expect(filterRoster(rows, "", "deleted", NOW).map((o) => o.slug)).toEqual(["gone"]);
    for (const f of ["all", "attention", "active"] as const) {
      expect(filterRoster(rows, "", f, NOW).map((o) => o.slug), f).not.toContain("gone");
    }
    expect(isDeleted(rows[0])).toBe(false);
  });
});

describe("the sort of a column", () => {
  const rows = [ORG({ slug: "a", credit_balance: "5" }), ORG({ slug: "b", credit_balance: "30" }), ORG({ slug: "c", credit_balance: "" })];
  const by = (dir: "asc" | "desc") => sortBy(rows, {}, { key: "credits", dir }, NOW).map((o) => o.slug);
  it("🔴 puts a value that is not known last in both directions", () => {
    expect(by("desc")).toEqual(["b", "a", "c"]);
    expect(by("asc")).toEqual(["a", "b", "c"]);
  });
  it("goes: this column, the other way, the first order again", () => {
    const one = nextSort(null, "credits");
    expect(one).toEqual({ key: "credits", dir: "desc" });
    const two = nextSort(one, "credits");
    expect(two).toEqual({ key: "credits", dir: "asc" });
    expect(nextSort(two, "credits")).toBeNull();
    expect(nextSort(two, "name")).toEqual({ key: "name", dir: "asc" });
  });
});

describe("moneyNote", () => {
  const m = (value: number | null, estimated = false) => ({ profit: { value, estimated } }) as CustomerMoney;
  it("says what is an estimate and what is not known, and is silent on exact money", () => {
    expect(moneyNote([m(5)], null, 30, NOW)).toBeNull();
    expect(moneyNote([m(5, true)], null, 30, NOW)).toBe("Some profit is an estimate");
    expect(moneyNote([m(5, true)], inDays(-3), 30, NOW)).toBe("Profit before 26 Aug is an estimate");
    expect(moneyNote([m(5), null], null, 30, NOW)).toBe("Money not known for 1");
    expect(moneyNote([m(null)], null, 30, NOW)).toBe("No credit price is saved");
  });
});

describe("finding one customer", () => {
  it("matches the SLUG, not only the display name", () => {
    // ⚠️ The slug is what is in a URL, a ticket and a log line — it is what an
    // operator has in their clipboard.
    expect(matchesQuery(ORG(), "acme")).toBe(true);
    expect(matchesQuery(ORG({ name: "Totally Different" }), "acme")).toBe(true);
  });

  it("is case-insensitive and ignores surrounding space", () => {
    expect(matchesQuery(ORG(), "  ACME ")).toBe(true);
  });

  it("an empty query matches everything rather than nothing", () => {
    expect(matchesQuery(ORG(), "")).toBe(true);
  });
});

describe("filtering", () => {
  const ROWS = [
    ORG({ slug: "healthy" }),
    ORG({ slug: "trialling", status: "trial", trial_ends_at: inDays(2) }),
    ORG({ slug: "susp", status: "suspended" }),
  ];

  it("has an ATTENTION filter, which is the point of the page", () => {
    expect(filterRoster(ROWS, "", "attention", NOW).map((o) => o.slug)).toEqual([
      "trialling",
    ]);
  });

  it("combines the query with the filter", () => {
    expect(filterRoster(ROWS, "susp", "suspended", NOW)).toHaveLength(1);
    expect(filterRoster(ROWS, "susp", "active", NOW)).toHaveLength(0);
  });

  it("returns everything under `all` with no query", () => {
    expect(filterRoster(ROWS, "", "all", NOW)).toHaveLength(3);
  });
});

describe("ordering", () => {
  it("🔴 puts whoever needs a human at the top", () => {
    // The old default was arrival order, which is meaningless.
    const rows = [
      ORG({ slug: "fine", mrr_paise: 900_000 }),
      ORG({ slug: "broken", mrr_paise: 1, seats: SEATS(1, 4) }),
    ];
    expect(sortRoster(rows, NOW)[0].slug).toBe("broken");
  });

  it("puts money lost now over a longer list of small things", () => {
    const small = ORG({ slug: "small", status: "trial", trial_ends_at: inDays(2), seats: SEATS(5, 5) });
    const failed = ORG({ slug: "failed", subscription_status: "past_due", mrr_paise: 1 });
    expect(sortRoster([small, failed], NOW)[0].slug).toBe("failed");
  });

  it("then ranks by revenue", () => {
    const rows = [
      ORG({ slug: "small", mrr_paise: 1 }),
      ORG({ slug: "big", mrr_paise: 900_000 }),
    ];
    expect(sortRoster(rows, NOW).map((o) => o.slug)).toEqual(["big", "small"]);
  });

  it("does not mutate the array it was given", () => {
    // A big plan that nobody paid for does not lead a small one that pays.
    const plans = [ORG({ slug: "free", mrr_paise: 900_000, provider: null, current_period_end: null }), ORG({ slug: "pays", mrr_paise: 1 })];
    expect(sortRoster(plans, NOW).map((o) => o.slug)).toEqual(["pays", "free"]);
    const rows = [ORG({ slug: "a", mrr_paise: 1 }), ORG({ slug: "b", mrr_paise: 2 })];
    sortRoster(rows, NOW);
    expect(rows.map((o) => o.slug)).toEqual(["a", "b"]);
  });
});
