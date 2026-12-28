// One row per tier — what it costs us, what we charge, what that leaves.
//
// Each judgement is here and none is in the component: this app has no React
// renderer in its suite, and `priceRows.test.ts` is the fence.
//
// ⚠️ **PER MILLION is the scale of record** (owner directive 2026-09-04). The
// card reads per million, the vendor quotes per million, and this file speaks
// per million everywhere. `vendorCostCreditsPer1k` returns per THOUSAND, so
// every call to it is multiplied here, once, by `PER_1M`. A factor of 1000
// loose in a pricing surface is how a price ships 100x wrong, and this repo
// has shipped that once already.

import type {
  AiCatalog,
  CatalogModel,
  Tier,
  TierMargin,
  TierRate,
} from "./contract";
import {
  type Assumptions,
  chargeForMargin,
  creditsPerUnitFromUsd,
  roundCredits,
  vendorCostCreditsPer1k,
} from "./pricing";

/** Tokens per million. Named once, for the reason in the header. */
export const PER_1M = 1000;

/** One priceable tier, with everything a decision about its price needs. */
export type TierPriceRow = {
  tier: Tier;
  /** The ONE job this tier serves (D68). */
  task: string;
  /** The task's natural unit — "tokens", "minutes", "images"… */
  unit: string;
  tokenPriced: boolean;
  /** The model that answers FIRST — the cost yardstick (D67). Null when the
   *  tier is bound to nothing, which is a different problem from an unpriced
   *  tier and the board says so in different words. */
  primary: CatalogModel | null;
  primaryId: string | null;
  /** What a customer pays today. Null when nobody has priced it. */
  rate: TierRate | null;
  /** What it actually earned. Null when the tier has no margin row. */
  margin: TierMargin | null;
};

/** What one tier costs US, in credits, at the scale its card is written in.
 *
 * ⚠️ Null means UNKNOWN, never free. A model with no recorded vendor price,
 * an unbound tier, and an unsaved credit price all land here, and each of
 * them must stop a suggestion rather than produce a zero. */
export function rowCost(
  row: TierPriceRow,
  a: Assumptions | null,
): { input: number | null; output: number | null; cached: number | null } {
  if (a === null || row.primary === null) return { input: null, output: null, cached: null };
  if (!row.tokenPriced) {
    // A per-unit task prices from the profile column its task uses. The
    // conversion already happened in the feed read, so nothing scales here.
    const usd = perUnitVendorUsd(row.task, row.primary);
    const c = creditsPerUnitFromUsd(usd, a);
    return { input: c, output: null, cached: null };
  }
  const inC = vendorCostCreditsPer1k(row.primary.inputPer1M, a);
  const outC = vendorCostCreditsPer1k(row.primary.outputPer1M, a);
  const cachedC = vendorCostCreditsPer1k(row.primary.cachedInputPer1M, a);
  return {
    input: inC === null ? null : inC * PER_1M,
    output: outC === null ? null : outC * PER_1M,
    cached: cachedC === null ? null : cachedC * PER_1M,
  };
}

/** The margin on EACH price of a token tier: input, output and cached input.
 *
 * 🔴 **Why three.** `plannedMargin` judges the input price alone. On
 * 2026-10-09 the board read about 57 percent while the cached-input price was
 * 500 credits per 1M against a vendor price near 4 credits: a 99 percent
 * margin on the price that carried 77 percent of all AI revenue, because an
 * agent re-sends its context and most input tokens are cache hits. One
 * number hid it. Each leg is null when either side is unknown.
 */
export function legMargins(
  row: TierPriceRow,
  a: Assumptions | null,
): { input: number | null; output: number | null; cached: number | null } | null {
  if (row.rate === null || row.rate.mode !== "priced" || !row.tokenPriced) return null;
  const cost = rowCost(row, a);
  const one = (charge: string, c: number | null): number | null => {
    const n = Number(charge);
    if (c === null || !Number.isFinite(n) || n <= 0) return null;
    return (n - c) / n;
  };
  return {
    input: one(row.rate.inputPer1m, cost.input),
    output: one(row.rate.outputPer1m, cost.output),
    cached: one(row.rate.cachedInputPer1m, cost.cached),
  };
}

/** The vendor's cached price, in credits per 1M, when this tier charges
 *  NOTHING for a cached token and the vendor charges something. Null
 *  otherwise. A zero cached price gives most input away, because most input
 *  tokens are cache hits (review, S5b). */
export function cachedGivenAway(row: TierPriceRow, a: Assumptions | null): number | null {
  if (row.rate === null || row.rate.mode !== "priced" || !row.tokenPriced) return null;
  const charge = Number(row.rate.cachedInputPer1m);
  const cost = rowCost(row, a).cached;
  if (!Number.isFinite(charge) || charge !== 0 || cost === null || cost <= 0) return null;
  return cost;
}

/** True when a tier charges MORE for a cached input token than a fresh one.
 *  The vendor charges a small fraction for a cache hit, so this is almost
 *  always a typing mistake, and an expensive one. */
export function cachedAboveInput(row: TierPriceRow): boolean {
  if (row.rate === null || row.rate.mode !== "priced" || !row.tokenPriced) return false;
  const i = Number(row.rate.inputPer1m);
  const c = Number(row.rate.cachedInputPer1m);
  return Number.isFinite(i) && Number.isFinite(c) && c > i;
}

/** Which profile column a non-token task takes its vendor cost from (H-78).
 *  Null for a task we hold no cost source for at all — `video` and `music`
 *  have none, and inventing one would put a made-up price on the board. */
export function perUnitVendorUsd(
  task: string,
  m: CatalogModel | null,
): number | null {
  if (m === null) return null;
  if (task === "transcribe") return m.perMinuteUsd;
  if (task === "speak") return m.perCharacterUsd;
  if (task === "image") return m.perImageUsd;
  return null;
}

