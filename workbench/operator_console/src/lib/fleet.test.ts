// WS-50 slice 4 — money across every customer (D94). The fence for `lib/fleet.ts`.

import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  creditsOf,
  dayBars,
  daysCell,
  estimateMark,
  fleetFacts,
  fleetMoney,
  marginCell,
  moneyHref,
  nextSort,
  rowMarks,
  rowTips,
  sortFleet,
  spikeWords,
} from "./fleet";
import type { OrgRow } from "./format";
import { rangeFrom } from "./range";
import type { OrgUsageRow, OrgUsageView } from "./usage";
import { SRC, code } from "./walk.testkit";

const NOW = new Date("2026-10-09T00:00:00Z");

function org(slug: string, mrrPaise: number, seats = 2): OrgRow {
  return {
    slug,
    name: slug.toUpperCase(),
    status: "active",
    subscription_status: "active",
    provider: "manual",
    trial_ends_at: null,
    current_period_end: "2030-01-15",
    export_until: null,
    credit_balance: "100",
    mrr_paise: mrrPaise,
    seats: [{ plan_slug: "core", purchased: seats, assigned: seats, available: 0, oversubscribed: false }],
  } as OrgRow;
}

describe("seat money needs a payment on record", () => {
  const charged = (over: Partial<OrgRow>, days = 30) =>
    fleetMoney([{ ...org("a", 250_000), ...over }], view([usage("a", { credits: "0" })], { windowDays: days }), NOW).rows[0].money!;
  it("🔴 an active customer with no payment earns nothing, and Profit follows", () => {
    // The lifecycle act sets a customer active and saves neither field.
    const free = charged({ provider: null, current_period_end: null });
    expect(free.seats.value).toBe(0);
    expect(free.profit.value).toBe(free.charged.value! - free.aiCost.value!);
    expect(charged({}).seats.value).toBe(2500);
    expect(charged({}).profit.value! - free.profit.value!).toBe(2500);
  });
  it("needs both the provider and a paid period", () => {
    expect(charged({ provider: null }).seats.value).toBe(0);
    expect(charged({ current_period_end: null }).seats.value).toBe(0);
  });
  it("🔴 keeps the money of a customer who pays by bank after the first month", () => {
    // The Console refuses a second activation, so the end date stays in the past.
    expect(charged({ current_period_end: "2026-02-01" }).seats.value).toBe(2500);
    expect(charged({ current_period_end: "2026-02-01" }, 7).seats.value).toBeCloseTo(583.33, 2);
  });
});

function usage(slug: string, over: Partial<OrgUsageRow> = {}): OrgUsageRow {
  return {
    slug,
    name: slug,
    calls: 10,
    credits: "100",
    members: 1,
    costUsd: "1",
    balance: "500",
    lastSeen: null,
    marginRatio: null,
    runwayDays: 30,
    silent: false,
    refusals: 0,
    unbilledCalls: 0,
    unbilledTokens: 0,
    paidCredits: "100",
    paidValueInr: "100",
    unpricedPaidCredits: "0",
    freeCredits: "0",
    unbackedCredits: "0",
    costedShare: "1",
    ...over,
  };
}

function view(rows: OrgUsageRow[], over: Partial<OrgUsageView> = {}): Partial<OrgUsageView> {
  return {
    windowDays: 30,
    rows,
    drawsSince: "2026-08-01T00:00:00Z",
    inrPerCredit: "1",
    usdToInr: "85",
    ...over,
  };
}

const CLEAN = { orgs: 0, calls: 0, tokens: 0 };

describe("the price of a seat", () => {
  const how = (o: OrgRow) => fleetMoney([o], view([usage("a")]), NOW).rows[0].money!.seats.how;
  const line = (plan_slug: string, purchased: number) =>
    ({ plan_slug, purchased, assigned: 0, available: purchased, oversubscribed: false });

  it("is said for seats on one plan, and a plan with no seats does not count", () => {
    expect(how(org("a", 500_000, 10))).toContain("10 seats × ₹500 a month");
    expect(how({ ...org("a", 500_000), seats: [line("core", 10), line("pro", 0)] })).toContain("10 seats × ₹500");
  });
  it("is not said when free pilot seats of a second tier would make it false", () => {
    const said = how({ ...org("a", 500_000), seats: [line("core", 10), line("pro", 5)] });
    expect(said).toContain("₹5,000 a month");
    expect(said).not.toMatch(/seats ×|333/);
  });
});

