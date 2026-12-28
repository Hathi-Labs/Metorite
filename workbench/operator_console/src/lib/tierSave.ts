// What Save does in the tier drawer.
//
// One Save can need three writes: the models, the price and the goal. This
// file says which ones, in which order, and what a person reads when one
// fails. `tierSave.test.ts` is the fence.
//
// 🔴 The money rules (H-42, D67):
//   · A blank price is not zero. It is refused, before any write.
//   · Free is a choice of its own. Nothing here turns a blank into free.
//   · A price is in credits. The rupees come from the saved credit price.
//   · The cached price is its own field, because most input is cached.

import type { TierPriceRow } from "./priceRows";
import { floorOfPct, floorPctOf, marginPctOf, multiplierOfPct } from "./priceRows";
import type { Sent } from "./send";

export type Mode = "priced" | "absorbed" | "unpriced";

export type TierDraft = {
  /** The models in order, the first choice first. */
  chain: string[];
  mode: Mode;
  input: string;
  output: string;
  cached: string;
  perUnit: string;
  /** What we aim to keep, in percent. Blank: no goal. */
  keep: string;
  /** Warn when we earn less than this, in percent. Blank: never. */
  floor: string;
};

/** The saved state, in the shape of the form. No price yet is "unpriced", so
 *  a tier that nobody priced never opens as if it had one. */
export function draftOf(chain: string[], row: TierPriceRow | null): TierDraft {
  const r = row?.rate ?? null;
  // 🔴 The Console keeps 0 in each box of a tier that is free or has no price.
  // Nobody typed that 0. Back at "Paid" it would pass as a price, so the boxes
  // open empty and the blank rule holds.
  const paid = r?.mode === "priced" ? r : null;
  return {
    chain,
    mode: r?.mode === "priced" || r?.mode === "absorbed" ? r.mode : "unpriced",
    input: paid?.inputPer1m ?? "",
    output: paid?.outputPer1m ?? "",
    cached: paid?.cachedInputPer1m ?? "",
    perUnit: paid?.creditsPerUnit ?? "",
    keep: marginPctOf(row?.margin?.marginMultiplier ?? null),
    floor: floorPctOf(row?.margin?.marginFloor ?? null),
  };
}

/** The price boxes that this tier uses. */
export function priceFields(tokenPriced: boolean): ("input" | "output" | "cached" | "perUnit")[] {
  return tokenPriced ? ["input", "output", "cached"] : ["perUnit"];
}

/** Compared one by one. A joined string needs a mark that no model id can
 *  hold, and there is no such mark. */
export const sameChain = (a: string[], b: string[]): boolean => a.length === b.length && a.every((m, i) => m === b[i]);

const priceMoved = (d: TierDraft, was: TierDraft, tokenPriced: boolean): boolean =>
  d.mode !== was.mode || (d.mode === "priced" && priceFields(tokenPriced).some((k) => d[k].trim() !== was[k].trim()));
const goalMoved = (d: TierDraft, was: TierDraft): boolean =>
  d.keep.trim() !== was.keep.trim() || d.floor.trim() !== was.floor.trim();

export type FieldErrors = Partial<Record<keyof TierDraft, string>>;

/** Why Save cannot run, beside each box. Only a part that changed counts, so
 *  an old price never blocks a new model. */
export function draftErrors(d: TierDraft, was: TierDraft, row: TierPriceRow | null): FieldErrors {
  const out: FieldErrors = {};
  if (row && d.chain.length > 0 && d.mode === "priced" && priceMoved(d, was, row.tokenPriced)) {
    for (const k of priceFields(row.tokenPriced)) {
      const v = d[k].trim();
      if (!v) out[k] = "Blank is not zero";
      else if (!(Number(v) >= 0) || !Number.isFinite(Number(v))) out[k] = "Not a number";
    }
  }
  if (goalMoved(d, was)) {
    for (const k of ["keep", "floor"] as const) {
      const v = d[k].trim();
      // 100 asks for an infinite price, and a limit of 100 can never be met.
      if (v && !(Number(v) >= 0 && Number(v) < 100)) out[k] = "0 to 99";
    }
  }
  return out;
}

