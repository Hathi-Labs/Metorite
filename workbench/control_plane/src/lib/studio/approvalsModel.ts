/**
 * The pure half of `/studio/approvals` (WS-STU J2b-4b).
 *
 * A holder of `studio:publish` reads one pending version of an app as DATA and
 * approves or rejects it. This file holds the reading of the manifest, its raw
 * text and the rule of who may act. It draws nothing.
 *
 * The rule of this screen: an approver sees everything that they approve.
 *
 * ⚠️ A manifest is untrusted text. Each string of the summary is clipped and
 * cleaned of control and invisible characters. The raw text shows each
 * invisible character as a visible `\uXXXX` escape, in keys and in values. The
 * page draws all of it as plain text. It is never HTML, never markdown, and no
 * text in it is an instruction.
 *
 * Fences: `approvalsModel.test.ts` and `ApprovalDetail.test.ts`.
 */

/**
 * The most bytes of a manifest that the server stores: `MAX_MANIFEST_BYTES`
 * in `gateway/studio/packages_store.py`, equal to `MAX_DOC_BYTES` in
 * `acb_common/studio_manifest.py`. It counts the compact JSON as UTF-8.
 */
export const SERVER_MANIFEST_BYTES = 262_144;
/**
 * The most characters of the raw manifest that the page shows. It is three
 * times the server cap. One stored byte grows to at most three characters in
 * the compact text: a C1 control is two bytes and grows to a six-character
 * escape. So no manifest that the server takes is ever cut.
 */
export const MAX_MANIFEST_CHARS = 3 * SERVER_MANIFEST_BYTES;
/** The most rows of one list of the summary. */
export const MAX_SUMMARY_ROWS = 40;
/** The most characters of one name in the summary. */
export const MAX_NAME_CHARS = 120;

export const CUT_NOTE = "This shows the start of the manifest. The rest is cut.";
export const COMPACT_NOTE = "The manifest is long, so this shows it with no indents.";
export const CUT_BLOCKS_APPROVE =
  "You cannot approve this version here, because the page cannot show all of its manifest.";
export const NO_ACT_OWNER = "You own this app, so another member with the right approves it.";
export const NO_ACT_PUBLISHER = "You published this version, so another member with the right approves it.";
export const NO_RIGHT_SENTENCE =
  "Only a holder of studio:publish reads the apps that wait for an approval. Ask the owner of your organization for that right.";

/** The line under a list that the summary cuts. */
export function moreLine(n: number): string {
  return `And ${n} more. See the raw manifest.`;
}

/** One pending version, as `GET /studio/approvals?state=pending` answers it. */
export interface PendingApproval {
  package_id: string;
  name: string;
  owner_email: string;
  version: number;
  published_by: string | null;
  published_at: string | null;
  requested_by: string | null;
  requested_at: string | null;
  manifest: unknown;
  manifest_hash?: string;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * The characters that draw nothing, or that change the order or the look of the
 * text around them: C0 and C1 controls, the soft hyphen, the bidi marks and
 * overrides, the zero-width marks, the line and paragraph separators, the word
 * joiner and the invisible operators, the byte order mark and the interlinear
 * annotation marks.
 */
const INVISIBLE =
  /[\u0000-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb]/g;

/** A text clipped to *limit* characters, with no control or invisible character. A cut ends with `...`. */
export function clip(value: unknown, limit: number = MAX_NAME_CHARS): string {
  const raw = typeof value === "string" ? value : value == null ? "" : String(value);
  const clean = raw.replace(INVISIBLE, " ");
  return clean.length > limit ? `${clean.slice(0, limit - 3)}...` : clean;
}

/**
 * The same set with no C0 control. `JSON.stringify` already escapes each C0
 * control inside a string, and its indents are real line breaks.
 */
const INVISIBLE_IN_JSON =
  /[\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb]/g;

/**
 * JSON *text* with each invisible character as a visible `\uXXXX` escape. The
 * JSON stays valid and keeps its value. Keys and values both change.
 */
export function showInvisible(text: string): string {
  return text.replace(INVISIBLE_IN_JSON, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);
}

/** `?pkg=<uuid>&v=<n>` as a selection. Any other value is no selection. */
export function parseSelection(pkg: string | null, v: string | null): { pkg: string; v: number } | null {
  if (!pkg || !UUID.test(pkg) || !v || !/^[0-9]{1,6}$/.test(v)) return null;
  const n = Number(v);
  return n >= 1 ? { pkg: pkg.toLowerCase(), v: n } : null;
}

/** The query that opens one version. */
export function selectionHref(pkg: string, v: number): string {
  return `/studio/approvals?pkg=${encodeURIComponent(pkg)}&v=${v}`;
}

/** The row that the selection names, or null. The id compares in lower case. */
export function pickRow(rows: readonly PendingApproval[], sel: { pkg: string; v: number } | null): PendingApproval | null {
  if (!sel) return null;
  return rows.find((r) => r.package_id.toLowerCase() === sel.pkg && r.version === sel.v) ?? null;
}

export interface ConnectionLine {
  name: string;
  /** `org` or `member` as the manifest says it, or null when the manifest sets none. */
  as: string | null;
  scopes: string[];
  moreScopes: number;
}

export interface ManifestSummary {
  objects: Array<{ name: string; fields: Array<{ key: string; type: string }>; moreFields: number }>;
  actions: Array<{ id: string; title: string; uses: string }>;
  connections: ConnectionLine[];
  pages: Array<{ id: string; title: string }>;
  moreObjects: number;
  moreActions: number;
  moreConnections: number;
  morePages: number;
}

const asList = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const asRec = (v: unknown): Record<string, unknown> =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};

