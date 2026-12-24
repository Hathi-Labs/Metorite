/**
 * A mock door for a custom screen, outside Metorite (`ai_studio.md` §6.5).
 *
 * The outside kit ships a copy of this file as `mock/door.ts`
 * (`scripts/build-studio-kit.mjs`). A coding agent uses it for a local preview and for the
 * unit tests of a screen. It answers from sample rows in memory. It sends no network call,
 * and it holds no token. On Metorite the real door answers, as the viewer.
 *
 *     import kit from "../kit.json";
 *     import samples from "../samples/visit.json";
 *     import { installMockDoor } from "../mock/door";
 *     installMockDoor({ visit: samples }, globalThis, kit);   // window.cc.door now answers from the rows
 *
 * The read grammar is the grammar of the real door: `object:<name>.list` and
 * `object:<name>.get` with `{id}`. Each other read gives no rows. A write has the args of the
 * real door, as the sample door of the Studio preview (`sampleRows.ts` `makeDraftDoor`) takes them:
 *
 *     run("object:visit.create", { data: { title: "New" } })
 *     run("object:visit.update", { id: "v1", data: { status: "Closed" } })   // a null clears a field
 *     run("object:visit.delete", { id: "v1" })
 *
 * A sensitive field (`sensitivity`): leave its key out of a row to see what a viewer with no right sees, or give it
 * the value "[restricted]". `samples/visit.json` holds both for `contact_phone`. A screen shows each one as hidden.
 *
 * A write changes the rows in memory only. The mock checks no field type, and the real door does. It checks
 * one shape (PR 4172 re-review P2-B): a text that is a whole date and time must carry seconds and an offset, as
 * the store takes a `datetime` field (`studio_fields._DATETIME_RE`). So the value of an
 * `<input type="datetime-local">` fails here as it fails live. Send the ISO text of the instant, with its offset.
 * The check reads the shape with a regex only, and parses no date.
 *
 * PR 4172 review P1-2: the mock follows the contract of the org that downloaded the kit. The kit route
 * stamps `kit.json` with `{"codeFirst": ...}`, and a preview passes it as the options. With `codeFirst`, a
 * write takes the shape of a bare row too, as the real door of a code-first org does (`writeBody.ts` beside
 * it, STU-CF-R3). Off, the default, a write takes only `{data}` or `{id, data}`, as the door of main does.
 * STU-MAPS MAPS-4 (task 6252): `kit.json` also holds `maps` and `mapsRoute`. With `maps` and `codeFirst`, the mock
 * puts `cc.maps` beside the door, and with `mapsRoute` too it holds `route` (`mapMock.ts`). With `mapsPlace` it
 * holds `place` (MAPS-3b, task 6452), with or without the routes. Else `cc.maps` is absent,
 * as in the frame of an organization with no maps.
 * This file imports only `./writeBody` and `./mapMock`, which the kit ships beside it. The kit copy is a byte copy of
 * this file, so it reads no kit file itself.
 * Fence: `mockDoor.test.ts` beside it.
 */

import { createMockMaps } from "./mapMock";
import { writeBody } from "./writeBody";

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

/** The contract of the org: the `kit.json` of the kit. Off by default, as the server reader fails closed. */
export interface MockDoorOptions {
  codeFirst?: boolean;
  /** Maps are on for the organization. It does nothing without `codeFirst`. */
  maps?: boolean;
  /** Road routes are on for the organization. It does nothing without `maps`. */
  mapsRoute?: boolean;
  /** Place search is on for the organization. It does nothing without `maps`. */
  mapsPlace?: boolean;
}

/** The `door` of `window.cc`, on sample rows. */
export interface MockDoor {
  read(source: MockSource): Promise<MockRow[]>;
  run(action: string, args?: Record<string, unknown>): Promise<MockResult>;
}

const VERB = /^object:([a-z][a-z0-9_]{0,47})\.([a-z]+)$/;

/** The words of a kept write and of a refusal: the words of the sample door of the Studio preview. */
export const MOCK_KEPT = "Kept in this preview only. Nothing is saved.";
export const MOCK_REFUSAL = "This is a sample. Nothing is saved.";
const GONE = "That record is gone.";