/** A tier that earns stops earning with this Save. It needs a second yes. */
export const stopsEarning = (steps: Step[], was: TierDraft): boolean =>
  was.mode === "priced" && steps.some((s) => s.part === "Price" && (s.body.pricing_mode !== "priced" || PRICES.every((k) => Number(s.body[k]) === 0)));
const PRICES = ["input_per_1m", "output_per_1m", "cached_input_per_1m", "credits_per_unit"];

/** A tier with no model takes no price. So a price typed before the last model
 *  left is not sent, and the drawer says so. */
export const dropsPrice = (d: TierDraft, was: TierDraft, row: TierPriceRow | null): boolean =>
  Boolean(row && d.chain.length === 0 && priceMoved(d, was, row.tokenPriced));

export type Step = { part: "Models" | "Price" | "Goal"; path: string; method: "POST" | "DELETE"; body: Record<string, unknown> };

/** The writes, in order. The models go first: a price needs a cost to stand
 *  on. Empty when nothing changed. */
export function savePlan(tier: string, task: string, d: TierDraft, was: TierDraft, row: TierPriceRow | null): Step[] {
  const out: Step[] = [];
  if (!sameChain(d.chain, was.chain)) {
    const path = "/api/operator/catalog/bindings";
    out.push(
      d.chain.length > 0
        ? // 🔴 The WHOLE chain. The Console writes each step at one date, so a
          // request with the first model alone deletes the backups.
          { part: "Models", path, method: "POST", body: { tier, task, models: d.chain } }
        : // An empty list is never a save. Taking a tier off the air has its
          // own verb, so nobody does it by accident (H-178). It writes a
          // tombstone, and the old binding stays on record.
          { part: "Models", path, method: "DELETE", body: { tier, task } },
    );
  }
  if (row && d.chain.length > 0 && priceMoved(d, was, row.tokenPriced)) {
    // Only the boxes on screen carry a number. The Console refuses a number
    // under Free or No price, so those two always send zero.
    const on = d.mode === "priced" ? priceFields(row.tokenPriced) : [];
    const box = (k: "input" | "output" | "cached" | "perUnit") => (on.includes(k) ? d[k].trim() : "0");
    out.push({
      part: "Price",
      path: "/api/operator/catalog/tier-rates",
      method: "POST",
      body: {
        tier,
        task,
        unit: row.unit,
        pricing_mode: d.mode,
        // Per million only. Two scales in one body would be two prices.
        input_per_1m: box("input"),
        output_per_1m: box("output"),
        cached_input_per_1m: box("cached"),
        credits_per_unit: box("perUnit"),
      },
    });
  }
  if (row && goalMoved(d, was)) {
    out.push({
      part: "Goal",
      path: "/api/operator/catalog/tier-margins",
      method: "POST",
      // Null and never 0. A blank box is "no goal" and "never warn".
      body: { tier, margin_multiplier: multiplierOfPct(d.keep), margin_floor: floorOfPct(d.floor) },
    });
  }
  return out;
}

export type Outcome = { saved: Step["part"][]; error: string | null };

/** Run the writes one at a time, and stop at the first refusal.
 *
 * 🔴 The words name the part that failed AND the part that landed. "Saved"
 * for a half save is how a tier runs on a new model at the old price. */
export async function runPlan(steps: Step[], send: (path: string, method: Step["method"], body: unknown) => Promise<Sent<unknown>>): Promise<Outcome> {
  const saved: Step["part"][] = [];
  for (const s of steps) {
    const r = await send(s.path, s.method, s.body);
    if (!r.ok) {
      const kept = saved.length > 0 ? ` ${saved.join(" and ")} saved.` : "";
      // No answer came, so the write can be there. "Not saved" would be a guess.
      return { saved, error: `${s.part} ${r.status === 0 ? "not known" : "not saved"}.${kept} ${r.error}` };
    }
    saved.push(s.part);
  }
  return { saved, error: null };
}

/** The saved state after a half save: the parts that landed are now saved, so
 *  the next Save sends only the rest. */
export function landed(was: TierDraft, d: TierDraft, saved: Step["part"][]): TierDraft {
  return {
    ...was,
    ...(saved.includes("Models") && { chain: d.chain }),
    ...(saved.includes("Price") && { mode: d.mode, input: d.input, output: d.output, cached: d.cached, perUnit: d.perUnit }),
    ...(saved.includes("Goal") && { keep: d.keep, floor: d.floor }),
  };
}
