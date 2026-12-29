// Money across every customer — WS-50 slice 4, decision D94.
//
// Spec: `project-docs/specs/operator_console_money.md` §4, slice 4.
//
// 🔴 **One join, two pages.** The customer list and the Money page both show
// what each customer paid us and cost us. They read the same two Console
// responses (`/orgs` for seats and status, `/admin/usage/orgs` for credits,
// cost and draws), and they join them HERE, through `customerMoney`. So the
// list, the Money page and the customer page can never quote two profits for
// one customer.
//
// ⚠️ **A customer missing from the usage read is UNKNOWN, not zero.** The
// usage read lists every organization with zeros for a quiet one, but it is a
// capped page. A customer below the cap has no row, and this file says so
// rather than printing ₹0 of AI cost for a customer who may be the biggest
// spender we have not loaded.

import { seatsOnOnePlan, type OrgRow } from "./format";
import {
  aiMarginOf,
  BURN_WINDOW_DAYS,
  customerMoney,
  formatCr,
  formatInr,
  formatPct,
  formatUsdPlain,
  priceFrom,
  seatMoneyInr,
  type CustomerMoney,
  type Price,
} from "./money";
import { presetHref, rangeKeep, type UsageRange } from "./range";
import { hasUnbilled, isWalled, runwayTone, type OrgUsageRow, type OrgUsageView, type UsageDay } from "./usage";

export type FleetRow = {
  org: OrgRow;
  /** `null` when the usage read did not include this customer. */
  money: CustomerMoney | null;
};

export type FleetTotals = {
  charged: number | null;
  aiCost: number | null;
  givenAway: number | null;
  profit: number | null;
  /** A FRACTION. */
  margin: number | null;
  /** Bought credits used, in rupees: what AI alone earned. */
  aiRevenue: number | null;
  /** A FRACTION: AI alone, seats left out. */
  aiMargin: number | null;
  owed: number;
  /** Customers whose profit for the window is below zero. */
  losing: number;
  /** True when a total includes an estimate or leaves a customer out. */
  estimated: boolean;
  /** Customers with no usage row, so their money is not in the totals. */
  missing: number;
};

export type Fleet = {
  rows: FleetRow[];
  totals: FleetTotals;
  price: Price | null;
  /** False when the Console sent no credit-price field (a build before it). */
  priceReported: boolean;
  windowDays: number;
};

/** Join the roster to the usage read, one money model per customer. */
export function fleetMoney(
  orgs: OrgRow[],
  view: Partial<OrgUsageView> | null,
  now: Date,
): Fleet {
  const windowDays = view?.windowDays ?? 30;
  const price = view ? priceFrom(view.inrPerCredit, view.usdToInr) : null;
  const priceReported = !!view && "inrPerCredit" in view;
  const bySlug = new Map((view?.rows ?? []).map((r) => [r.slug, r]));

  const rows: FleetRow[] = orgs.map((org) => {
    const row = bySlug.get(org.slug);
    if (!row) return { org, money: null };
    return {
      org,
      money: customerMoney({
        row,
        price,
        seatsMonthlyInr: seatMoneyInr(org),
        seatsBought: seatsOnOnePlan(org.seats),
        windowDays,
        drawsSince: view?.drawsSince ?? null,
        now,
      }),
    };
  });

  return { rows, totals: fleetTotals(rows), price, priceReported, windowDays };
}

/** Sum a figure across rows. `null` if any included row cannot answer it,
 *  and `null` when NO row has money: a failed usage read is unknown, never
 *  ₹0 (review, slice 4). */
function sum(
  rows: FleetRow[],
  pick: (m: CustomerMoney) => number | null,
): number | null {
  let total = 0;
  let counted = 0;
  for (const r of rows) {
    if (!r.money) continue;
    const v = pick(r.money);
    if (v === null) return null;
    total += v;
    counted += 1;
  }
  return counted === 0 ? null : total;
}

