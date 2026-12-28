// How many people of one customer used AI (operator_usage_analytics.md, USG-1).
//
// 🔴 The words are "used AI", never "active". The Console counts AI calls only,
// and a person can work all day with none. Pure functions, and
// `peopleUse.test.ts` is the fence.

import type { UsageRange } from "./range";
import { appWords } from "./usage";

/** 🔴 Null is "not known", and never 0: nobody recorded who started the AI. */
export type People = number | null;

export type PeopleUse = {
  /** Different people in the chosen period. */
  people: People;
  /** The last 7 and 30 days in India, today included, for each period. */
  people7: People;
  people30: People;
  /** The day after the last unknown day of the last 30, or null. */
  knownFrom: string | null;
  days: { day: string; people: People }[];
  /** `module` is a key of the Console's closed list. Null is Unknown. The calls
   *  hold automatic work too, so a module can have calls and 0 people. */
  modules: { module: string | null; people: People; calls: number }[];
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
  if (!b.days.every((d) => typeof d?.day === "string" && isPeople(d.people))) return null;
  if (!b.modules.every((m) => m && isPeople(m.people) && isCount(m.calls))) return null;
  return b as PeopleUse;
}

/** The day before `today` by `n` days, both as YYYY-MM-DD. */
const daysBefore = (today: string, n: number): string =>
  new Date(Date.parse(today) - n * 86_400_000).toISOString().slice(0, 10);

export type Figure = { label: string; people: People; /** The first day that it knows, when it misses some. */ since: string | null };

/** The figures of the tab: 7 days, 30 days, and the period when it is another. */
export function peopleFigures(use: PeopleUse, range: UsageRange, today: string): Figure[] {
  // The Console names `knownFrom` for the last 30 days only. The days of the
  // answer hold the same fact for each longer or older period.
  const lost = use.days.findLastIndex((d) => d.people === null);
  const inWindow = (first: string) => (use.knownFrom !== null && use.knownFrom > first ? use.knownFrom : null);
  const out: Figure[] = [
    { label: "Last 7 days", people: use.people7, since: inWindow(daysBefore(today, 6)) },
    { label: "Last 30 days", people: use.people30, since: inWindow(daysBefore(today, 29)) },
  ];
  if (range.key !== "7d" && range.key !== "30d") {
    out.push({
      label: range.label.charAt(0).toUpperCase() + range.label.slice(1),
      people: use.people,
      since: lost < 0 ? null : (use.days[lost + 1]?.day ?? null),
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

/** "1 person", "4 people", "Not known". */
export const peopleWords = (n: People): string => n === null ? "Not known" : `${n.toLocaleString("en-IN")} ${n === 1 ? "person" : "people"}`;
