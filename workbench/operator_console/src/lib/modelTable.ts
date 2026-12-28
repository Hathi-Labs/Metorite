// The model table: each vendor is a group row, and its models are the rows
// under it (operator_console_redesign.md §4.1). `modelTable.test.ts` is the
// fence, because this app has no React renderer in its suite.

import type { AiCatalog, CatalogModel, FeedModel, ModelKind, ProviderAccount, Tier, VendorFeed, VendorHealth } from "./contract";
import { driftFor, feedById } from "./feed";
import { type SortKey, matchesQuery, retirementOf, sortModels, statusOf } from "./modelSearch";
import { healthLabel, healthTone } from "./providerHealth";
import { type ProviderGroup, groupByProvider, groupStatus, identityLabel, reportsCost } from "./providers";
import { KNOWN_PROVIDERS } from "./providerGuides";
import { providerOf } from "./readiness";
import { type Money, type Use, payText, plain, usedBy } from "./tierTable";
import type { StatusTone } from "./tone";

// ── The words of a cell ─────────────────────────────────────────────────────

const JOB: Record<ModelKind, string> = {
  chat: "chat",
  reasoning: "thinks",
  vision: "images",
  image: "makes images",
  transcribe: "speech to text",
  speak: "text to speech",
  embed: "search index",
  decide: "decisions",
};

/** "Chat, images". The vocabulary of a filter word is `KIND_LABEL` still. */
export function jobText(kinds: ModelKind[]): string {
  const t = kinds.map((k) => JOB[k]).join(", ");
  return t ? t[0].toUpperCase() + t.slice(1) : "";
}

const IST = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** "27 Dec, 14:00", in India. The same on the server and in the browser. */
export function istWhen(iso: string | null): string | null {
  const at = iso ? new Date(iso) : null;
  if (!at || Number.isNaN(at.getTime())) return null;
  const p = Object.fromEntries(IST.formatToParts(at).map((x) => [x.type, x.value]));
  return `${p.day} ${p.month}, ${p.hour}:${p.minute}`;
}

/** "9 Jan 2027". The date alone, from an ISO string. */
export function dayText(iso: string): string {
  const at = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(at.getTime())) return iso;
  // The month alone from the locale. "en-GB" writes "Sept" in one runtime and
  // "Sep" in another, and the page then differs from its own server text.
  return `${at.getUTCDate()} ${at.toLocaleDateString("en-US", { month: "short", timeZone: "UTC" })} ${at.getUTCFullYear()}`;
}

// ── One model ───────────────────────────────────────────────────────────────

export type ModelRow = {
  m: CatalogModel;
  feed: FeedModel | undefined;
  pay: Money;
  uses: Use[];
  /** The date on which the vendor stops the model, when it is near. */
  retires: { word: string; tone: "warn" | "danger"; tip: string } | null;
  /** The row that a person must look at. */
  alert: boolean;
};

const unitOf = (m: CatalogModel): [string, string] =>
  m.kinds.includes("transcribe")
    ? ["transcribe", "minutes"]
    : m.kinds.includes("speak")
      ? ["speak", "characters"]
      : m.kinds.includes("image")
        ? ["image", "images"]
        : [m.kinds.includes("embed") ? "embed" : "chat", "tokens"];

export function modelRow(m: CatalogModel, cat: AiCatalog, armed: string[], feed: FeedModel | undefined, today: Date): ModelRow {
  const [task, unit] = unitOf(m);
  // Some voice and image models charge by the token, so that is the second try.
  const text = payText(m, task, unit, cat.creditPrice) ?? payText(m, "chat", "tokens", cat.creditPrice);
  const drift = driftFor(m, feed);
  const pay: Money =
    text === null
      ? reportsCost(m.provider, m.kinds)
        ? { text: "Per call", tone: "muted", tip: "The vendor states the cost of each call." }
        : { text: "Unknown", tone: "warn", tip: "Nobody entered the vendor price." }
      : drift.length > 0
        ? { text, tone: "warn", tip: `Vendor now: ${drift.map((d) => `${d.label} $${plain(d.upstream)}, not $${plain(d.ours)}`).join("; ")}` }
        : { text, tone: null, tip: m.offpeakStartUtc ? "The full-price hours. It is cheaper at night." : undefined };
  const end = retirementOf(feed?.deprecatedOn ?? null, today);
  return {
    m,
    feed,
    pay,
    uses: usedBy(m.id, cat.tiers),
    retires: end && {
      word: end.days < 0 ? "Retired" : end.days === 0 ? "Ends today" : `Ends in ${end.days} days`,
      tone: end.tone === "danger" ? "danger" : "warn",
      tip: `The vendor's end date is ${dayText(feed?.deprecatedOn as string)}.`,
    },
    alert: end !== null || pay.tone === "warn" || !m.declared || statusOf(m, armed) === "nokey",
  };
}

