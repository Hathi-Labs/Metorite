// How many people of one customer used AI (operator_usage_analytics.md, USG-1).
//
// 🔴 The words are "used AI", never "active". The Console counts AI calls only,
// and a person can work all day with none. Pure functions, and
// `peopleUse.test.ts` is the fence.

import type { UsageRange } from "./range";
import { appWords } from "./usage";

/** 🔴 Null is "not known", and never 0: the window has no day with a record of
 *  who started the AI. */
export type People = number | null;

export type PeopleUse = {
  /** Different people in the chosen period. */
  people: People;
  /** The last 7 and 30 days in India, today included, for each period. */
  people7: People;
  people30: People;
  /** Each count and list starts here, when it is inside the window. It is the
   *  first full known day, or tomorrow, or null when each day is known. */
  knownFrom: string | null;
  days: { day: string; people: number }[];
  /** `module` is a key of the Console's closed list. Null is Unknown. The calls
   *  hold automatic work too, so a module can have calls and 0 people. */
  modules: { module: string | null; people: number; calls: number }[];
};

/** The Console does not serve the read: its switch is off, or it is older than
 *  the route. Each other failure is a failed read, and the page must say so. */
export function notServed(res: { status: number; body: string }): boolean {
  if (res.status !== 404) return false;
  try {
    const detail = (JSON.parse(res.body) as { detail?: unknown } | null)?.detail;
    // FastAPI says "Not Found" for a path that it does not have.
    return detail === "usage_off" || detail === "Not Found";
  } catch {
    return false;
  }
}

const isCount = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;

const isPeople = (v: unknown): v is People => v === null || isCount(v);

/** The answer, or null when it is not one. A missing count is never a zero. */
export function readPeopleUse(body: unknown): PeopleUse | null {
  const b = body as Partial<PeopleUse> | null;
  if (!b || ![b.people, b.people7, b.people30].every(isPeople)) return null;
  if (b.knownFrom !== null && typeof b.knownFrom !== "string") return null;
  if (!Array.isArray(b.days) || !Array.isArray(b.modules)) return null;
  if (!b.days.every((d) => typeof d?.day === "string" && isCount(d.people))) return null;
  if (!b.modules.every((m) => m && isCount(m.people) && isCount(m.calls))) return null;
  return b as PeopleUse;
}

/** The day before `today` by `n` days, both as YYYY-MM-DD. */
const daysBefore = (today: string, n: number): string =>
  new Date(Date.parse(today) - n * 86_400_000).toISOString().slice(0, 10);

/** The day a count starts at, or null when it holds its whole window or none. */
function sinceOf(use: PeopleUse, people: People, first: string): string | null {
  return people !== null && use.knownFrom !== null && use.knownFrom > first ? use.knownFrom : null;
}

/** The first day of the chart and the table, when it is not that of the period. */
export const knownSince = (use: PeopleUse, range: UsageRange, today: string): string | null =>
  sinceOf(use, use.people, range.from ?? daysBefore(today, range.days - 1));

export type Figure = { label: string; people: People; since: string | null };

/** The figures of the tab: 7 days, 30 days, and the period when it is another. */
export function peopleFigures(use: PeopleUse, range: UsageRange, today: string): Figure[] {
  const out: Figure[] = [
    { label: "Last 7 days", people: use.people7, since: sinceOf(use, use.people7, daysBefore(today, 6)) },
    { label: "Last 30 days", people: use.people30, since: sinceOf(use, use.people30, daysBefore(today, 29)) },
  ];
  if (range.key !== "7d" && range.key !== "30d") {
    out.push({
      label: range.label.charAt(0).toUpperCase() + range.label.slice(1),
      people: use.people,
      since: knownSince(use, range, today),
    });
  }
  return out;
}

// Only the names that the key does not spell.
const NAMES: Record<string, string> = {
  agents: "Agent Registry",
  crm: "CRM",
  "custom-app": "Custom apps",
  memory: "Memories",
  observability: "Live Activity",
  whatsapp: "WhatsApp",
};

export function moduleWords(key: string | null): string {
  return key === null ? "Unknown" : (NAMES[key] ?? appWords(key));
}

/** "1 person", "4 people". */
export const peopleWords = (n: number): string => `${n.toLocaleString("en-IN")} ${n === 1 ? "person" : "people"}`;
