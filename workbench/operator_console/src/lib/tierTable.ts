// The tier table: one row for each tier and job (operator_console_redesign.md
// §4.1). Its name, its group, its models, its money and its one state.
//
// This app has no React renderer in its suite. So each rule is here, and
// `tierTable.test.ts` is the fence. The screen draws what this file answers.

import type { ChainNode } from "@/app/ui/Chain";
import { singular } from "./catalog";
import type { AiCatalog, CatalogModel, CreditPrice, Tier, TierJob, VendorHealth } from "./contract";
import { type ChainContext, type Problem, chainProblems, orderedChain } from "./fallback";
import {
  type TierPriceRow,
  cachedAboveInput,
  cachedGivenAway,
  legMargins,
  plannedMargin,
  priceState,
  pricer,
  rowCost,
} from "./priceRows";
import { inrLabel, marginPct, savedAssumptions } from "./priceboard";
import { marginLabelPct } from "./pricing";
import { providerOf } from "./readiness";
import { healthLabel } from "./providerHealth";
import { reportsCost } from "./providers";
import type { StatusTone } from "./tone";

export const GROUPS = ["Chat", "Voice", "Images", "Behind the scenes", "Not registered"] as const;
export type Group = (typeof GROUPS)[number];

const GROUP_OF: Record<string, Group> = {
  chat: "Chat",
  transcribe: "Voice",
  speak: "Voice",
  music: "Voice",
  vision: "Images",
  image: "Images",
  video: "Images",
};

/** A tier with a job has the plain name of the job. The registry's own label
 *  ("Vision", "Image") does not say which way the image goes. */
const NAMES: Record<string, string> = {
  "tier-vision": "Read images",
  "tier-image": "Make images",
  "tier-stt": "Speech to text",
  "tier-tts": "Text to speech",
  "tier-embed": "Search index",
  "tier-decide": "Decisions",
};

const words = (slug: string): string => {
  const w = slug.replace(/^tier-/, "").replace(/[-_]+/g, " ").trim();
  return w ? w[0].toUpperCase() + w.slice(1) : slug;
};

/** The name of a tier. A tier id never reaches the screen as it is. */
export function tierName(t: Pick<Tier, "slug" | "label">): string {
  if (NAMES[t.slug]) return NAMES[t.slug];
  return t.label && t.label !== t.slug ? t.label : words(t.slug);
}

/** The id of a model with no vendor: "deepseek/deepseek-v4-pro" is
 *  "deepseek-v4-pro". Only the first part goes. In "sarvam/saaras:v3/translit"
 *  the last part is a mode, and it does not name the model. */
export function shortModel(id: string): string {
  return id.slice(id.indexOf("/") + 1) || id;
}

/** The jobs of a tier. A tier with no model still has its own job, so its row
 *  shows and its drawer opens (D68). An old binding of another job shows too:
 *  it still serves. */
export function jobsOf(t: Tier): TierJob[] {
  if (t.task && !t.jobs.some((j) => j.task === t.task)) {
    return [...t.jobs, { tier: t.slug, task: t.task, chain: [] }];
  }
  return t.jobs;
}

export type State = { word: string; tone: StatusTone; tip: string };

/** What `fallback.ts` says about a chain, in the words of the table. */
const CHAIN_WORDS: Record<string, [string, string]> = {
  "unknown model": ["Unknown model", "A model is not in the list."],
  "cannot do this job": ["Wrong model", "A model cannot do this job."],
  "no key installed": ["No key", "A model has no vendor key."],
  "no backup": ["No backup", "One model. If it stops, this stops."],
  "same provider throughout": ["One vendor", "Each backup is from the same vendor."],
  "the same model twice": ["Same model twice", "The second try adds nothing."],
};

export function chainStates(problems: Problem[]): State[] {
  return problems.map((p) => {
    const [word, tip] = CHAIN_WORDS[p.label] ?? [p.label, p.detail];
    return { word, tone: p.tone === "danger" ? "danger" : "warn", tip };
  });
}