export function fleetTotals(rows: FleetRow[]): FleetTotals {
  const charged = sum(rows, (m) => m.charged.value);
  const aiCost = sum(rows, (m) => m.aiCost.value);
  const givenAway = sum(rows, (m) => m.givenAway.value);
  const profit = charged === null || aiCost === null ? null : charged - aiCost;
  const margin = profit === null || charged === null || charged <= 0 ? null : profit / charged;
  const aiRevenue = sum(rows, (m) => m.paidCredits.value);
  // The margin on PAID traffic, as `aiMarginOf`: free calls stay in Given away.
  const aiMargin =
    aiRevenue === null || aiCost === null || aiRevenue <= 0
      ? null
      : (aiRevenue - (aiCost - (givenAway ?? 0))) / aiRevenue;
  const owed = rows.reduce((n, r) => n + (r.money?.owed.value ?? 0), 0);
  const losing = rows.filter((r) => (r.money?.profit.value ?? 0) < 0).length;
  const missing = rows.filter((r) => r.money === null).length;
  const estimated =
    missing > 0 ||
    rows.some((r) => r.money && (r.money.profit.estimated || r.money.charged.estimated));
  return { charged, aiCost, givenAway, profit, margin, aiRevenue, aiMargin, owed, losing, estimated, missing };
}

export type FleetKey = "name" | "charged" | "aiCost" | "profit" | "margin" | "credits" | "days";
export type FleetSort = { by: FleetKey; dir: "asc" | "desc" };

/** The first click on a heading leads with the row that needs a person: the
 *  biggest customer, the biggest cost, the least profit, the least credits. */
const FIRST: Record<FleetKey, FleetSort["dir"]> = {
  name: "asc",
  charged: "desc",
  aiCost: "desc",
  profit: "asc",
  margin: "asc",
  credits: "asc",
  days: "asc",
};

export function nextSort(now: FleetSort, by: FleetKey): FleetSort {
  if (now.by !== by) return { by, dir: FIRST[by] };
  return { by, dir: now.dir === "asc" ? "desc" : "asc" };
}

const FIGURE: Record<Exclude<FleetKey, "name">, (r: FleetRow) => number | null> = {
  charged: (r) => r.money?.charged.value ?? null,
  aiCost: (r) => r.money?.aiCost.value ?? null,
  profit: (r) => r.money?.profit.value ?? null,
  margin: (r) => r.money?.margin.value ?? null,
  credits: creditsOf,
  days: (r) => r.money?.daysLeft.days ?? null,
};

/** One order for the table. ⚠️ Unknown sorts last in BOTH directions: at the
 *  top of "least profit" it would read as the worst customer. */
export function sortFleet(rows: FleetRow[], { by, dir }: FleetSort): FleetRow[] {
  const turn = dir === "asc" ? 1 : -1;
  const byName = (a: FleetRow, b: FleetRow) => a.org.name.localeCompare(b.org.name);
  if (by === "name") return [...rows].sort((a, b) => turn * byName(a, b));
  return [...rows].sort((a, b) => {
    const ka = FIGURE[by](a);
    const kb = FIGURE[by](b);
    if (ka === null || kb === null) return ka === kb ? byName(a, b) : ka === null ? 1 : -1;
    return turn * (ka - kb) || byName(a, b);
  });
}

/** The credits left. The customer list holds them too, so a customer outside
 *  the usage read still has this one figure. */
export function creditsOf(r: Pick<FleetRow, "org" | "money">): number | null {
  if (r.money) return r.money.creditsLeft;
  const raw = r.org.credit_balance;
  return raw === null || raw === undefined || raw === "" || !Number.isFinite(Number(raw)) ? null : Number(raw);
}

// ── The honesty facts of the Money page ─────────────────────────────────────
// Each one was a paragraph. Now it is one to four words and a tip.

export type Fact = { key: string; text: string; tip: string; tone: "muted" | "warn" | "danger" };

const SILENT_TIP = "Holds credits. No AI call in two weeks";

const many = (n: number, one: string, more = `${one}s`): string => `${n.toLocaleString("en-IN")} ${n === 1 ? one : more}`;

