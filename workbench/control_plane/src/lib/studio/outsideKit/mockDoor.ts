/**
 * A mock door for a custom screen, outside Metorite (`ai_studio.md` §6.5).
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
 * `object:<name>.get` with `{id}`. Each other read gives no rows. A write has the args of the
 * real door, as the sample door of the Studio preview (`sampleRows.ts` `makeDraftDoor`) takes them:
 *
 *     run("object:visit.create", { data: { title: "New" } })
 *     run("object:visit.update", { id: "v1", data: { status: "Closed" } })   // a null clears a field
 *     run("object:visit.delete", { id: "v1" })
 *
 * A write changes the rows in memory only. The mock checks no field type, and the real door does.
 *
 * `installMockDoor` also puts the reads of the screen SDK on `window.cc`, from the same rows:
 *
 *     await cc.me()                                     // the sample viewer, or `opts.viewer`
 *     await cc.data("visit").list({ limit: 10 })        // {rows, total, atLeast, next}
 *     await cc.data("visit").get("v1")                  // one row, or null
 *     await cc.records.deals.list()                     // {result: {rows}, truncated}, from `opts.records`
 *
 * The mock applies no `where` and no `order`. The real door does, as the viewer.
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

/** The words of a kept write and of a refusal: the words of the sample door of the Studio preview. */
export const MOCK_KEPT = "Kept in this preview only. Nothing is saved.";
export const MOCK_REFUSAL = "This is a sample. Nothing is saved.";
const GONE = "That record is gone.";

const isPlain = (v: unknown): v is MockRow => !!v && typeof v === "object" && !Array.isArray(v);

/** A copy of a row, so a screen that changes a row it read changes no sample. */
const copy = (row: MockRow): MockRow => JSON.parse(JSON.stringify(row)) as MockRow;

