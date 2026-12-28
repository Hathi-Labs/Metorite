// Finding a model in a catalog of hundreds — search, facets and sort.
//
// 🔴 **The old surface had a free-text box and nothing else.** With one
// provider that was survivable. OpenRouter alone exposes two hundred models,
// and an operator asked "which of these can read an image" had no way to ask
// it. Every judgement below is a pure function so `modelSearch.test.ts` can
// hold it — this app's suite carries no React renderer, so anything expressed
// in JSX is untested by construction.

import { KIND_LABEL, type CatalogModel, type ModelKind } from "./contract";
import type { Tone } from "./tone";

export type ModelStatus = "costed" | "undeclared" | "nokey" | "costblind";

/** A voice model charges by the minute, and an image model by the image. So a
 *  model with one of those prices has a cost, with no token price at all. */
export function hasVendorPrice(m: CatalogModel): boolean {
  return [m.inputPer1M, m.perMinuteUsd, m.perCharacterUsd, m.perImageUsd].some((v) => v !== null);
}

/** The SUPPLY-side state of a model — what we know about calling it.
 *
 * 🔴 **"Ready to sell" left this vocabulary with D67.** Selling is priced on
 * the TIER now, so a model cannot be un-sellable by itself — what it can be
 * is un-COSTABLE: declared but with no vendor price recorded, which makes
 * every margin that touches it read as unknown. The tier board owns the
 * selling states; this page owns the supply ones.
 *
 * 🔴 **`nokey` exists because the seed proved it must (owner report,
 * 2026-08-30).** The product ships tier-stt bound to a groq model, so
 * `groq/whisper-large-v3-turbo` is DECLARED on every fresh install — and
 * with no groq key it read as merely "costs blind", underselling "every
 * call to this fails". A declared model whose vendor holds no live
 * platform key now says so, in red.
 *
 * ⚠️ **Order matters.** Undeclared outranks nokey (nothing can be called
 * before it exists), nokey outranks costblind (a model we cannot call at
 * all has a worse problem than an unknown price). */
export function statusOf(m: CatalogModel, armed: string[]): ModelStatus {
  if (!m.declared) return "undeclared";
  if (!armed.includes(m.provider)) return "nokey";
  if (!hasVendorPrice(m)) return "costblind";
  return "costed";
}

/** Free-text match across everything a person might type.
 *
 * ⚠️ **The DESCRIPTION is searched too.** An operator looking for a cheap
 * transcription model types "cheap", not a model id. Restricting the match to
 * the id makes the box useless for the only query it is really used for.
 *
 * 🔴 **The KIND LABELS are in the haystack, added 2026-09-19.** Capability was
 * reachable only through a row of chips, so "which models read images" needed
 * a chip and could not be typed. Measured the same day: that row carried seven
 * chips and only two ever had models behind them — five read `0` on every
 * install. Putting the labels here is what let the row go.
 *
 * ⚠️ **The LABEL, not the slug.** An operator types "reads images", not
 * "vision". The slug is matched too, because it costs nothing and an engineer
 * reading `model_capability` types that instead. */
export function matchesQuery(m: CatalogModel, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  // Every whitespace-separated word must appear SOMEWHERE. "claude fast"
  // should find a fast Claude, and an OR would return every Claude.
  const kinds = m.kinds.map((k) => `${k} ${KIND_LABEL[k]}`).join(" ");
  const hay =
    `${m.id} ${m.label} ${m.provider} ${m.description} ${kinds}`.toLowerCase();
  return q.split(/\s+/).every((word) => hay.includes(word));
}

export type SortKey = "name" | "context" | "cheapest" | "provider";

/** ⚠️ **A NULL number sorts LAST in every direction.** "We do not know the
 * context window" is not "the context window is zero", and putting unknowns at
 * the top of a cheapest-first list would recommend them. */
function nullsLast(a: number | null, b: number | null, dir: 1 | -1): number {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return (a - b) * dir;
}

export function sortModels(models: CatalogModel[], by: SortKey): CatalogModel[] {
  const out = [...models];
  if (by === "name") out.sort((a, b) => a.label.localeCompare(b.label));
  else if (by === "provider")
    out.sort(
      (a, b) =>
        a.provider.localeCompare(b.provider) || a.label.localeCompare(b.label),
    );
  else if (by === "context")
    out.sort((a, b) => nullsLast(a.contextWindow, b.contextWindow, -1));
  else out.sort((a, b) => nullsLast(a.inputPer1M, b.inputPer1M, 1));
  return out;
}

/** How close a model is to the date its vendor switches it off.
 *
 * 🔴 **A declared model's card never said this, and the risk is large.**
 * Measured against the live feed on 2026-09-19: 798 models carry a retirement
 * date, 337 of them ALREADY PAST and 214 inside ninety days. Declare one of
 * those and the tier pointing at it fails the day the vendor pulls it, with
 * nothing on this page having said so. The "available" table showed the badge;
 * the card you look at afterwards did not.
 *
 * ⚠️ **Silent past ninety days, deliberately.** A 2027 date is a fact nobody
 * can act on today, and a card that warns about everything trains an operator
 * to read none of it. Past and imminent are what change a decision.
 *
 * ⚠️ **"retired" in the past tense, and DANGER.** A date that has gone by is
 * not a warning about the future — the model may already be refusing calls.
 */
export type Retirement = { label: string; tone: Tone; days: number };

export function retirementOf(
  deprecatedOn: string | null,
  today: Date,
): Retirement | null {
  if (!deprecatedOn) return null;
  const when = Date.parse(`${deprecatedOn}T00:00:00Z`);
  if (Number.isNaN(when)) return null;
  const midnight = Date.UTC(
    today.getUTCFullYear(),
    today.getUTCMonth(),
    today.getUTCDate(),
  );
  const days = Math.round((when - midnight) / 86_400_000);
  if (days < 0) {
    return { label: `retired ${deprecatedOn}`, tone: "danger", days };
  }
  if (days <= 90) {
    return {
      label: days === 0 ? "retires today" : `retires in ${days} days`,
      tone: "warn",
      days,
    };
  }
  return null;
}

// ── Display helpers ─────────────────────────────────────────────────────────

/** A token count a person can read at a glance: 200000 becomes "200K".
 *
 * ⚠️ **NULL is an em dash, never 0.** A context window we were never told is
 * not a context window of zero, and "0 tokens" reads as a broken model rather
 * than a missing column. */
export function formatTokens(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return "—";
  if (n >= 1_000_000) {
    const m = n / 1_000_000;
    return `${Number.isInteger(m) ? m : m.toFixed(1)}M`;
  }
  if (n >= 1000) {
    const k = n / 1000;
    return `${Number.isInteger(k) ? k : k.toFixed(1)}K`;
  }
  return String(n);
}