/** Is a figure of this row an estimate, and why? `null` when it is exact. */
export function estimateWhy(m: CustomerMoney | null): string | null {
  if (!m || m.profit.value === null || !m.profit.estimated) return null;
  const why = [
    // The credits side: no lot was recorded, or the lot has no rupee price.
    m.charged.estimated && "some credits have no recorded price",
    // 🔴 The cost side. The AI cost is then too LOW and the profit too high.
    m.aiCost.estimated && "some calls have no recorded cost",
  ].filter(Boolean);
  return `Estimate: ${why.join(", and ")}`;
}

/** The mark of an estimated profit, beside the name: a phone has no hover. */
export function estimateMark(m: CustomerMoney | null): Fact[] {
  const why = estimateWhy(m);
  return why ? [{ key: "estimate", text: "Estimate", tip: why.replace("Estimate: s", "S"), tone: "muted" }] : [];
}

/** The line under the four figures. `silent` is how many rows say Silent. */
export function fleetFacts(
  fleet: Fleet,
  unbilled: { orgs: number; calls: number; tokens: number },
  silent: number,
): Fact[] {
  const { totals, rows } = fleet;
  const out: Fact[] = [];
  // 🔴 First: the customer holds the answer, we paid the vendor, and we
  // charged nothing. It is money already lost.
  if (unbilled.calls > 0) {
    out.push({
      key: "unbilled",
      text: `${many(unbilled.calls, "call")} not billed`,
      tip:
        `Served, and we paid the vendor. ${many(unbilled.orgs, "customer")}` +
        (unbilled.tokens > 0 ? `, ${many(unbilled.tokens, "token")}` : ""),
      tone: "danger",
    });
  }
  if (totals.owed > 0) {
    out.push({
      key: "owed",
      text: `${formatInr(totals.owed)} owed`,
      tip: "Credits spent below zero. Not in We charged",
      tone: "danger",
    });
  }
  if (totals.losing > 0) {
    out.push({
      key: "losing",
      text: `${totals.losing} losing money`,
      tip: "Profit below zero. Sort by Profit",
      tone: "danger",
    });
  }
  if (silent > 0) {
    out.push({ key: "silent", text: `${silent} silent`, tip: SILENT_TIP, tone: "warn" });
  }
  // The usage read stops at a page limit. These customers have money that
  // nobody added, so the totals are not complete.
  if (totals.missing > 0) {
    out.push({
      key: "missing",
      text: `${many(totals.missing, "customer")} left out`,
      tip: "Outside the usage read, so not in the totals",
      tone: "warn",
    });
  }
  if (rows.some((r) => estimateWhy(r.money))) {
    out.push({
      key: "estimate",
      text: "Profit is an estimate",
      tip: "Some credits or calls have no recorded price",
      tone: "muted",
    });
  }
  if (totals.givenAway !== null && totals.givenAway > 0) {
    out.push({
      key: "given",
      text: `${formatInr(totals.givenAway)} given away`,
      tip: "The AI cost of free credits. Part of AI cost",
      tone: "muted",
    });
  }
  return out;
}

/** What a person must know about a customer, beside its name. */
export function rowMarks(row: OrgUsageRow | undefined, silent: boolean): Fact[] {
  const out: Fact[] = [];
  // A refused call moves "last seen", so a blocked customer is never silent.
  // It gets nothing from the product, and that is a call to make.
  if (row && isWalled(row)) {
    out.push({ key: "blocked", text: "Blocked", tip: `${many(row.refusals, "call")} refused, none answered`, tone: "danger" });
  }
  if (row && hasUnbilled(row)) {
    out.push({
      key: "unbilled",
      text: `${row.unbilledCalls.toLocaleString("en-IN")} not billed`,
      tip: "Served, and we paid the vendor",
      tone: "danger",
    });
  }
  if (silent || row?.silent) {
    out.push({ key: "silent", text: "Silent", tip: SILENT_TIP, tone: "warn" });
  }
  return out;
}