// ── One vendor ──────────────────────────────────────────────────────────────

export type VendorRow = {
  provider: string;
  name: string;
  /** The live key for each customer, or null. The key itself never comes back. */
  platform: ProviderAccount | null;
  /** Customers with a key of their own. They are not coverage for the rest. */
  own: ProviderAccount[];
  /** The platform signs with its own identity, so no key exists to install. */
  identity: boolean;
  state: { word: string; tone: StatusTone; tip?: string };
  facts: { text: string; tone: "warn" | "danger" | null; tip?: string }[];
  /** Tiers that call this vendor. */
  tiers: string[];
  /** A person took the shared key away. The row stays, so nobody forgets it. */
  removed: boolean;
  models: ModelRow[];
  alert: boolean;
};

const CURRENCY: Record<string, string> = { USD: "$", EUR: "€", INR: "₹", CNY: "¥" };

export function balanceText(h: VendorHealth): string | null {
  if (h.balance === null) return null;
  const n = Number(h.balance);
  if (!Number.isFinite(n)) return `${h.balance} ${h.currency ?? ""}`.trim();
  const amount = Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const sign = n < 0 ? "-" : "";
  const mark = CURRENCY[h.currency ?? ""];
  return mark ? `${sign}${mark}${amount} left` : `${sign}${amount} ${h.currency ?? ""}`.trim() + " left";
}

/** The balance, the days it lasts, and the calls that the vendor refused. */
export function vendorFacts(h: VendorHealth | undefined): VendorRow["facts"] {
  if (!h) return [];
  const out: VendorRow["facts"] = [];
  const tone = h.status === "out" ? "danger" : h.status === "low" ? "warn" : null;
  const left = balanceText(h);
  if (left) {
    const days = h.daysLeft !== null && Number.isFinite(Number(h.daysLeft)) ? Number(h.daysLeft) : null;
    const at = istWhen(h.balanceCheckedAt);
    const limit = h.threshold ? balanceText({ ...h, balance: h.threshold })?.replace(/ left$/, "") : null;
    out.push({
      text: days === null ? left : `${left}, ${days} ${days === 1 ? "day" : "days"}`,
      tone,
      tip: [at && `Checked ${at}`, limit && `Low under ${limit}`].filter(Boolean).join(". ") || undefined,
    });
  }
  if (h.refusals24h > 0) {
    out.push({
      text: `${h.refusals24h} ${h.refusals24h === 1 ? "call" : "calls"} refused, 24h`,
      tone: h.status === "refusing" ? "danger" : null,
      tip: [h.lastRefusalStatus !== null && `Code ${h.lastRefusalStatus}`, istWhen(h.lastRefusalAt)].filter(Boolean).join(", ") || undefined,
    });
  }
  if (h.serverErrors24h > 0) out.push({ text: `${h.serverErrors24h} vendor errors, 24h`, tone: null });
  return out;
}

/** One state for a vendor. A missing key comes first: with no key, a balance
 *  says nothing. */
export function vendorState(g: ProviderGroup, h: VendorHealth | undefined, identity: boolean, needed: boolean): VendorRow["state"] {
  if (!g.platform && !identity) {
    const st = groupStatus(g);
    const tone: StatusTone = needed ? "danger" : "off";
    if (st === "byok-only") return { word: "No shared key", tone, tip: "Only customers with their own key can call it." };
    // Removed is a decision that a person took. "No key" invites the next
    // person to undo it with no thought.
    if (st === "dropped") return { word: "Key removed", tone };
    return { word: "No key", tone, tip: needed ? "A tier uses it, so its calls fail." : undefined };
  }
  if (!h) return { word: identity ? "No key needed" : "Not checked", tone: "neutral" };
  const word = h.status === "ok" ? "Working" : h.status === "unknown" ? "Balance hidden" : healthLabel(h.status, h.machineIdentity);
  const why = [h.reason, h.probeError].filter(Boolean).join(" ");
  return { word, tone: healthTone(h.status), tip: why || undefined };
}