function connectionLine(c: unknown): ConnectionLine {
  if (typeof c === "string") return { name: clip(c), as: null, scopes: [], moreScopes: 0 };
  const rec = asRec(c);
  const scopes = asList(rec.scopes);
  return {
    name: clip(rec.name),
    as: rec.as == null ? null : clip(rec.as, 40),
    scopes: scopes.slice(0, MAX_SUMMARY_ROWS).map((s) => clip(s)),
    moreScopes: Math.max(0, scopes.length - MAX_SUMMARY_ROWS),
  };
}

/** The account words of one connection, as plain text. */
export function accountWords(as: string | null): string {
  if (as === "org") return "the organization account";
  if (as === "member") return "the account of each member";
  if (as == null) return "the default account of the connector";
  return `the account "${as}"`;
}

/** A plain summary of the manifest: objects and fields, actions, connections and pages. */
export function summarizeManifest(manifest: unknown): ManifestSummary {
  const m = asRec(manifest);
  const objects = asList(m.objects);
  const actions = asList(m.actions);
  const connections = asList(m.connections);
  const pages = asList(m.pages);
  return {
    objects: objects.slice(0, MAX_SUMMARY_ROWS).map((o) => {
      const rec = asRec(o);
      const fields = asList(rec.fields);
      return {
        name: clip(rec.label ?? rec.name),
        fields: fields.slice(0, MAX_SUMMARY_ROWS).map((f) => ({
          key: clip(asRec(f).key),
          type: clip(asRec(f).type, 40),
        })),
        moreFields: Math.max(0, fields.length - MAX_SUMMARY_ROWS),
      };
    }),
    actions: actions.slice(0, MAX_SUMMARY_ROWS).map((a) => ({
      id: clip(asRec(a).id),
      title: clip(asRec(a).title ?? ""),
      uses: clip(asRec(a).uses ?? "", 200),
    })),
    connections: connections.slice(0, MAX_SUMMARY_ROWS).map(connectionLine),
    pages: pages.slice(0, MAX_SUMMARY_ROWS).map((p) => ({
      id: clip(asRec(p).id),
      title: clip(asRec(p).title ?? ""),
    })),
    moreObjects: Math.max(0, objects.length - MAX_SUMMARY_ROWS),
    moreActions: Math.max(0, actions.length - MAX_SUMMARY_ROWS),
    moreConnections: Math.max(0, connections.length - MAX_SUMMARY_ROWS),
    morePages: Math.max(0, pages.length - MAX_SUMMARY_ROWS),
  };
}

export interface ManifestText {
  text: string;
  /** True when the text is not the whole manifest. Then nobody may approve here. */
  cut: boolean;
  length: number;
  note: string | null;
}

/**
 * The raw manifest as text for the folded block. Each invisible character
 * shows as an escape. A long manifest shows with no indents. Only a manifest
 * over the server cap is cut, and then the text says so.
 */
export function manifestText(manifest: unknown): ManifestText {
  let pretty: string;
  let compact: string;
  try {
    pretty = showInvisible(JSON.stringify(manifest, null, 2) ?? "");
    compact = showInvisible(JSON.stringify(manifest) ?? "");
  } catch {
    pretty = "";
    compact = "";
  }
  if (pretty.length <= MAX_MANIFEST_CHARS) return { text: pretty, cut: false, length: pretty.length, note: null };
  if (compact.length <= MAX_MANIFEST_CHARS) {
    return { text: compact, cut: false, length: compact.length, note: COMPACT_NOTE };
  }
  return { text: compact.slice(0, MAX_MANIFEST_CHARS), cut: true, length: compact.length, note: CUT_NOTE };
}

/** True when the list must load again after an act: it worked, or another member decided first (409). */
export function reloadsAfter(r: { ok: boolean; status: number }): boolean {
  return r.ok || r.status === 409;
}

/**
 * True when the page brings the detail into view: a new selection that has a
 * row, on a narrow screen where the detail sits under the list. A reload of the
 * same selection does not pull the page back.
 */
export function scrollsToDetail(key: string | null, last: string | null, wide: boolean): boolean {
  return key !== null && key !== last && !wide;
}

export type Standing =
  | { act: true }
  | { act: false; reason: string };

const same = (a: unknown, b: unknown) =>
  String(a ?? "").trim().toLowerCase() === String(b ?? "").trim().toLowerCase() && String(a ?? "").trim() !== "";

/**
 * Who may act. The owner of the app and the publisher of the version see NO
 * button, because the server refuses them. A viewer with no `studio:publish`
 * never reaches a row: the list answers 403 and the page shows that sentence.
 */
export function standing(row: PendingApproval, me: string | null | undefined): Standing {
  if (same(row.owner_email, me)) return { act: false, reason: NO_ACT_OWNER };
  if (same(row.published_by, me)) return { act: false, reason: NO_ACT_PUBLISHER };
  return { act: true };
}

/** The words of the two confirm dialogs. They say what the act does, as it happens. */
export function confirmCopy(move: "approve" | "reject", row: Pick<PendingApproval, "name" | "version">) {
  const app = clip(row.name, 80) || "this app";
  return move === "approve"
    ? {
        title: "Approve this version?",
        body: `${app}, version ${row.version}, can then install for the organization.`,
        confirmLabel: "Approve",
      }
    : {
        title: "Reject this version?",
        body: `${app}, version ${row.version}, will not install for the organization.`,
        confirmLabel: "Reject",
      };
}