/** How each figure of a row was reached, in a few words with its own numbers. */
export function rowTips(m: CustomerMoney, price: Price | null): Record<"charged" | "aiCost" | "profit" | "margin" | "credits", string> {
  const ai = aiMarginOf(m);
  const given = m.givenAway.value ?? 0;
  return {
    charged: m.charged.value === null ? "" : `Seats ${formatInr(m.seats.value)}, credits ${formatInr(m.paidCredits.value)}`,
    aiCost:
      m.aiCost.value === null || !price
        ? ""
        : `Vendor bill ${formatUsdPlain(m.aiCost.value / price.inrPerUsd)} at ₹${price.inrPerUsd} per $` +
          (given > 0 ? `. ${formatInr(given)} given away` : ""),
    profit: estimateWhy(m) ?? "",
    margin: ai === null ? "" : `AI alone: ${formatPct(ai)}`,
    credits: (m.owed.value ?? 0) > 0 ? `Owes ${formatInr(m.owed.value)}. ${m.daysLeft.stopped ? "AI stopped" : "AI still runs"}` : "",
  };
}

/** The day in India, `days` from now, with the year when it is another one. */
function runOutDay(now: Date, days: number): string {
  const india = (ms: number) => new Date(ms + 330 * 60_000).toISOString();
  const end = india(now.getTime() + days * 86_400_000);
  const year = end.slice(0, 4);
  return `${dayWord(end)}${year === india(now.getTime()).slice(0, 4) ? "" : ` ${year}`}`;
}

/** The days-left cell. Below zero is not "no days": with no limit, we still serve them. */
export function daysCell(m: CustomerMoney, now: Date): { text: string; tip: string; tone: "warn" | "danger" | null; muted: boolean } {
  const { state, days, perDay } = m.daysLeft;
  if (state === "owing") return { text: "0", tip: m.daysLeft.stopped ? "Below zero, AI stopped" : "Below zero, and still served", tone: "danger", muted: false };
  if (state === "idle") return { text: "No use", tip: `No AI call in ${BURN_WINDOW_DAYS} days`, tone: null, muted: true };
  const tone = runwayTone(days);
  return {
    text: String(days),
    tip:
      (days === null ? "" : `Runs out about ${runOutDay(now, days)}`) +
      (perDay === null ? "" : `. ${formatCr(perDay)} credits a day`),
    tone: tone === "danger" || tone === "warn" ? tone : null,
    muted: false,
  };
}

/** The margin cell. A trial pays nothing, so it has no margin to measure. */
export function marginCell(r: FleetRow): string {
  if (r.money && r.money.margin.value !== null) return formatPct(r.money.margin.value);
  return r.money?.charged.value === 0 && r.org.status === "trial" ? "Trial" : "—";
}

// ── The daily chart ─────────────────────────────────────────────────────────

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12-07" as "7 Dec". The day is an India day already, so no zone. */
export function dayWord(iso: string): string {
  const m = /^\d{4}-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${Number(m[2])} ${MONTHS[Number(m[1]) - 1] ?? m[1]}` : iso;
}

/** One bar for each day. A spike is a day that cost over 5 times the mean of
 *  the days before it. The Console finds them. */
export function dayBars(days: UsageDay[], spikes: string[]) {
  const odd = new Set(spikes);
  return days.map((d) => {
    const value = Number(d.credits);
    const label = dayWord(d.day);
    const spike = odd.has(d.day);
    return {
      key: d.day,
      label,
      value: Number.isFinite(value) ? value : 0,
      tip: `${label}: ${formatCr(Number.isFinite(value) ? value : 0)} credits${spike ? ". Over 5 times normal" : ""}`,
      odd: spike,
    };
  });
}

/** The spike days in words, because a phone has no hover. */
export function spikeWords(spikes: string[], show = 3): string | null {
  if (spikes.length === 0) return null;
  const rest = spikes.length - show;
  return `Unusual: ${spikes.slice(0, show).map(dayWord).join(", ")}${rest > 0 ? `, and ${rest} more` : ""}`;
}

/** The address of one tab. It keeps the period, a custom one too. */
export function moneyHref(range: UsageRange, by: "customer" | "vendor"): string {
  return presetHref("/money", range.key, {
    ...rangeKeep(range),
    ...(by === "vendor" ? { by } : {}),
  });
}
