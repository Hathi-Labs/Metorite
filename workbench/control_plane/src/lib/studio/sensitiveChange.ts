/**
 * What a version opens and closes, in words, for a box that asks the owner first (`ai_studio.md` §6.9):
 * the Publish box of a prepared version (STU-MCP S3d) and the Restore box of a backup (S3f, task 6864).
 *
 * The server gives `sync.revealed`, `sync.lowered`, `sync.chat_readers`, `sync.exported`, `sync.copied`, `sync.copy_blocked` (BRAIN-9e), `sync.sent` (BRAIN-10g), `closed_objects` and `labels`. A field and a role keep the
 * name that the server wrote, so no label hides them. A table shows its label.
 * Pure of React. Fence: `dataBackups.test.ts` and `preparedVersion.test.ts`.
 */
import { cleanName, NO_ROLE_LOSES } from "./manifestDiff";
import { openedLines } from "./publish";

export interface SensitiveChange {
  /** Each role, or set of roles, that reads a sensitive field, each level that goes down, and each field that
   * other apps can read or keep a copy of (BRAIN-9f), or whose text goes to an outside AI service (BRAIN-10g). */
  opens: string[];
  /** The open tables that take roles: a person with no role loses the records. */
  closes: string[];
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

/** The words of the page for a table. Two tables can share a label, so each of them then shows its name too. */
export function tableNamer(raw: unknown): (table: string) => string {
  const labels = isObject(raw) ? raw : {};
  const labelOf = (table: string): string => cleanName(labels[table]) || table;
  const same = (label: string): number =>
    Object.keys(labels).filter((t) => labelOf(t).trim().toLowerCase() === label.trim().toLowerCase()).length;
  return (table) => (same(labelOf(table)) > 1 ? `${labelOf(table)} (${table})` : labelOf(table));
}

/** `ahead`: nothing changed yet. `done`: the change is live. */
export function opensAndCloses(raw: Record<string, unknown>, when: "ahead" | "done"): SensitiveChange {
  const named = tableNamer(raw.labels);
  const sync = isObject(raw.sync) ? raw.sync : {};
  const labelled = (v: unknown): unknown[] =>
    list(v).map((r) => (Array.isArray(r) && typeof r[0] === "string" ? [named(r[0]), ...r.slice(1)] : r));
  // No role reads these alone, so no line above names them.
  const both = list(raw.more_roles).filter((r): r is [string, string] => Array.isArray(r) && r.length === 2 && r.every((x) => typeof x === "string"))
    .map(([table, key]) => (when === "ahead" ? `A member with more than one role will read the field «${key}» in «${named(table)}».`
      : `A member with more than one role reads the field «${key}» in «${named(table)}» now.`));
  return {
    opens: [...(when === "ahead" ? openedLines(sync, named)
      : [...openedLines({ revealed: labelled(sync.revealed), lowered: labelled(sync.lowered), chat_readers: labelled(sync.chat_readers) }),
        // BRAIN-9f. These say what other apps can do, and not "now": the flag or an install can still hold them.
        ...openedLines({ exported: sync.exported, copied: sync.copied, copy_blocked: sync.copy_blocked, sent: sync.sent }, named)]), ...both],
    closes: list(raw.closed_objects).filter((t): t is string => typeof t === "string" && t.trim() !== "")
      .map((t) => `«${named(t)}» ${when === "ahead" ? "closes" : "closed"}: ${NO_ROLE_LOSES}.`),
  };
}