/** Everything wrong with the price of a tier that serves. */
export function priceStates(row: TierPriceRow, price: CreditPrice | null): State[] {
  const out: State[] = [];
  const m = row.margin;
  // Real traffic, not a forecast. An unknown side is no alarm.
  if (m && m.realisedMargin !== null && m.marginFloor !== null && Number(m.realisedMargin) < Number(m.marginFloor)) {
    out.push({
      // The price can look right beside this. So the word names the real figure.
      word: `Earns ${marginPct(m.realisedMargin)}`,
      tone: "danger",
      tip: `On real use. The limit is ${marginPct(m.marginFloor)}.`,
    });
  }
  // The cached price is a mistake in both directions. Most input is cached,
  // so it moves the most money (2026-10-09).
  if (cachedAboveInput(row)) {
    out.push({ word: "Cached price", tone: "danger", tip: "Cached input costs more than new input." });
  }
  if (cachedGivenAway(row, savedAssumptions(price)) !== null) {
    out.push({ word: "Cached is free", tone: "danger", tip: "We pay for cached input and charge nothing." });
  }
  if (priceState(row) === "unpriced") {
    out.push({ word: "No price", tone: "warn", tip: "It answers, and it bills nothing." });
  }
  return out;
}

/** The vendors that hold a key and still refuse each call, and why: the account
 *  is empty, or the vendor rejects the key. */
export type DeadVendors = Record<string, string>;
export type ServeContext = ChainContext & { dead?: DeadVendors };

export function deadVendors(health: VendorHealth[]): DeadVendors {
  const dead = health.filter((h) => h.status === "out" || h.status === "refusing");
  return Object.fromEntries(dead.map((h) => [h.provider, h.status === "out" ? "No credit" : healthLabel(h.status, h.machineIdentity)]));
}

const deadWord = (model: string, ctx: ServeContext): string | null => ctx.dead?.[providerOf(model)] ?? null;

/** One state for the dead vendors of a chain. When another model of the chain
 *  still answers, the tier serves: that is a warning and not a stop. */
function deadState(job: TierJob, ctx: ServeContext): State | null {
  const at = orderedChain(job).findIndex((s) => deadWord(s.model, ctx) !== null);
  if (at < 0) return null;
  const word = deadWord(orderedChain(job)[at].model, ctx) as string;
  const live = chainNodes(job, ctx).findIndex((n) => !n.bad);
  if (live < 0) return { word, tone: "danger", tip: "The vendor refuses each call." };
  return { word, tone: "warn", tip: live > at ? "The vendor refuses each call. The backup answers." : "A backup cannot answer. The first model answers." };
}

/** Each state of one row, worst first. The table shows the first one. */
export function statesOf(tier: Tier, job: TierJob, price: TierPriceRow | null, ctx: ServeContext, credit: CreditPrice | null): State[] {
  if (job.chain.length === 0) {
    // A person can pick a chat tier. With no model, each call to it fails.
    return tier.registered && tier.customerVisible && job.task === "chat"
      ? [{ word: "No model", tone: "warn", tip: "A customer can pick it, and it cannot answer." }]
      : [{ word: "Off", tone: "off", tip: "It has no model." }];
  }
  const chain = chainStates(chainProblems(job, ctx));
  const dead = deadState(job, ctx);
  if (dead?.tone === "danger") chain.unshift(dead);
  const own: State[] = [];
  if (!tier.registered || !tier.task) {
    own.push({ word: "Not registered", tone: "warn", tip: "It answers, and it cannot have a price." });
  } else if (job.task !== tier.task) {
    own.push({ word: "Wrong job", tone: "warn", tip: "This tier is for another job. It still answers." });
  }
  const money = price ? priceStates(price, credit) : [];
  const all = [...chain, ...money, ...own];
  const bad = all.filter((s) => s.tone === "danger");
  // No price loses money on each call now. No backup is a risk for later.
  const warn = [...(dead?.tone === "warn" ? [dead] : []), ...own, ...money.filter((s) => s.tone === "warn"), ...chain.filter((s) => s.tone === "warn")];
  if (bad.length + warn.length === 0) return [{ word: "Ready", tone: "ok", tip: "It answers, and it has a backup." }];
  return [...bad, ...warn];
}

