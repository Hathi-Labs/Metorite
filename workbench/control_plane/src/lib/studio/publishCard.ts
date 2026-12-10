/**
 * The publish card of a Studio app (`ai_studio.md` §6.3, the code-first flow).
 *
 * `studio_publish` shows one card before each publish. Its event carries `plan` with `kind: "publish"`:
 * what changed since the live version, in words (`acb_skills/studio_publish_card.py`, the Python twin that
 * BUILDS it). This module READS it, with no trust: a value of the wrong shape is dropped, a text loses its
 * « » marks, and a list is capped. A payload with no name of the app and no version gives no card here, so
 * the card shows its text (`context`), as a client of before does.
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

export interface PublishGroup { id: string; title: string; rows: PublishRow[]; more: number }

export interface PublishCard {
  app: string;
  version: number;
  /** The live version that this publish replaces. Null for the first publish. */
  replaces: number | null;
  groups: PublishGroup[];
  /** What changed since the version that the member approved and that did not go live. */
  since: string[];
  sinceMore: number;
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

function rowOf(raw: unknown): PublishRow | null {
  if (!isObject(raw) || !text(raw.text)) return null;
  return {
    text: text(raw.text),
    kind: pick(raw.kind, ["screen", "server", "shared"] as const),
    state: pick(raw.state, ["new", "changed", "removed"] as const),
    added: count(raw.added), removed: count(raw.removed),
  };
}

/** The rows of the server past this count show as "and N more". The server sends at most 30, or each line of "New access". */
const MAX_ROWS = 200;

function groupOf(raw: unknown): PublishGroup | null {
  if (!isObject(raw) || !Array.isArray(raw.rows) || !text(raw.title, 80)) return null;
  const all = raw.rows.map(rowOf).filter((r): r is PublishRow => r !== null);
  const rows = all.slice(0, MAX_ROWS);
  return { id: text(raw.id, 40), title: text(raw.title, 80), rows, more: count(raw.more) + (all.length - rows.length) };
}

/** The publish card of a `confirmation_requested` event, or undefined when it holds none that a card can draw. */
export function publishFromEvent(raw: unknown): PublishCard | undefined {
  if (!isObject(raw) || raw.kind !== "publish") return undefined;
  const app = text(raw.app, 120);
  const version = count(raw.version);
  // A group that cannot be read would hide a change. Then the card shows its text, which holds every change.
  const groups = Array.isArray(raw.groups) ? raw.groups.map(groupOf) : null;
  if (!app || version < 1 || groups === null || groups.some((g) => g === null)) return undefined;
  const since = Array.isArray(raw.since) ? raw.since.map((s) => text(s)).filter(Boolean) : [];
  return {
    app, version,
    replaces: count(raw.replaces) || null,
    groups: (groups as PublishGroup[]).filter((g) => g.rows.length > 0),
    since: since.slice(0, MAX_ROWS),
    sinceMore: count(raw.since_more) + Math.max(0, since.length - MAX_ROWS),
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

/** The size of the change of a row of code: "40 lines added, 12 removed". Empty when it has none. */
export function rowSize(r: PublishRow): string {
  if (r.kind === null || r.state === "removed") return "";
  if (r.added && r.removed) return `${lines(r.added)} added, ${r.removed} removed`;
  if (r.added) return `${lines(r.added)} added`;
  return r.removed ? `${lines(r.removed)} removed` : "";
}
