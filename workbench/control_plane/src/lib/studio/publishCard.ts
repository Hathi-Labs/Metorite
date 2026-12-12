/**
 * The publish card of a Studio app (`ai_studio.md` §6.3, the code-first flow).
 *
 * `studio_publish` shows one card before each publish. Its event carries `plan` with `kind: "publish"`:
 * what changed since the live version, in words (`acb_skills/studio_publish_card.py`, the Python twin that
 * BUILDS it). This module READS it, with no trust: a value of the wrong shape is dropped, a text loses its
 * « » marks, and NO row is cut or dropped: a payload with a row or a list past the caps of the server gives
 * no card here, and so does one with no name of the app. Then the card shows its text (`context`), as a
 * client of before does. The server sends each row whole, and a long one goes on in the next row.
 *
 * Pure of React. Fence: `publishCard.test.ts` and `StudioPublishBody.test.tsx`.
 */

/** One row of a group. A row of code also says what it is and how many lines changed. */
export interface PublishRow {
  text: string;
  kind: "screen" | "server" | "shared" | null;
  state: "new" | "changed" | "removed" | null;
  added: number;
  removed: number;
}

export interface PublishGroup { id: string; title: string; rows: PublishRow[] }

export interface PublishCard {
  app: string;
  version: number;
  /** The live version that this publish replaces. Null for the first publish. */
  replaces: number | null;
  groups: PublishGroup[];
  /** What changed since the version that the member approved and that did not go live. */
  since: string[];
  notes: string;
  /** What the publish does, in one or two sentences. */
  effect: string;
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** A text with no « » mark and no break, cut at `max`. */
function text(v: unknown, max = 240): string {
  if (typeof v !== "string") return "";
  const one = v.replace(/[«»]/g, "").replace(/\s+/g, " ").trim();
  return one.length > max ? `${one.slice(0, max - 1)}…` : one;
}

const count = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.min(Math.floor(v), 999_999) : 0);
const pick = <T extends string>(v: unknown, of: readonly T[]): T | null => of.find((x) => x === v) ?? null;

/**
 * The most UTF-16 units of a row. The server sends at most 220 characters (`MAX_ROW_CHARS`), and an emoji is ONE
 * character there and TWO units here. So a row of 220 emoji is 440 units, and a longer row is not the server's own.
 */
const MAX_ROW = 480;

function rowOf(raw: unknown): PublishRow | null {
  if (!isObject(raw) || !text(raw.text) || text(raw.text, 100_000).length > MAX_ROW) return null;
  return {
    text: text(raw.text, MAX_ROW),
    kind: pick(raw.kind, ["screen", "server", "shared"] as const),
    state: pick(raw.state, ["new", "changed", "removed"] as const),
    added: count(raw.added), removed: count(raw.removed),
  };
}

/** The most rows of a list. The whole payload of the server holds at most 40,000 characters, so no list of its own is longer. */
const MAX_ROWS = 4_000;

/** A group with a row that cannot be read is null, and then the whole card is its text. So no row is lost in silence. */
function groupOf(raw: unknown): PublishGroup | null {
  if (!isObject(raw) || !Array.isArray(raw.rows) || raw.rows.length > MAX_ROWS || !text(raw.title, 80)) return null;
  const rows = raw.rows.map(rowOf);
  if (rows.some((r) => r === null)) return null;
  return { id: text(raw.id, 40), title: text(raw.title, 80), rows: rows as PublishRow[] };
}

/** The publish card of a `confirmation_requested` event, or undefined when it holds none that a card can draw. */
export function publishFromEvent(raw: unknown): PublishCard | undefined {
  if (!isObject(raw) || raw.kind !== "publish") return undefined;
  const app = text(raw.app, 120);
  const version = count(raw.version);
  // A group that cannot be read would hide a change. Then the card shows its text, which holds every change.
  const groups = Array.isArray(raw.groups) ? raw.groups.map(groupOf) : null;
  if (!app || version < 1 || groups === null || groups.some((g) => g === null)) return undefined;
  const since = raw.since === undefined ? [] : Array.isArray(raw.since) && raw.since.length <= MAX_ROWS ? raw.since.map((s) => text(s, 100_000)) : null;
  if (since === null || since.some((s) => !s || s.length > MAX_ROW)) return undefined;
  return {
    app, version,
    replaces: count(raw.replaces) || null,
    groups: (groups as PublishGroup[]).filter((g) => g.rows.length > 0),
    since,
    notes: text(raw.notes, 2_000),
    effect: text(raw.effect, 400),
  };
}

const lines = (n: number): string => `${n} ${n === 1 ? "line" : "lines"}`;

/** What a row of code is, beside its name: "new screen", "runs on the server". Empty for a screen that changed. */
export function rowNote(r: PublishRow): string {
  const noun = r.kind === "server" ? "runs on the server" : r.kind === "shared" ? "shared code" : r.kind === "screen" ? "screen" : "";
  if (!noun) return "";
  if (r.state === "new") return r.kind === "screen" ? "new screen" : `new, ${noun}`;
  if (r.state === "removed") return r.kind === "screen" ? "screen removed" : `removed, ${noun}`;
  return r.kind === "screen" ? "" : noun;
}

/** The size of the change of a row of code: "40 lines added, 12 removed". A file whose lines only moved says "changed". */
export function rowSize(r: PublishRow): string {
  if (r.kind === null || r.state === "removed") return "";
  if (r.added && r.removed) return `${lines(r.added)} added, ${r.removed} removed`;
  if (r.added) return `${lines(r.added)} added`;
  if (r.removed) return `${lines(r.removed)} removed`;
  return r.state === "changed" ? "changed" : "";
}
