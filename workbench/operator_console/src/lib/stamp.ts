// "Changed by Priya, 3 days ago": who changed a thing last, from the record
// (`operator_signin_and_record.md` §6). The Console decides which acts change a
// thing. This file holds the words only.
//
// ⚠️ Pure functions only. `stamp.test.ts` is the fence.

import { SHARED_TOKEN_WORDS } from "./activityWords";
import { daysUntil, formatDay, formatWhen } from "./format";

export type Target = { kind: string; id: string };

/** Each kind of thing that a record names, in words. The Console owns the list
 *  (`audit.TARGET_KINDS`), and `stamp.test.ts` compares the two. */
export const KIND_WORDS: Record<string, string> = {
  app: "App",
  app_release: "App release",
  credit_price: "Credit price",
  deployment: "Server",
  deployment_key: "Server key",
  discount: "Discount",
  feed: "Vendor prices",
  form: "Form",
  member: "Member",
  model: "Model",
  operator: "Staff",
  order: "Order",
  org: "Customer",
  org_key: "API key",
  provider_key: "Vendor key",
  route: "Page",
  tier: "Tier",
  tier_rate: "Tier price",
};

export const targetKey = (t: Target): string => `${t.kind}:${t.id}`;

/** The target of `?target=tier:tier-fast`, or of a kind alone. Null for a word
 *  that is no kind. Only the first colon divides, because the name of a model
 *  can hold one. */
export function targetFrom(raw: string): { kind: string; id: string | null } | null {
  const at = raw.indexOf(":");
  const kind = at < 0 ? raw : raw.slice(0, at);
  if (!Object.hasOwn(KIND_WORDS, kind)) return null;
  return { kind, id: (at < 0 ? "" : raw.slice(at + 1)) || null };
}

/** Team, Activity with the filter on one thing. */
export const targetHref = (t: Target): string => `/team?target=${encodeURIComponent(targetKey(t))}`;

export type Last = {
  target_kind: string;
  target_id: string;
  actor: string;
  actor_kind: string;
  created_at: string | null;
};

/** The first name in an address: "priya.nair@…" is "Priya". The tip holds the
 *  whole address, because two people can share a first name. */
export function whoWords(last: Pick<Last, "actor" | "actor_kind">): string {
  if (last.actor_kind === "breakglass") return SHARED_TOKEN_WORDS;
  if (last.actor_kind === "system") return "System";
  if (last.actor_kind === "deployment") return "A server";
  const first = /^\p{L}+/u.exec(last.actor)?.[0];
  const name = first ? first[0].toUpperCase() + first.slice(1) : last.actor;
  // A customer renamed the company in the app. That person is none of our staff.
  return last.actor_kind === "member" ? `${name} (customer)` : name;
}

/** "3 days ago". Days are India days. After 30 days it is the date. */
export function agoWords(iso: string | null, now: Date): string {
  const at = iso ? Date.parse(iso) : NaN;
  if (Number.isNaN(at)) return "time not known";
  const minutes = Math.floor((now.getTime() - at) / 60_000);
  const say = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"} ago`;
  // The clock of the Console can be a little ahead of ours.
  if (minutes < 1) return "just now";
  if (minutes < 60) return say(minutes, "minute");
  if (minutes < 24 * 60) return say(Math.floor(minutes / 60), "hour");
  const days = -(daysUntil(iso, now) as number);
  return days > 30 ? formatDay(iso, now) : say(days, "day");
}

/** The whole name and the exact time, on hover. */
export const stampTip = (last: Last, now: Date): string =>
  `${last.actor_kind === "breakglass" ? "One token for all" : last.actor}, ${formatWhen(last.created_at, now)}`;

/** The record of targets starts on this day, so an older change has no name. */
export const NO_RECORD = "No record before 28 Dec 2026";

/** What the page knows. `failed`: the read did not come, and that is never the
 *  same as "no record". */
export type StampData = { last: Record<string, Last>; failed: boolean; now: string };

/** The most targets of one call. The Console takes 100. Fewer keeps the address
 *  under the limit of a proxy when the ids are long. */
export const PER_CALL = 40;

export function stampQueries(targets: Target[]): string[] {
  const all = [...new Set(targets.filter((t) => t.id.trim() !== "").map(targetKey))];
  const out: string[] = [];
  for (let i = 0; i < all.length; i += PER_CALL) {
    out.push(all.slice(i, i + PER_CALL).map((k) => `target=${encodeURIComponent(k)}`).join("&"));
  }
  return out;
}