/** Why each model of a chain cannot answer, or null for a good one. */
export function chainNodes(job: TierJob, ctx: ServeContext): ChainNode[] {
  return orderedChain(job).map((step) => {
    // One step at a time, so a reason names its own model. "No backup" is a
    // fact about the chain and not about a model, so only a danger counts.
    const bad = chainStates(chainProblems({ ...job, chain: [step] }, ctx)).find((s) => s.tone === "danger");
    return { label: shortModel(step.model), bad: bad?.word ?? deadWord(step.model, ctx) };
  });
}

const UNIT: Record<string, string> = { minutes: "min", seconds: "sec", characters: "char" };
export const shortUnit = (unit: string): string => UNIT[unit] ?? singular(unit);

const pair = (a: string | null, b: string | null) => `${a ?? "?"} / ${b ?? "?"}`;
/** Every digit that counts. Two decimals show a price per character as 0. */
export const plain = (v: string | number): string => Number(v).toLocaleString("en-IN", { maximumFractionDigits: 12 });
const usd = (n: number | null) => (n === null ? null : `$${plain(n)}`);

/** What one model costs us, with its unit. Rupees when a credit has a price,
 *  and the dollars of the vendor when it has none. Null means not known, and
 *  not known is never free. */
export function payText(m: CatalogModel | null, task: string, unit: string, credit: CreditPrice | null): string | null {
  if (!m) return null;
  const token = unit.includes("token");
  if (token ? m.inputPer1M === null && m.outputPer1M === null : perUnit(task, m) === null) return null;
  const a = savedAssumptions(credit);
  if (!token) {
    const one = perUnit(task, m);
    const text = a ? inrLabel(String((one as number) * (a.inrPerUsd as number) / (a.inrPerCredit as number)), credit) : usd(one);
    return `${text} / ${shortUnit(unit)}`;
  }
  const rupee = (n: number | null) =>
    n === null ? null : a ? inrLabel(String((n * (a.inrPerUsd as number)) / (a.inrPerCredit as number)), credit) : usd(n);
  // An embedding has no output. "₹2 / ₹0" says nothing more than "₹2".
  return m.outputPer1M === null || (m.outputPer1M === 0 && task === "embed")
    ? (rupee(m.inputPer1M) as string)
    : pair(rupee(m.inputPer1M), rupee(m.outputPer1M));
}

function perUnit(task: string, m: CatalogModel): number | null {
  if (task === "transcribe") return m.perMinuteUsd;
  if (task === "speak") return m.perCharacterUsd;
  if (task === "image") return m.perImageUsd;
  return null;
}

export type Money = { text: string; tone: "ok" | "warn" | "danger" | "muted" | null; tip?: string };

/** What a customer pays now. */
export function chargeOf(row: TierPriceRow, credit: CreditPrice | null): Money {
  const st = priceState(row);
  if (st === "unbound" && row.rate === null) return { text: "", tone: null };
  if (st === "absorbed" || row.rate?.mode === "absorbed") return { text: "Free", tone: null, tip: "Free on purpose." };
  const r = row.rate;
  if (r === null || r.mode !== "priced") return { text: "None", tone: "warn", tip: "It bills nothing." };
  const inr = (v: string) => inrLabel(v, credit);
  if (!row.tokenPriced) {
    const one = inr(r.creditsPerUnit);
    return {
      text: `${one ?? `${plain(r.creditsPerUnit)} credits`} / ${shortUnit(row.unit)}`,
      tone: null,
      tip: `${r.creditsPerUnit} credits / ${shortUnit(row.unit)}`,
    };
  }
  const [i, o] = [inr(r.inputPer1m), inr(r.outputPer1m)];
  return {
    text: i && o ? pair(i, o) : `${pair(plain(r.inputPer1m), plain(r.outputPer1m))} credits`,
    tone: null,
    tip: `${plain(r.inputPer1m)} in, ${plain(r.outputPer1m)} out, ${plain(r.cachedInputPer1m)} cached, in credits`,
  };
}

/** The planned margin on the input price, and each price in the tip. One
 *  number once hid a cached price that was 99 percent margin (2026-10-09). */