export type ModelView = { shown: VendorRow[]; rest: string[] };

/** Each vendor that a person must see, and the names of the rest.
 *
 * A vendor shows when it has a key or an identity, a model, or a tier that
 * calls it. So a missing key that breaks a tier is never behind a button. */
export function vendorRows(cat: AiCatalog, accounts: ProviderAccount[], health: VendorHealth[], armed: string[], identity: string[], today: Date): ModelView {
  const byId = feedById(cat.feed);
  const steps = cat.tiers.flatMap((t) => t.jobs.flatMap((j) => j.chain.map((s) => ({ t, model: s.model }))));
  const names = [...new Set([...KNOWN_PROVIDERS, ...identity, ...cat.models.map((m) => m.provider), ...steps.map((s) => providerOf(s.model))])];
  const all = groupByProvider(accounts, names).map((g): VendorRow => {
    const signed = identity.includes(g.provider);
    const h = health.find((x) => x.provider === g.provider);
    const models = cat.models.filter((m) => m.provider === g.provider).map((m) => modelRow(m, cat, armed, byId.get(m.id), today));
    const tiers = [...new Set(steps.filter((s) => providerOf(s.model) === g.provider).map((s) => s.t.slug))];
    const state = vendorState(g, h, signed, tiers.length > 0);
    return {
      provider: g.provider,
      name: identityLabel(g.provider),
      platform: g.platform,
      own: g.byok,
      identity: signed,
      state,
      facts: vendorFacts(h),
      tiers,
      removed: groupStatus(g) === "dropped",
      models,
      alert: state.tone === "danger" || state.tone === "warn",
    };
  });
  const on = (v: VendorRow) => v.platform !== null || v.own.length > 0 || v.identity || v.removed || v.models.length > 0 || v.tiers.length > 0;
  // Trouble first, then the vendors that serve, then the rest by name.
  const weight = (v: VendorRow) => (v.state.tone === "danger" ? 0 : v.state.tone === "warn" ? 1 : v.platform || v.identity ? 2 : 3);
  return {
    shown: all.filter(on).sort((a, b) => weight(a) - weight(b) || a.name.localeCompare(b.name)),
    rest: all.filter((v) => !on(v)).map((v) => v.provider),
  };
}

/** The table after the filter box, the Alerts chip and the sort. A vendor
 *  whose own name matches keeps all its models. */
export function filterVendors(rows: VendorRow[], query: string, alerts: boolean, sort: SortKey | null): VendorRow[] {
  const q = query.trim().toLowerCase();
  return rows.flatMap((v) => {
    const vendor = !q || `${v.provider} ${v.name}`.toLowerCase().includes(q);
    const models = v.models.filter((r) => (vendor || matchesQuery(r.m, q)) && (!alerts || r.alert));
    if (models.length === 0 && !(vendor && (alerts ? v.alert : true))) return [];
    if (!sort) return [{ ...v, models }];
    const at = new Map(sortModels(models.map((r) => r.m), sort).map((m, i) => [m.id, i]));
    return [{ ...v, models: [...models].sort((a, b) => (at.get(a.m.id) as number) - (at.get(b.m.id) as number)) }];
  });
}

export const alertsIn = (rows: VendorRow[]): number =>
  rows.reduce((n, v) => n + (v.alert ? 1 : 0) + v.models.filter((r) => r.alert).length, 0);

/** How old the vendor price list is. A person fetches it, so its age is a fact
 *  they must see. */
export function priceAge(feed: VendorFeed, now: Date): { text: string; tone: "warn" | null; tip: string } {
  if (!feed.syncedAt) return { text: "Prices never fetched", tone: "warn", tip: "Each price here was typed." };
  const days = Math.max(0, Math.floor((now.getTime() - new Date(feed.syncedAt).getTime()) / 86_400_000));
  const text = days === 0 ? "Prices from today" : `Prices ${days} ${days === 1 ? "day" : "days"} old`;
  const from = feed.source === "packaged:litellm" ? "a saved copy" : "the live list";
  return { text, tone: days > 7 ? "warn" : null, tip: `${feed.models} models, from ${from}.` };
}