describe("fleetMoney", () => {
  const fleet = fleetMoney(
    [org("a", 100_000), org("b", 0)],
    view([usage("a"), usage("b", { costUsd: "10" })]),
    NOW,
  );

  it("joins each customer to its usage row through the one money model", () => {
    const a = fleet.rows.find((r) => r.org.slug === "a")!;
    // Seats ₹1,000 + bought credits ₹100; AI cost $1 × 85.
    expect(a.money?.charged.value).toBe(1100);
    expect(a.money?.aiCost.value).toBe(85);
  });

  it("totals charged, AI cost and profit across customers", () => {
    expect(fleet.totals.charged).toBe(1200);
    expect(fleet.totals.aiCost).toBe(85 + 850);
    expect(fleet.totals.profit).toBe(1200 - 935);
  });

  it("states the AI margin apart from seats", () => {
    // AI alone: ₹200 of bought credits against ₹935 of AI cost, none free.
    expect(fleet.totals.aiRevenue).toBe(200);
    expect(fleet.totals.aiMargin).toBeCloseTo((200 - 935) / 200);
  });

  it("leaves free calls out of the AI margin: they are Given away, not price", () => {
    const f = fleetMoney(
      [org("t", 0)],
      view([usage("t", { paidCredits: "50", paidValueInr: "50", freeCredits: "50", costUsd: "0.4" })]),
      NOW,
    );
    // AI cost ₹34, half of it on free credits: ₹17 paid cost against ₹50.
    expect(f.totals.aiMargin).toBeCloseTo((50 - 17) / 50);
  });

  it("counts the customers that lose money", () => {
    // b: ₹100 charged, ₹850 AI cost.
    expect(fleet.totals.losing).toBe(1);
  });

  it("sorts biggest first, or least profit first", () => {
    const slugs = (by: "charged" | "profit", dir: "asc" | "desc") => sortFleet(fleet.rows, { by, dir }).map((r) => r.org.slug);
    expect(slugs("charged", "desc")).toEqual(["a", "b"]);
    expect(slugs("profit", "asc")).toEqual(["b", "a"]);
    // The first click on Profit leads with the loss, and the second turns it.
    expect(nextSort({ by: "charged", dir: "desc" }, "profit")).toEqual({ by: "profit", dir: "asc" });
    expect(nextSort({ by: "profit", dir: "asc" }, "profit")).toEqual({ by: "profit", dir: "desc" });
  });
});

describe("a customer missing from the usage read", () => {
  const fleet = fleetMoney([org("a", 100_000), org("gone", 50_000)], view([usage("a")]), NOW);

  it("is unknown, never zero", () => {
    expect(fleet.rows.find((r) => r.org.slug === "gone")?.money).toBeNull();
  });

  it("is left out of the totals, and the totals say so", () => {
    expect(fleet.totals.missing).toBe(1);
    expect(fleet.totals.estimated).toBe(true);
    expect(fleetFacts(fleet, CLEAN, 0)).toContainEqual(expect.objectContaining({ key: "missing", text: "1 customer left out" }));
  });

  it("sorts last in both directions", () => {
    for (const dir of ["asc", "desc"] as const) {
      expect(sortFleet(fleet.rows, { by: "profit", dir }).at(-1)?.org.slug).toBe("gone");
    }
  });

  it("still knows its credits, from the customer list", () => {
    const gone = fleet.rows.find((r) => r.org.slug === "gone")!;
    expect(creditsOf(gone)).toBe(100);
    expect(creditsOf({ ...gone, org: { ...gone.org, credit_balance: null as never } })).toBeNull();
    expect(marginCell(gone)).toBe("—");
  });
});

describe("a failed usage read", () => {
  it("leaves every total unknown, never ₹0", () => {
    const fleet = fleetMoney([org("a", 100_000)], null, NOW);
    expect(fleet.totals.charged).toBeNull();
    expect(fleet.totals.aiCost).toBeNull();
    expect(fleet.totals.profit).toBeNull();
    expect(fleet.totals.missing).toBe(1);
  });
});