export function marginOf(row: TierPriceRow, credit: CreditPrice | null): Money {
  const a = savedAssumptions(credit);
  const planned = plannedMargin(row, a);
  if (planned === null) {
    // A price with no known cost has a margin that nobody knows. Not zero.
    return row.rate?.mode === "priced" && row.primaryId !== null
      ? { text: "Unknown", tone: "muted", tip: "The model has no vendor price." }
      : { text: "", tone: null };
  }
  const legs = legMargins(row, a);
  return {
    text: marginLabelPct(planned),
    tone: planned < 0 ? "danger" : null,
    tip: legs ? legsText(legs) : undefined,
  };
}

export const legsText = (l: { input: number | null; output: number | null; cached: number | null }): string =>
  `In ${marginLabelPct(l.input)}, out ${marginLabelPct(l.output)}, cached ${marginLabelPct(l.cached)}`;

export type TierRow = {
  key: string;
  name: string;
  group: Group;
  tier: Tier;
  job: TierJob;
  /** Null when the Console would refuse a price for this pair. */
  price: TierPriceRow | null;
  nodes: ChainNode[];
  pay: Money;
  charge: Money;
  margin: Money;
  states: State[];
};

/** One row for each tier and job, in the order of the screen. */
export function tierRows(cat: AiCatalog, armed: string[], dead: DeadVendors = {}): { group: Group; rows: TierRow[] }[] {
  const ctx: ServeContext = { models: cat.models, armed, dead };
  const price = pricer(cat);
  const labels = new Map(cat.tasks.map((t) => [t.slug, t.label]));
  const rows = cat.tiers.flatMap((tier) =>
    jobsOf(tier).map((job): TierRow => {
      // The Console refuses a price for a tier it does not know, and for the
      // wrong job of a tier (D68). So the row has no price at all.
      const can = tier.registered && Boolean(tier.task) && job.task === tier.task;
      const full = price(tier, job.task);
      const p = can ? full : null;
      return {
        key: `${tier.slug}::${job.task}`,
        name: tier.task && job.task !== tier.task ? `${tierName(tier)}, ${(labels.get(job.task) ?? job.task).toLowerCase()}` : tierName(tier),
        group: tier.registered && tier.task ? (GROUP_OF[job.task] ?? "Behind the scenes") : "Not registered",
        tier,
        job,
        price: p,
        nodes: chainNodes(job, ctx),
        pay: payOf(full, cat.creditPrice),
        charge: p ? chargeOf(p, cat.creditPrice) : { text: "", tone: null },
        margin: p ? marginOf(p, cat.creditPrice) : { text: "", tone: null },
        states: statesOf(tier, job, p, ctx, cat.creditPrice),
      };
    }),
  );
  return GROUPS.map((group) => ({ group, rows: rows.filter((r) => r.group === group) })).filter((g) => g.rows.length > 0);
}

/** What the first model of a tier costs us. */
export function payOf(row: TierPriceRow, credit: CreditPrice | null): Money {
  if (row.primaryId === null) return { text: "", tone: null };
  const text = payText(row.primary, row.task, row.unit, credit);
  if (text === null) {
    return reportsCost(providerOf(row.primaryId), [row.task])
      ? { text: "Per call", tone: "muted", tip: "The vendor states the cost of each call." }
      : { text: "Unknown", tone: "warn", tip: "The model has no vendor price." };
  }
  const cached = rowCost(row, savedAssumptions(credit)).cached;
  return {
    text,
    tone: null,
    tip: row.tokenPriced ? `Cached ${cached === null ? "not known" : inrLabel(String(cached), credit)}` : undefined,
  };
}

/** A row that a person must look at. An Off row is a choice, not a fault. */
export const needsLook = (r: { states: State[] }): boolean => r.states[0].tone === "warn" || r.states[0].tone === "danger";

export type Use = { slug: string; name: string; rank: number };

/** The tiers that use a model, first choices first. */
export function usedBy(model: string, tiers: Tier[]): Use[] {
  const out: Use[] = [];
  for (const t of tiers) {
    for (const j of t.jobs) {
      const at = orderedChain(j).findIndex((s) => s.model === model);
      if (at >= 0 && !out.some((u) => u.slug === t.slug)) out.push({ slug: t.slug, name: tierName(t), rank: at + 1 });
    }
  }
  return out.sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
}
