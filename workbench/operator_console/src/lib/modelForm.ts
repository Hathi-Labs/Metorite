// The writes of the Models tab: the facts of a model, and a new model.
//
// 🔴 Three rules hold here, and `modelForm.test.ts` is the fence:
//   · Blank means not known. It goes up as null, never as 0.
//   · A typed price goes up as its own string. A float rewrites money.
//   · The vendor's list fills the boxes. A person saves. Nothing saves itself.

import type { CatalogModel, FeedModel } from "./contract";
import { declareBodies, prefillFrom, shouldWriteProfile } from "./feed";
import type { Sent } from "./send";
import { windowProblem } from "./window";

/** Each box of the form, and the name that the Console reads. The Console
 *  refuses a name that it does not know. */
export const BOXES = {
  context: "context_window",
  maxOut: "max_output",
  in: "vendor_input_per_1m_usd",
  out: "vendor_output_per_1m_usd",
  // Without this one, a call with cached input has no cost at all.
  cached: "vendor_cached_input_per_1m_usd",
  minute: "vendor_per_minute_usd",
  character: "vendor_per_character_usd",
  image: "vendor_per_image_usd",
  inOff: "vendor_input_offpeak_per_1m_usd",
  outOff: "vendor_output_offpeak_per_1m_usd",
  cachedOff: "vendor_cached_input_offpeak_per_1m_usd",
  longFrom: "context_tier_threshold",
  inLong: "vendor_input_long_per_1m_usd",
  outLong: "vendor_output_long_per_1m_usd",
  cachedLong: "vendor_cached_input_long_per_1m_usd",
} as const;

export type Box = keyof typeof BOXES;
export type ModelDraft = Record<Box, string> & {
  label: string;
  description: string;
  offStart: string;
  offEnd: string;
  images: boolean;
  thinks: boolean;
};

const s = (n: number | null) => (n === null ? "" : n.toLocaleString("en-US", { useGrouping: false, maximumFractionDigits: 12 }));

export function modelDraft(m: CatalogModel): ModelDraft {
  return {
    label: m.label === m.id ? "" : m.label,
    description: m.description,
    context: s(m.contextWindow),
    maxOut: s(m.maxOutput),
    in: s(m.inputPer1M),
    out: s(m.outputPer1M),
    cached: s(m.cachedInputPer1M),
    minute: s(m.perMinuteUsd),
    character: s(m.perCharacterUsd),
    image: s(m.perImageUsd),
    offStart: m.offpeakStartUtc ?? "",
    offEnd: m.offpeakEndUtc ?? "",
    inOff: s(m.inputOffpeakPer1M),
    outOff: s(m.outputOffpeakPer1M),
    cachedOff: s(m.cachedInputOffpeakPer1M),
    longFrom: s(m.contextTierThreshold),
    inLong: s(m.inputLongPer1M),
    outLong: s(m.outputLongPer1M),
    cachedLong: s(m.cachedInputLongPer1M),
    images: m.kinds.includes("vision"),
    thinks: m.kinds.includes("reasoning"),
  };
}

/** The vendor's list into the boxes. The off-peak and the long boxes stay as
 *  they are: the list has one rate for a model, and a copy of it there is a
 *  fact that nobody measured. */
export function withFeed(d: ModelDraft, f: FeedModel): ModelDraft {
  const v = prefillFrom(f);
  return {
    ...d,
    context: v.ctx,
    maxOut: v.out,
    in: v.vin,
    out: v.vout,
    cached: v.vcached,
    minute: v.vmin,
    character: v.vchar,
    image: v.vimg,
    images: v.readsImages,
    thinks: v.thinksFirst,
  };
}

export type ModelErrors = Partial<Record<keyof ModelDraft, string>>;

/** Typed, and not a number. "3,50" once became null with no word, and the
 *  save then took the price off the model. */
export function modelErrors(d: ModelDraft): ModelErrors {
  const out: ModelErrors = {};
  for (const k of Object.keys(BOXES) as Box[]) {
    const v = d[k].trim();
    if (v && !(Number(v) >= 0 && Number.isFinite(Number(v)))) out[k] = "Not a number";
  }
  const w = windowProblem(d.offStart, d.offEnd);
  if (w?.kind === "half") out[d.offStart.trim() ? "offEnd" : "offStart"] = "Both times, or none";
  if (w?.kind === "badTime") out[w.field.endsWith("start") ? "offStart" : "offEnd"] = "HH:MM, in UTC";
  return out;
}

const orNull = (v: string): string | null => v.trim() || null;

export function modelBody(id: string, d: ModelDraft): Record<string, unknown> {
  const boxes = Object.fromEntries((Object.keys(BOXES) as Box[]).map((k) => [BOXES[k], orNull(d[k])]));
  return {
    model: id,
    label: orNull(d.label),
    ...boxes,
    offpeak_start_utc: orNull(d.offStart),
    offpeak_end_utc: orNull(d.offEnd),
    description: d.description.trim(),
    reads_images: d.images,
    thinks_first: d.thinks,
  };
}

type Send = (path: string, method: "POST", body?: unknown) => Promise<Sent<unknown>>;

/** Add one model from the vendor's list: first the job, then the facts.
 *  Returns the words of a problem, or null. `added`: the model itself landed.
 *
 * 🔴 A half save says so. And a model that we priced before keeps our facts:
 *  the list knows less, so a second write would erase the off-peak rates. */
export async function addFromFeed(f: FeedModel, send: Send): Promise<{ added: boolean; problem: string | null }> {
  const bodies = declareBodies(f);
  if (!bodies.capability) return { added: false, problem: `${f.id}: no job for it.` };
  const cap = await send("/api/operator/catalog/capabilities", "POST", bodies.capability);
  if (!cap.ok) return { added: false, problem: `${f.id} ${cap.status === 0 ? "not known" : "not added"}. ${cap.error}` };
  if (!shouldWriteProfile(f)) return { added: true, problem: null };
  const facts = await send("/api/operator/catalog/profiles", "POST", bodies.profile);
  return { added: true, problem: facts.ok ? null : facts.status === 0 ? `The price of ${f.id} is not known. ${facts.error}` : `${f.id} has no price yet. Set it on the model. ${facts.error}` };
}

/** Give each model with no price the price of the vendor's list. One at a
 *  time, so the words can say what landed. */
export async function fillPrices(rows: FeedModel[], send: Send): Promise<{ done: number; failed: string[] }> {
  let done = 0;
  const failed: string[] = [];
  for (const f of rows) {
    const r = await send("/api/operator/catalog/profiles", "POST", declareBodies(f).profile);
    if (r.ok) done += 1;
    else failed.push(`${f.id}: ${r.error}`);
  }
  return { done, failed };
}