describe("no credit price", () => {
  it("cannot total the money, and says the price was not saved", () => {
    const fleet = fleetMoney(
      [org("a", 100_000)],
      view([usage("a")], { inrPerCredit: null, usdToInr: null }),
      NOW,
    );
    expect(fleet.price).toBeNull();
    expect(fleet.priceReported).toBe(true);
    expect(fleet.totals.aiCost).toBeNull();
    expect(fleet.totals.profit).toBeNull();
  });

  it("tells an old Console (no price field) apart from an unsaved price", () => {
    const old = view([usage("a")]);
    delete old.inrPerCredit;
    delete old.usdToInr;
    expect(fleetMoney([org("a", 0)], old, NOW).priceReported).toBe(false);
  });
});

// ── The honesty facts: each one is a word, a tone or a tip, and none is lost ──

describe("the facts under the four figures", () => {
  const facts = (rows: OrgUsageRow[], unbilled = CLEAN) =>
    fleetFacts(fleetMoney(rows.map((r) => org(r.slug, 100_000)), view(rows), NOW), unbilled, 0);
  const keys = (rows: OrgUsageRow[], unbilled = CLEAN) => facts(rows, unbilled).map((f) => f.key);

  it("says nothing when every figure is exact", () => expect(keys([usage("a")])).toEqual([]));

  it("🔴 a call that was served and not billed leads, in danger", () => {
    const [first] = facts([usage("a")], { orgs: 2, calls: 12, tokens: 1840 });
    expect(first).toMatchObject({ key: "unbilled", text: "12 calls not billed", tone: "danger" });
    expect(first.tip).toContain("2 customers");
    expect(first.tip).toContain("1,840 tokens");
  });

  it("money owed is stated apart from We charged", () => {
    expect(facts([usage("a", { balance: "-120" })])).toContainEqual(
      expect.objectContaining({ key: "owed", text: "₹120 owed", tone: "danger" }),
    );
  });

  it("says how many lose money and how many are silent, and never zero of them", () => {
    const f = fleetMoney([org("a", 0), org("b", 0)], view([usage("a", { costUsd: "10" }), usage("b", { costUsd: "10" })]), NOW);
    const texts = (silent: number) => fleetFacts(f, CLEAN, silent).map((x) => x.text);
    expect(texts(1)).toEqual(["2 losing money", "1 silent"]);
    expect(texts(0)).toEqual(["2 losing money"]);
    expect(keys([usage("a")])).toEqual([]);
  });

  it("an estimate is said, and a free credit is given away", () => {
    expect(keys([usage("a", { costedShare: "0.6" })])).toContain("estimate");
    expect(keys([usage("a", { credits: "200", freeCredits: "100" })])).toContain("given");
  });
});

describe("an estimated profit is marked on its row", () => {
  const marks = (over: Partial<OrgUsageRow>, price = {}) =>
    estimateMark(fleetMoney([org("a", 0)], view([usage("a", over)], price), NOW).rows[0].money);

  it("in a word, and only when there is a profit to mark", () => {
    expect(marks({})).toEqual([]);
    expect(marks({ costedShare: "0.5" })).toMatchObject([{ text: "Estimate", tip: "Some calls have no recorded cost" }]);
    expect(marks({ costedShare: "0.5" }, { inrPerCredit: null, usdToInr: null })).toEqual([]);
    expect(estimateMark(null)).toEqual([]);
  });

  it("the row says why, on the profit", () => {
    const f = fleetMoney([org("a", 0)], view([usage("a", { costedShare: "0.5" })]), NOW);
    expect(rowTips(f.rows[0].money!, f.price).profit).toBe("Estimate: some calls have no recorded cost");
    expect(rowTips(f.rows[0].money!, f.price).aiCost).toBe("Vendor bill $1.00 at ₹85 per $");
  });
});