/** A door over `{object name: rows}`. Each door keeps its own copy of the rows. */
export function createMockDoor(samples: Record<string, readonly MockRow[]>): MockDoor {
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
    async run(action: string, args?: Record<string, unknown>): Promise<MockResult> {
      const m = VERB.exec(String(action));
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

/** The viewer of the mock: the answer of `cc.me()`. */
export interface MockViewer {
  name: string;
  email: string;
  role: string | null;
  org_name: string | null;
}

/** The sample viewer of `cc.me()`. */
export const MOCK_VIEWER: MockViewer = { name: "Sample viewer", email: "viewer@example.com", role: "employee", org_name: "Sample company" };

/** The kinds of `cc.records`, and whether each one has a `get`. */
const RECORD_KINDS: Record<string, boolean> = { deals: true, companies: true, contacts: true, tasks: true, calendar: false };

export interface MockSdkOptions {
  /** The answer of `cc.me()`. Default: {@link MOCK_VIEWER}. */
  viewer?: MockViewer;
  /** The rows of `cc.records`, by kind, such as `{deals: [...]}`. */
  records?: Record<string, readonly MockRow[]>;
}

/** The refusal of a cursor that the mock did not make. */
export const MOCK_CURSOR_REASON = "That cursor belongs to another list. Start the list again with no cursor.";

/** The opaque cursor of the mock: base64url of `{o}`, where `o` is the offset of the next page. */
function mockCursor(offset: number): string {
  return btoa(JSON.stringify({ o: offset })).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** The offset of *cursor*. A cursor that the mock did not make throws, as the real door refuses it. */
function mockOffset(cursor: unknown): number {
  if (cursor === undefined || cursor === null) return 0;
  let parsed: unknown;
  try {
    if (typeof cursor !== "string" || cursor.length > 200) throw new Error();
    parsed = JSON.parse(atob(cursor.replace(/-/g, "+").replace(/_/g, "/")));
  } catch {
    throw new Error(MOCK_CURSOR_REASON);
  }
  const o = (parsed as { o?: unknown } | null)?.o;
  if (typeof o !== "number" || !Number.isInteger(o) || o < 0) throw new Error(MOCK_CURSOR_REASON);
  return o;
}

/** A page of `cc.data(o).list`. The cursor of the mock is opaque, as the real one. */
function mockPage(rows: readonly MockRow[], query: Record<string, unknown> | undefined) {
  const limit = Math.min(typeof query?.limit === "number" && query.limit >= 1 ? Math.floor(query.limit) : 25, 100);
  const offset = mockOffset(query?.cursor);
  const page = rows.slice(offset, offset + limit).map(copy);
  const end = offset + page.length;
  return { rows: page, total: rows.length, atLeast: null, next: end < rows.length ? mockCursor(end) : null };
}

/** The most rows of one page of a `cc.records` list, as the real door gives. */
export const MOCK_RECORDS_PAGE = 50;

/** The refusal of a page size or a page that is not a whole number of 1 or more. */
export const MOCK_PAGE_REASON = "Send page and page_size as whole numbers of 1 or more.";

/** A whole number of 1 or more from *value*, as the door reads it, or *fallback* when it is absent. */
function wholeArg(value: unknown, fallback: number): number {
  if (value === undefined || value === null) return fallback;
  const n = typeof value === "number" ? value : typeof value === "string" && /^[0-9]{1,9}$/.test(value) ? Number(value) : NaN;
  if (!Number.isInteger(n) || n < 1) throw new Error(MOCK_PAGE_REASON);
  return n;
}

/**
 * One page of a `cc.records` list: `{rows, total}`, as the list of the app. The page size is at most
 * {@link MOCK_RECORDS_PAGE}, and `page` counts in that size. `truncated` is true when the mock lowered
 * the page size and the page is full. The calendar has no page: it cuts its rows to 50.
 */
function mockRecordsPage(kind: string, rows: MockRow[], args: Record<string, unknown> | undefined) {
  if (kind === "calendar") {
    const cut = rows.length > MOCK_RECORDS_PAGE;
    return { result: { rows: rows.slice(0, MOCK_RECORDS_PAGE) }, truncated: cut };
  }
  const asked = wholeArg(args?.page_size, MOCK_RECORDS_PAGE);
  const size = Math.min(asked, MOCK_RECORDS_PAGE);
  const page = wholeArg(args?.page, 1);
  const out = rows.slice((page - 1) * size, page * size);
  return { result: { rows: out, total: rows.length }, truncated: asked > size && out.length === size };
}

/** The reads of the screen SDK over the rows of *door* and *opts*. */
function mockSdk(door: MockDoor, opts: MockSdkOptions) {
  const records: Record<string, unknown> = {};
  for (const [kind, withGet] of Object.entries(RECORD_KINDS)) {
    const rows = () => (opts.records?.[kind] ?? []).map(copy);
    records[kind] = {
      list: async (args?: Record<string, unknown>) => mockRecordsPage(kind, rows(), args),
      ...(withGet ? {
        get: async (id: string) => {
          const found = rows().find((r) => r.id === id);
          if (!found) throw new Error(GONE);
          return { result: found, truncated: false };
        },
      } : {}),
    };
  }
  return {
    me: async (): Promise<MockViewer> => ({ ...(opts.viewer ?? MOCK_VIEWER) }),
    data: (object: string) => ({
      list: async (query?: Record<string, unknown>) =>
        mockPage(await door.read({ action: `object:${object}.list` }), query),
      get: async (id: string) => (await door.read({ action: `object:${object}.get`, args: { id } }))[0] ?? null,
    }),
    records,
  };
}

/** Put a mock door and the reads of the screen SDK on `window.cc` (or on *target*), and give the door back. */
export function installMockDoor(
  samples: Record<string, readonly MockRow[]>,
  target: { cc?: unknown } = globalThis as { cc?: unknown },
  opts: MockSdkOptions = {},
): MockDoor {
  const door = createMockDoor(samples);
  target.cc = { door, ...mockSdk(door, opts) };
  return door;
}