/** The shape of a `datetime` value that the store takes: `_DATETIME_RE` of `studio_fields.py`. */
const DATETIME_SHAPE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$/;
/** A text that is a whole date and time in any ISO form, such as `2026-12-10T14:30` of a datetime-local input. */
const LOOKS_DATETIME = /^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?(?:[Zz]|[+-][0-9]{2}:?[0-9]{2})?$/;

/** The refusal of the store for a date and time with no seconds or no offset, or null. The words of `studio_fields`. */
function datetimeRefusal(data: MockRow): string | null {
  for (const [key, value] of Object.entries(data)) {
    if (typeof value === "string" && LOOKS_DATETIME.test(value) && !DATETIME_SHAPE.test(value)) {
      return `Field \`${key}\` takes a date and time with an offset, as 1999-12-31T23:59:00+05:30.`;
    }
  }
  return null;
}

const isPlain = (v: unknown): v is MockRow => !!v && typeof v === "object" && !Array.isArray(v);

/** A copy of a row, so a screen that changes a row it read changes no sample. */
const copy = (row: MockRow): MockRow => JSON.parse(JSON.stringify(row)) as MockRow;

/** A door over `{object name: rows}`. Each door keeps its own copy of the rows. */
export function createMockDoor(samples: Record<string, readonly MockRow[]>, options: MockDoorOptions = {}): MockDoor {
  const codeFirst = options.codeFirst === true;
  const stores = new Map<string, { rows: MockRow[]; next: number }>();
  for (const [name, rows] of Object.entries(samples)) stores.set(name, { rows: rows.map(copy), next: rows.length + 1 });
  return {
    async read(source: MockSource): Promise<MockRow[]> {
      const m = VERB.exec(String(source?.action ?? ""));
      const rows = m ? stores.get(m[1])?.rows ?? [] : [];
      if (m?.[2] === "list") return rows.map(copy);
      if (m?.[2] === "get") return rows.filter((r) => r.id === source.args?.id).map(copy);
      return [];
    },
    async run(action: string, given?: Record<string, unknown>): Promise<MockResult> {
      const m = VERB.exec(String(action));
      let args: Record<string, unknown> | undefined;
      try {
        args = codeFirst ? writeBody(String(action), given) : given;
      } catch (err) {
        // STU-FILE Q6: a file never rides in a write. `writeBody` refuses it with the reason of the real door.
        return { ok: false, message: err instanceof Error ? err.message : String(err) };
      }
      const store = m ? stores.get(m[1]) : undefined;
      if (!m || !store || !["create", "update", "delete"].includes(m[2])) return { ok: false, message: MOCK_REFUSAL };
      if (m[2] === "delete") {
        const at = store.rows.findIndex((r) => r.id === args?.id);
        if (at < 0) return { ok: false, message: GONE };
        store.rows.splice(at, 1);
        return { ok: true, message: MOCK_KEPT };
      }
      const at = m[2] === "update" ? store.rows.findIndex((r) => r.id === args?.id) : -1;
      if (m[2] === "update" && at < 0) return { ok: false, message: GONE };
      const data = args?.data;
      if (!isPlain(data)) return { ok: false, message: "The write has no data." };
      const refused = datetimeRefusal(data);
      if (refused) return { ok: false, message: refused };
      let value: MockRow = copy(data);
      if (at >= 0) {
        // A patch joins the stored record, and a null clears the field.
        const { id: _id, ...rest } = store.rows[at];
        void _id;
        value = { ...rest, ...value };
      }
      for (const k of Object.keys(value)) if (value[k] === null || k === "id") delete value[k];
      if (at >= 0) store.rows[at] = { id: store.rows[at].id, ...value };
      else store.rows.push({ id: `s${store.next++}`, ...value });
      return { ok: true, message: MOCK_KEPT };
    },
  };
}

/**
 * Put a mock door on `window.cc` (or on *target*), and give it back. *options* is the `kit.json` of the kit, so a
 * preview calls `installMockDoor(rows, globalThis, kit)`. *target* is any object, so `globalThis` passes as it is.
 */
export function installMockDoor(
  samples: Record<string, readonly MockRow[]>,
  target: object = globalThis,
  options: MockDoorOptions = {},
): MockDoor {
  const door = createMockDoor(samples, options);
  const maps = options.codeFirst === true && options.maps === true;
  (target as { cc?: unknown }).cc = maps ? { door, maps: createMockMaps(options.mapsRoute === true, options.mapsPlace === true) } : { door };
  return door;
}
