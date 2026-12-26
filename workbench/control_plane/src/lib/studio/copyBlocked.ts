/**
 * BRAIN-9e. The words for a copy mark of `exports` that gives no copy (`ai_studio.md`, row BRAIN-9e).
 * The publish box, the box of a prepared version, the restore box and the install screens say them.
 * Pure of React, and it imports no install module, so each of those modules can import it.
 * Fence: `copyBlocked.test.ts`.
 */
import { cleanName } from "./manifestDiff";

const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

/** BRAIN-9e. Why a copy mark gives no copy, one line for each record type and cause. The server applies the rule of
 * the door (`CopyTerms.blocks`). A field keeps the name that the server wrote. A row of another shape gives no line. */
export function copyBlockedLines(raw: unknown, named: (table: string) => string = (t) => t): string[] {
  const rows = (Array.isArray(raw) ? raw : []).map(strings).filter((r) => r.length === 4 && (r[2] === "older" || r[2] === "level"));
  return [...new Set(rows.map(([table]) => table))].flatMap((table) => {
    const mine = rows.filter(([t]) => t === table);
    // A field with a level stops the copy in each version, so the other cause has no use then.
    const fixed = mine.some(([, , cause]) => cause === "level");
    const keys = mine.filter(([, , cause]) => (cause === "level") === fixed).map(([, key]) => `«${cleanName(key)}»`).join(", ");
    const start = mine.some(([, , , effect]) => effect === "stops") ? `New copies of the records in «${cleanName(named(table))}» stop`
      : `Other apps cannot keep a copy of the records in «${cleanName(named(table))}»${fixed ? "" : " yet"}`;
    return [`${start}, because ${fixed ? `this app now protects ${keys}` : `an older version also gave ${keys}`}.`];
  });
}
