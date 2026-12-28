// How many people of one customer used AI (operator_usage_analytics.md, USG-1).
//
// 🔴 The words are "used AI", never "active". The Console counts AI calls only,
// and a person can work all day with none. Pure functions, and
// `peopleUse.test.ts` is the fence.

import { appWords } from "./usage";

export type PeopleUse = {
  /** Different people in the chosen period. */
  people: number;
  /** The last 7 and 30 days in India, today included, for each period. */
  people7: number;
  people30: number;
  /** Calls with no proved person, such as a job. They are nobody. */
  unprovedCalls: number;
  days: { day: string; people: number; unprovedCalls: number }[];
  /** `module` is a key of the Console's closed list. Null is Unknown. */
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

/** The answer, or null when it is not one. A missing count is never a zero. */
export function readPeopleUse(body: unknown): PeopleUse | null {
  const b = body as Partial<PeopleUse> | null;
  if (!b || ![b.people, b.people7, b.people30, b.unprovedCalls].every(isCount)) return null;
  if (!Array.isArray(b.days) || !Array.isArray(b.modules)) return null;
  if (!b.days.every((d) => typeof d?.day === "string" && isCount(d.people) && isCount(d.unprovedCalls))) return null;
  if (!b.modules.every((m) => m && isCount(m.people) && isCount(m.calls))) return null;
  return b as PeopleUse;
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