describe("what a person must know about a customer", () => {
  const keys = (over: Partial<OrgUsageRow>, silent = false) => rowMarks(usage("a", over), silent).map((f) => f.key);

  it("blocked, not billed and silent are three facts", () => {
    expect(keys({})).toEqual([]);
    expect(keys({ calls: 0, refusals: 4 })).toEqual(["blocked"]);
    expect(keys({ calls: 9, refusals: 4 })).toEqual([]);
    expect(keys({ unbilledCalls: 3 })).toEqual(["unbilled"]);
    expect(keys({ silent: true })).toEqual(["silent"]);
  });

  it("the Console can call a customer silent that has no usage row", () => {
    expect(rowMarks(undefined, true).map((f) => f.key)).toEqual(["silent"]);
  });

  it("below zero reads 0 days and says that we still serve them", () => {
    const cell = (over: Partial<OrgUsageRow>) => daysCell(fleetMoney([org("a", 0)], view([usage("a", over)]), NOW).rows[0].money!, NOW);
    expect(cell({ balance: "-1" })).toMatchObject({ text: "0", tone: "danger", tip: "Below zero, and still served" });
    expect(cell({ balance: "-1", aiStopsAtZero: true })).toMatchObject({ text: "0", tone: "danger", tip: "Below zero, AI stopped" });
    // No use is not zero days, and it is not "for ever".
    expect(cell({ runwayDays: null })).toMatchObject({ text: "No use", tone: null, muted: true });
    expect(cell({ runwayDays: 3 })).toMatchObject({ text: "3", tone: "danger" });
    expect(cell({ runwayDays: 90 })).toMatchObject({ text: "90", tone: null });
  });

  it("names the run-out day, in India", () => {
    const m = fleetMoney([org("a", 0)], view([usage("a", { runwayDays: 3, creditsLast7Days: "70" })]), NOW).rows[0].money!;
    expect(daysCell(m, new Date("2026-12-04T10:00:00Z")).tip).toBe("Runs out about 7 Dec. 10 credits a day");
    // 20:00 UTC is the next day in India, and another year says its number.
    expect(daysCell(m, new Date("2026-12-28T20:00:00Z")).tip).toContain("about 1 Jan 2027");
  });

  it("a trial that paid nothing has no margin, and the cell says Trial", () => {
    const o = { ...org("a", 0), status: "trial" } as OrgRow;
    const none = usage("a", { paidCredits: "0", paidValueInr: "0", freeCredits: "100" });
    expect(marginCell(fleetMoney([o], view([none]), NOW).rows[0])).toBe("Trial");
    expect(marginCell(fleetMoney([org("a", 0)], view([none]), NOW).rows[0])).toBe("—");
  });
});

describe("the daily chart", () => {
  it("marks a spike day, and says it in words for a phone", () => {
    const bars = dayBars([{ day: "2026-10-03", calls: 1, credits: "9000" }, { day: "2026-10-04", calls: 0, credits: "x" }], ["2026-10-03"]);
    expect(bars[0]).toMatchObject({ label: "3 Oct", value: 9000, odd: true, tip: "3 Oct: 9,000 credits. Over 5 times normal" });
    expect(bars[1]).toMatchObject({ value: 0, odd: false });
    expect(spikeWords(["2026-10-03"])).toBe("Unusual: 3 Oct");
    expect(spikeWords(["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04"])).toBe("Unusual: 1 Oct, 2 Oct, 3 Oct, and 1 more");
    expect(spikeWords([])).toBeNull();
  });
});

describe("the two tabs", () => {
  it("keep the period, a custom one too", () => {
    const at = (p: Record<string, string>) => rangeFrom(p, NOW);
    expect(moneyHref(at({}), "customer")).toBe("/money");
    expect(moneyHref(at({}), "vendor")).toBe("/money?by=vendor");
    expect(moneyHref(at({ range: "7d" }), "customer")).toBe("/money?range=7d");
    const custom = moneyHref(at({ range: "custom", from: "2026-09-01", to: "2026-09-09" }), "vendor");
    expect(Object.fromEntries(new URL(custom, "http://x").searchParams)).toEqual({
      range: "custom", from: "2026-09-01", to: "2026-09-09", by: "vendor",
    });
  });
});

describe("the Money page keeps its rules", () => {
  const page = code(join(SRC, "app/money/page.tsx"));
  it("🔴 the totals come from the customers that are not deleted", () => {
    expect(page).toContain("partitionRoster(orgs)");
    expect(page).toContain("fleetMoney(roster, usage, now)");
    expect(page).toContain("deleted={fleetMoney(purged, usage, now).rows}");
  });
  it("🔴 a Console that ignored the period is said", () => {
    expect(page).toContain('range.from !== null && usage !== null && !("rangeFrom" in usage)');
    expect(page).toMatch(/\{rangeIgnored && <Notice>/);
  });
});
