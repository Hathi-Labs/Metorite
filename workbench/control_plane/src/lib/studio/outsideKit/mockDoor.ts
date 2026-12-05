/**
 * A mock door for a custom screen, outside Metorite (ONE-6, `ai_studio.md` §6.5).
 *
 * The outside kit ships a copy of this file as `mock/door.ts`
 * (`scripts/build-studio-kit.mjs`). A coding agent uses it for a local preview and for the
 * unit tests of a screen. It answers from sample rows in memory. It sends no network call,
 * and it holds no token. On Metorite the real door answers, as the viewer.
 *
 *     import samples from "../samples/visit.json";
 *     import { installMockDoor } from "../mock/door";
 *     installMockDoor({ visit: samples });   // window.cc.door now answers from the rows
 *
 * The read grammar is the grammar of the real door: `object:<name>.list` and
 * `object:<name>.get` with `{id}`. Each other read gives no rows. A write
 * (`object:<name>.create`, `.update`, `.delete`) changes the rows in memory only.
 *
 * This file imports nothing, so the copy in the kit runs alone.
 * Fence: `mockDoor.test.ts` beside it.
 */

export type MockRow = Record<string, unknown>;

/** What a screen reads: a named action and its arguments. */
export interface MockSource {
  action: string;
  args?: Record<string, unknown>;
}

/** What a write returns. */
export interface MockResult {
  ok: boolean;
  message?: string;
  data?: unknown;
}

/** The `door` of `window.cc`, on sample rows. */
export interface MockDoor {
  read(source: MockSource): Promise<MockRow[]>;
  run(action: string, args?: Record<string, unknown>): Promise<MockResult>;
}

const VERB = /^object:([a-z][a-z0-9_]{0,47})\.([a-z]+)$/;

/** A copy of a row, so a screen that changes a row it read changes no sample. */
const copy = (row: MockRow): MockRow => JSON.parse(JSON.stringify(row)) as MockRow;

/** A door over `{object name: rows}`. Each door keeps its own copy of the rows. */
export function createMockDoor(samples: Record<string, readonly MockRow[]>): MockDoor {
  const store = new Map<string, MockRow[]>();
  for (const [name, rows] of Object.entries(samples)) store.set(name, rows.map(copy));
  let next = 1;
  return {
    async read(source: MockSource): Promise<MockRow[]> {
      const m = VERB.exec(String(source?.action ?? ""));
      const rows = m ? store.get(m[1]) ?? [] : [];
      if (m?.[2] === "list") return rows.map(copy);
      if (m?.[2] === "get") return rows.filter((r) => r.id === source.args?.id).map(copy);
      return [];
    },
    async run(action: string, args: Record<string, unknown> = {}): Promise<MockResult> {
      const m = VERB.exec(String(action));
      if (!m) return { ok: false, message: "The mock door knows no such action." };
      const rows = store.get(m[1]) ?? [];
      store.set(m[1], rows);
      const at = rows.findIndex((r) => r.id === args.id);
      if (m[2] === "create") {
        const row = { ...copy(args), id: args.id ?? `mock-${next++}` };
        rows.push(row);
        return { ok: true, data: copy(row) };
      }
      if (m[2] === "update" && at >= 0) {
        rows[at] = { ...rows[at], ...copy(args) };
        return { ok: true, data: copy(rows[at]) };
      }
      if (m[2] === "delete" && at >= 0) {
        rows.splice(at, 1);
        return { ok: true };
      }
      return { ok: false, message: "The mock door found no such record." };
    },
  };
}

/** Put a mock door on `window.cc` (or on *target*), and give it back. */
export function installMockDoor(
  samples: Record<string, readonly MockRow[]>,
  target: { cc?: unknown } = globalThis as { cc?: unknown },
): MockDoor {
  const door = createMockDoor(samples);
  target.cc = { door };
  return door;
}
