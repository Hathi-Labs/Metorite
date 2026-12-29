// How many people of one customer used AI (operator_usage_analytics.md, USG-1).
//
// 🔴 The words are "used AI", never "active". The Console counts AI calls only,
// and a person can work all day with none. Pure functions, and
// `peopleUse.test.ts` is the fence.

import type { IconName } from "./icons";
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
  /** The start date of the customer (OPC-8). Null when it has none, or when the
   *  page asked for the older records too. An older Console does not say. */
  countsFrom?: string | null;
  days: { day: string; people: number }[];
  /** `module` is a key of the Console's closed list. Null is Unknown. The calls
   *  hold automatic work too, so a module can have calls and 0 people. */
  modules: { module: string | null; people: number; calls: number }[];
  /** The figures of the window before. Null when a day of it is not known. */
  before?: Totals | null;
};

/** The three figures of one window. */
export type Totals = { people: number; perDay: number; calls: number };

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
export const daysBefore = (today: string, n: number): string =>
  new Date(Date.parse(today) - n * 86_400_000).toISOString().slice(0, 10);

/** The day a count starts at, or null when it holds its whole window or none. */
function sinceOf(use: PeopleUse, people: People, first: string): string | null {
  return people !== null && use.knownFrom !== null && use.knownFrom > first ? use.knownFrom : null;
}

/** The first day of the chart and the table, when it is not that of the period. */
export const knownSince = (use: PeopleUse, range: UsageRange, today: string): string | null =>
  sinceOf(use, use.people, range.from ?? daysBefore(today, range.days - 1));

/** The figures of one window, or null when it has no known day. A day that has
 *  not come yet, or that is before the start date, is no part of the average. */
export function totals(use: PeopleUse, today: string): Totals | null {
  if (use.people === null) return null;
  const days = use.days.filter((d) => d.day <= today && d.day >= (use.countsFrom ?? ""));
  const sum = (ns: number[]) => ns.reduce((a, b) => a + b, 0);
  return {
    people: use.people,
    perDay: days.length ? sum(days.map((d) => d.people)) / days.length : 0,
    calls: sum(use.modules.map((m) => m.calls)),
  };
}

/** 🔴 The window before counts only when each day of it is known and counted. A
 *  part of a window would show a growth that did not happen. */
export const totalsBefore = (use: PeopleUse | null, from: string, today: string): Totals | null =>
  use === null || [use.knownFrom, use.countsFrom].some((day) => day && day > from) ? null : totals(use, today);

export type Figure = {
  key: keyof Totals;
  label: string;
  value: string;
  tip: string;
  /** Null: nothing to compare with. `tip` holds both counts. */
  change: { way: "up" | "down" | "same"; words: string; tip: string } | null;
};

const whole = (n: number): string => n.toLocaleString("en-IN", { maximumFractionDigits: 0 });
/** An average keeps one digit under 10, so 1.4 people is not 1. */
const average = (n: number): string => n.toLocaleString("en-IN", { maximumFractionDigits: n < 10 ? 1 : 0 });

/** The three figures of the period, each with its count of the period before. */
export function figures(use: PeopleUse, range: UsageRange, today: string): Figure[] {
  const now = totals(use, today);
  const open = range.to === null || range.to >= today ? ". Today is not over" : "";
  const make = (key: keyof Totals, label: string, tip: string, show: (n: number) => string): Figure => {
    const was = now && use.before ? use.before[key] : null;
    const [a, b] = [now ? show(now[key]) : "Not known", was === null ? null : show(was)];
    return {
      key,
      label,
      tip,
      value: a,
      change:
        now === null || was === null || b === null
          ? null
          : {
              // The words decide, so "5.6, was 5.6" never shows an arrow.
              way: a === b ? "same" : now[key] > was ? "up" : "down",
              words: a === b ? "Same as before" : `was ${b}`,
              tip: `The ${range.days} days before: ${b}${open}`,
            },
    };
  };
  return [
    make("people", "People who used AI", "Different people who started AI", whole),
    make("perDay", "People per day", "The average of each day", average),
    make("calls", "AI calls", "By people and automatic", whole),
  ];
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

const PICTURES: Record<string, IconName> = {
  chat: "chat", "team-chats": "chat", whatsapp: "chat", projects: "projects", "custom-app": "apps", studio: "apps",
  crm: "crm", people: "team", email: "email", workflows: "workflows", calendar: "calendar", tasks: "tasks", notes: "notes",
  artifacts: "files", knowledge: "book", memory: "book", agents: "ai",
};

/** Decoration. The name stands beside it. */
export const moduleIcon = (key: string | null): IconName =>
  key !== null && Object.hasOwn(PICTURES, key) ? PICTURES[key] : "other";

/** "1 person", "4 people". */
export const peopleWords = (n: number): string => `${n.toLocaleString("en-IN")} ${n === 1 ? "person" : "people"}`;
