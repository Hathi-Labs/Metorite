// How the people of one customer use the platform (operator_usage_analytics.md, USG-3).
//
// The answer of `GET /admin/usage/active` of the Console, and the words for it.
// Here "active" is right: the box recorded that a person used the platform.
// Pure functions, and `activeUse.test.ts` is the fence. `moduleWords` and
// `notServed` of `peopleUse.ts` serve this read too.

import { consoleQuery, type UsageRange } from "./range";

/** The path of the read for a period. `range.older` counts the records from before
 *  the start date of the customer too. */
export const activeUsePath = (orgSlug: string, range: UsageRange): string =>
  `/admin/usage/active?${consoleQuery(range)}&org_slug=${encodeURIComponent(orgSlug)}`;

/** 🔴 Null is "not known", and never 0. */
export type Known = number | null;

export type ActiveUse = {
  windowDays: number;
  /** "never": no day is measured. "stopped": no report for today or yesterday in 26 hours. */
  tracking: "never" | "on" | "stopped";
  /** The first and the last day with a report. Null: none yet, or none since the
   *  start date of the customer. `tracking` can be "on" then. */
  since: string | null;
  lastDay: string | null;
  /** The days of the period, from `since` to today, with no report. */
  unmeasuredDays: Known;
  /** The windows of 1, 7 and 30 days, in this order. Each ends today, for each
   *  period. `before` is the window before it, or null when a day of one of
   *  the two windows has no report. `unmeasured` is the days of the window from
   *  `since` to today with no report, also today before its first one.
   *  `atLeast`: a person can be missing in the count, so say "At least 12 people". */
  active: { days: number; people: Known; before: Known; unmeasured: Known; atLeast: boolean }[];
  /** Each day of the period from `since`. 0 is a day with nobody, and null is a day
   *  with no report. 🔴 Never draw null as 0. */
  days: { day: string; people: Known }[];
  /** All minutes of the period. An estimate, so say "about". */
  minutes: Known;
  /** The most minutes first. `share` is 0 to 1, or null with no minutes. */
  modules: { module: string; people: Known; minutes: number; visits: number; share: number | null; atLeast: boolean }[];
  /** The most first. */
  acts: { act: string; people: Known; count: number; atLeast: boolean }[];
};

const isCount = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const isKnown = (v: unknown): v is Known => v === null || isCount(v);
const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
const isShare = (v: unknown): boolean => v === null || (typeof v === "number" && v >= 0 && v <= 1);

/** The Console says `at_least`. An older Console does not, and that reads as false. */
function withAtLeast<T extends object>(entry: T): T & { atLeast: boolean } {
  const { at_least, ...rest } = entry as T & { at_least?: unknown };
  return { ...(rest as T), atLeast: at_least === true };
}

/** The answer, or null when it is not one. A missing count is never a zero. */
export function readActiveUse(body: unknown): ActiveUse | null {
  const b = body as Partial<ActiveUse> | null;
  if (!b || !isCount(b.windowDays) || !isKnown(b.minutes)) return null;
  if (!["never", "on", "stopped"].includes(b.tracking as string) || !isKnown(b.unmeasuredDays)) return null;
  if (![b.since, b.lastDay].every((d) => d === null || isDay(d))) return null;
  if (![b.active, b.days, b.modules, b.acts].every(Array.isArray)) return null;
  const { active, days, modules, acts } = b as ActiveUse;
  if (active.map((a) => a?.days).join() !== "1,7,30") return null;
  if (!active.every((a) => isKnown(a.people) && isKnown(a.before) && isKnown(a.unmeasured))) return null;
  if (!days.every((d) => isDay(d?.day) && isKnown(d.people))) return null;
  if (!modules.every((m) => typeof m?.module === "string" && isKnown(m.people) && isCount(m.minutes)
    && isCount(m.visits) && isShare(m.share))) return null;
  if (!acts.every((a) => typeof a?.act === "string" && isKnown(a.people) && isCount(a.count))) return null;
  return {
    ...(b as ActiveUse),
    active: active.map(withAtLeast), modules: modules.map(withAtLeast), acts: acts.map(withAtLeast),
  };
}

/** False: no report ever came. The page then shows the AI cards, and one line. */
export const hasRecord = (use: ActiveUse): boolean => use.tracking !== "never";

/** The way of a figure against the window before. Null: nothing to compare with. */
export function changeOf(figure: { people: Known; before: Known }): "up" | "down" | "same" | null {
  const { people, before } = figure;
  if (people === null || before === null) return null;
  return people === before ? "same" : people > before ? "up" : "down";
}

/** "about 45 min", "about 3 h", "about 1,250 h". */
export function minutesWords(minutes: number): string {
  if (minutes === 0) return "under 1 min";
  if (minutes < 60) return `about ${minutes} min`;
  const hours = minutes / 60;
  return `about ${hours.toLocaleString("en-IN", { maximumFractionDigits: hours < 10 ? 1 : 0 })} h`;
}

/** "34%". A small part that is not 0 says "under 1%". */
export function shareWords(share: number | null): string {
  if (share === null) return "Not known";
  return share > 0 && share < 0.01 ? "under 1%" : `${Math.round(share * 100)}%`;
}

const ACTS: Record<string, string> = {
  app_made: "Apps made",
  app_published: "Apps published",
  app_shared: "Apps shared",
  person_invited: "People invited",
  tool_connected: "Tools connected",
  assistant_connected: "AI assistants connected",
  workflow_made: "Workflows made",
  workflow_run: "Workflows run by hand",
};

/** The name of an act. A key that this console does not know shows as words. */
export const actWords = (act: string): string =>
  Object.hasOwn(ACTS, act) ? ACTS[act] : act.replaceAll("_", " ");