/** The margin the CURRENT price leaves, as a fraction. Null when either side
 *  is unknown, or the tier is not priced — a margin on a free or unset price
 *  is not a small number, it is no number. */
export function plannedMargin(
  row: TierPriceRow,
  a: Assumptions | null,
): number | null {
  if (row.rate === null || row.rate.mode !== "priced") return null;
  const cost = rowCost(row, a);
  const charge = row.tokenPriced
    ? Number(row.rate.inputPer1m)
    : Number(row.rate.creditsPerUnit);
  const c = cost.input;
  if (c === null || !Number.isFinite(charge) || charge <= 0) return null;
  return (charge - c) / charge;
}

/** What to charge for a target margin, at the card's own scale.
 *
 * ⚠️ All-or-nothing on the in/out pair for a token job. A card with an input
 * price and no output price bills lopsided and reads as an accident. */
export function suggestFor(
  row: TierPriceRow,
  a: Assumptions | null,
  marginFraction: number | null,
): { input: string; output: string; cached: string } | null {
  if (a === null || marginFraction === null) return null;
  const cost = rowCost(row, a);
  if (!row.tokenPriced) {
    const ch = chargeForMargin(cost.input, marginFraction);
    if (ch === null || ch <= 0) return null;
    return { input: roundCredits(ch), output: "0", cached: "0" };
  }
  const inC = chargeForMargin(cost.input, marginFraction);
  const outC = chargeForMargin(cost.output, marginFraction);
  if (inC === null || outC === null || inC <= 0 || outC <= 0) return null;
  // No cached price recorded → charge the full input rate rather than 0.
  // Unknown must never bill as free. A vendor that LISTS cached at $0 is a
  // different thing: that is a fact, and it bills as the zero it states.
  const cachedRaw = vendorCostCreditsPer1k(row.primary?.cachedInputPer1M ?? null, a);
  const cachedC =
    cachedRaw === null
      ? null
      : chargeForMargin(cachedRaw * PER_1M, marginFraction);
  return {
    input: roundCredits(inC),
    output: roundCredits(outC),
    cached: cachedC === null ? roundCredits(inC) : cachedC <= 0 ? "0" : roundCredits(cachedC),
  };
}

/** The price row of any tier and job of one catalog. The maps are built once. */
export function pricer(cat: AiCatalog): (tier: Tier, task: string) => TierPriceRow {
  const unitOf = new Map(cat.tasks.map((t) => [t.slug, t.natural_unit]));
  const modelById = new Map(cat.models.map((m) => [m.id, m]));
  const rateOf = new Map(cat.tierRates.map((r) => [`${r.tier}::${r.task}`, r]));
  const marginOf = new Map(cat.tierMargins.map((m) => [m.tier, m]));
  return (tier, task) => {
    const unit = unitOf.get(task) ?? "tokens";
    const job = tier.jobs.find((j) => j.task === task);
    const first =
      job && job.chain.length > 0
        ? [...job.chain].sort((x, y) => x.rank - y.rank)[0].model
        : null;
    return {
      tier,
      task,
      unit,
      tokenPriced: unit.includes("token"),
      primaryId: first,
      primary: first === null ? null : (modelById.get(first) ?? null),
      rate: rateOf.get(`${tier.slug}::${task}`) ?? null,
      margin: marginOf.get(tier.slug) ?? null,
    };
  };
}

/** How a tier's price reads at a glance. The chip, and the sort order of
 *  attention: an unbound tier cannot be priced, so it is named first. */
export type PriceState = "unbound" | "unpriced" | "absorbed" | "priced";

export function priceState(row: TierPriceRow): PriceState {
  if (row.primaryId === null) return "unbound";
  if (row.rate === null || row.rate.mode === "unpriced") return "unpriced";
  if (row.rate.mode === "absorbed") return "absorbed";
  return "priced";
}

// ── The margin, in the two units it lives in ───────────────────────────────
//
// 🔴 **Stored as a MULTIPLIER, thought about as a PERCENT.** `tier_margin`
// holds M, where a price is cost × M. An operator thinks "I keep 60% of what
// they pay". The two are related by margin = 1 − 1/M, and that conversion is
// exactly the kind of arithmetic this repo has shipped wrong before — so it
// lives here, with a test, and not inside a component this app cannot render.

/** A stored multiplier as the percent an operator types. "" when unset or
 *  unusable — a multiplier below 1 sells below cost and the column refuses it,
 *  so it can only arrive from a hand-written row. */
export function marginPctOf(multiplier: string | null): string {
  if (multiplier === null) return "";
  const m = Number(multiplier);
  if (!Number.isFinite(m) || m < 1) return "";
  return String(Math.round((1 - 1 / m) * 100));
}

/** The percent an operator typed, as the multiplier the column stores. Null
 *  for an empty box, which means "offer no suggestion" and must not become a
 *  zero. Null also for 100 or more, which asks for an infinite price. */
export function multiplierOfPct(pct: string): string | null {
  const t = pct.trim();
  if (!t) return null;
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0 || n >= 100) return null;
  return String(1 / (1 - n / 100));
}

/** A stored floor fraction as the percent an operator types. */
export function floorPctOf(floor: string | null): string {
  if (floor === null) return "";
  const f = Number(floor);
  if (!Number.isFinite(f)) return "";
  return String(Math.round(f * 100));
}

/** The percent an operator typed, as the fraction the column stores. Null for
 *  an empty box, which means "never alarm". */
export function floorOfPct(pct: string): string | null {
  const t = pct.trim();
  if (!t) return null;
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0 || n >= 100) return null;
  return String(n / 100);
}
