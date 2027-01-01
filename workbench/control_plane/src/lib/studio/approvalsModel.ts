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
 * invisible character as a visible `\uXXXX` escape, in keys and in values. A
 * Unicode property decides which character is invisible, over code points, so
 * no hand list can miss a plane. The page draws all of it as plain text. It is never HTML, never markdown, and no
 * text in it is an instruction.
 *
 * Fences: `approvalsModel.test.ts` and `ApprovalDetail.test.ts`.
 */

/**
 * The most bytes of a manifest that the server stores: `MAX_MANIFEST_BYTES`
 * in `gateway/studio/packages_store.py`, equal to `MAX_DOC_BYTES` in
 * `acb_common/studio_manifest.py`. It counts the compact JSON as UTF-8.
 */
export const SERVER_MANIFEST_BYTES = 1_048_576;
/**
 * The worst growth of one stored byte in the compact text of the page. U+007F
 * is one byte as UTF-8, and the page shows it as a six-character escape. A C1
 * control grows 2 to 6, a BMP mark 3 to 6, and an astral mark 4 to 12. The
 * server escapes each C0 control itself, so that one does not grow. The
 * server writes `", "` and `": "`, and the page writes no space, so the
 * structure only shrinks.
 */
export const WORST_GROWTH = 6;
/**
 * The most characters of the raw manifest that the page shows. With
 * `WORST_GROWTH` no manifest that the server takes is ever cut. A cut can
 * still happen for a manifest that the server never checked, and then
 * Approve turns off.
 */
export const MAX_MANIFEST_CHARS = WORST_GROWTH * SERVER_MANIFEST_BYTES;
/** The most rows of one list of the summary. */
export const MAX_SUMMARY_ROWS = 40;
/** The most characters of one name in the summary. */
export const MAX_NAME_CHARS = 120;

export const CUT_NOTE = "This shows the start of the manifest. The rest is cut.";
export const COMPACT_NOTE = "The manifest is long, so this shows it with no indents.";
export const CUT_BLOCKS_APPROVE =
  "You cannot approve this version here, because the page cannot show all of its manifest.";
export const SHAPE_BLOCKS_APPROVE =
  "You cannot approve this version here, because its manifest is missing or is not an object.";
export const NUMBER_BLOCKS_APPROVE =
  "You cannot approve this version here, because its manifest holds a number that the page cannot show exactly.";
/** The end of a summary text that `clip` cut. */
export const CLIP_MARK = "... (cut. See the raw manifest.)";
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
  /** The organization accounts that this version reads with (CONN-2). Absent while the server switch is off. */
  accounts?: AccountNeed[];
  /** True for a version that is approved, and only its account waits (CONN-2). */
  account_only?: boolean;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * The classes that draw nothing, or that change the order or the look of the
 * text around them. Each one is a Unicode property, read over code points
 * with the `u` flag: Default_Ignorable_Code_Point, Cc, Cf, Cs, Co, Cn, Zl, Zp
 * and Zs. U+2800 (the blank braille cell) and U+FFFC (the object mark) draw
 * as a blank too. U+0020 is the one space that stays.
 *
 * The pattern is a string, because the TypeScript target (ES2017) refuses a
 * `u` literal with `\p`. Every browser that the app serves reads it.
 */
export const INVISIBLE_SOURCE =
  "[\\p{Default_Ignorable_Code_Point}\\p{Cc}\\p{Cf}\\p{Cs}\\p{Co}\\p{Cn}\\p{Zl}\\p{Zp}\\p{Zs}\\u2800\\uFFFC]";
const invisible = () => new RegExp(INVISIBLE_SOURCE, "gu");

/** True when the code point *c* is one that the page must not draw as it is. */
export function isInvisible(c: string): boolean {
  return c !== " " && new RegExp(`^${INVISIBLE_SOURCE}$`, "u").test(c);
}

/** *value* as text, with each invisible code point as a space. */
function clean(value: unknown): string {
  const raw = typeof value === "string" ? value : value == null ? "" : String(value);
  return raw.replace(invisible(), (c) => (c === " " ? c : " "));
}

/** A text clipped to *limit* code points, with no control or invisible character. A cut ends with *mark*. */
export function clip(value: unknown, limit: number = MAX_NAME_CHARS, mark: string = "..."): string {
  const points = Array.from(clean(value));
  return points.length > limit ? `${points.slice(0, Math.max(0, limit - 3)).join("")}${mark}` : points.join("");
}

/** A text of the summary. A cut says so and points at the raw manifest. */
export function clipSummary(value: unknown, limit: number = MAX_NAME_CHARS): string {
  return clip(value, limit, CLIP_MARK);
}

/** One UTF-16 unit as a `\uXXXX` escape. */
const esc = (unit: number) => `\\u${unit.toString(16).padStart(4, "0")}`;

/**
 * JSON *text* with each invisible code point as a visible escape. An astral
 * code point becomes its two escaped surrogates, so the JSON stays valid and
 * keeps its value. Keys and values both change. The space and the line break
 * stay, because they are the indents of `JSON.stringify`. It escapes each C0
 * control inside a string itself.
 */
export function showInvisible(text: string): string {
  return text.replace(invisible(), (c) => {
    if (c === " " || c === "\n") return c;
    let out = "";
    for (let i = 0; i < c.length; i++) out += esc(c.charCodeAt(i));
    return out;
  });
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
  if (typeof c === "string") return { name: clipSummary(c), as: null, scopes: [], moreScopes: 0 };
  const rec = asRec(c);
  const scopes = asList(rec.scopes);
  return {
    name: clipSummary(rec.name),
    as: rec.as == null ? null : clipSummary(rec.as, 40),
    scopes: scopes.slice(0, MAX_SUMMARY_ROWS).map((s) => clipSummary(s)),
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
        name: clipSummary(rec.label ?? rec.name),
        fields: fields.slice(0, MAX_SUMMARY_ROWS).map((f) => ({
          key: clipSummary(asRec(f).key),
          type: clipSummary(asRec(f).type, 40),
        })),
        moreFields: Math.max(0, fields.length - MAX_SUMMARY_ROWS),
      };
    }),
    actions: actions.slice(0, MAX_SUMMARY_ROWS).map((a) => ({
      id: clipSummary(asRec(a).id),
      title: clipSummary(asRec(a).title ?? ""),
      uses: clipSummary(asRec(a).uses ?? "", 200),
    })),
    connections: connections.slice(0, MAX_SUMMARY_ROWS).map(connectionLine),
    pages: pages.slice(0, MAX_SUMMARY_ROWS).map((p) => ({
      id: clipSummary(asRec(p).id),
      title: clipSummary(asRec(p).title ?? ""),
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

/** True when *v* holds a number that JavaScript cannot hold exactly. */
function holdsUnsafeNumber(v: unknown, depth = 0): boolean {
  if (typeof v === "number") return Number.isInteger(v) && !Number.isSafeInteger(v);
  if (depth > 64 || !v || typeof v !== "object") return false;
  const items = Array.isArray(v) ? v : Object.values(v as Record<string, unknown>);
  return items.some((x) => holdsUnsafeNumber(x, depth + 1));
}

/**
 * The sentence that turns Approve off, or null. The approver sees all of what
 * they approve, so a manifest that the page cannot show whole and exactly
 * blocks the approve.
 */
export function approveBlock(manifest: unknown, raw: Pick<ManifestText, "cut">): string | null {
  if (!manifest || typeof manifest !== "object" || Array.isArray(manifest)) return SHAPE_BLOCKS_APPROVE;
  if (raw.cut) return CUT_BLOCKS_APPROVE;
  if (holdsUnsafeNumber(manifest)) return NUMBER_BLOCKS_APPROVE;
  return null;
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
  const account = row.account_only === true;
  if (same(row.owner_email, me)) return { act: false, reason: account ? NO_ACT_OWNER_ACCOUNT : NO_ACT_OWNER };
  if (same(row.published_by, me)) {
    return { act: false, reason: account ? NO_ACT_PUBLISHER_ACCOUNT : NO_ACT_PUBLISHER };
  }
  return { act: true };
}

/** The accounts that this approve covers, one line each, for the dialog. */
function accountNote(row: Pick<PendingApproval, "accounts">, chosen: Chosen): string {
  return openNeeds(row)
    .flatMap((n) => {
      const a = chosenAccount(n, chosen);
      const kind = kindWord(n);
      return a ? [`${clip(n.label, 80)}${kind ? ` (${kind})` : ""}: ${accountLine(a)}`] : [];
    })
    .join("\n");
}

/** The sentence of an approve that approved the version, and then failed on an account. *detail* is the server sentence. */
export function halfDoneWords(row: Pick<PendingApproval, "name" | "version">, detail: string): string {
  const app = clip(row.name, 80) || "This app";
  return `${app}, version ${row.version} is approved, but its account still waits, so it cannot read yet. ${detail}`;
}

/** The words of the two confirm dialogs. They say what the act does, as it happens. */
export function confirmCopy(
  move: "approve" | "reject",
  row: Pick<PendingApproval, "name" | "version" | "accounts" | "account_only">,
  chosen: Chosen = {},
) {
  const app = clip(row.name, 80) || "this app";
  const accounts = accountNote(row, chosen);
  if (move === "approve" && accounts) {
    const first = row.account_only ? "" : `${app}, version ${row.version}, can then install for the organization.\n\n`;
    return {
      title: row.account_only ? "Approve this account?" : "Approve this version and its account?",
      body: `${first}${app} can then read with this account, for each member who may use the connection.\n\n${accounts}${stillClosed(row) ? `\n\n${STILL_CLOSED}` : ""}${warningNote(row)}`,
      confirmLabel: row.account_only ? "Approve account" : "Approve",
    };
  }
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

// ── The code of a tool version (SBX-6d, `agent_sandbox.md` §12.7 decision 11) ──
//
// A version that holds files is a code package. The approver reads its files,
// the scopes of `tool.json`, the `runtime.packages` and the last runs of the
// package through `GET /studio/approvals/{id}/versions/{n}` (SBX-6c), and only
// then may approve it. The files are untrusted text, as the manifest is.

/** One run of the package, as the review read answers it. It names no member. */
export interface ToolRun {
  phase: string;
  outcome: string;
  version: number | null;
  exit_code: number | null;
  wall_ms: number | null;
  api_reads: number | null;
  writes_held: number | null;
  writes_approved: number | null;
  writes_refused: number | null;
  error_class: string | null;
  started_at: string | null;
  ended_at: string | null;
}

/** One pending version for its approver: `GET /studio/approvals/{id}/versions/{n}`. */
export interface ToolReview {
  package_id: string;
  name: string;
  owner_email: string;
  version: number;
  published_by: string | null;
  published_at: string | null;
  files: Record<string, string>;
  files_sha256: string | null;
  scopes: { read: string[] | null; write: string[] | null };
  packages: Record<string, string>;
  runs: ToolRun[];
}

/** The state of the review read of the selected version. `none`: it is approved, so no code waits. */
export type ToolLoad =
  | { kind: "none" }
  | { kind: "loading" }
  | { kind: "ready"; review: ToolReview }
  | { kind: "error"; detail: string };

/** The five files of a tool (§7.2), in the order that the approver reads them. */
export const TOOL_FILE_ORDER = ["SKILL.md", "tool.json", "main.py", "requirements.lock", "smoke.json"] as const;

export const TOOL_LOADING_BLOCKS_APPROVE =
  "You cannot approve this version yet, because the page still reads its files.";
export const TOOL_ERROR_BLOCKS_APPROVE =
  "You cannot approve this version here, because the page could not read its files. Try again.";
/** The label of the control that reads the files again after a failed read. */
export const TOOL_RETRY_LABEL = "Try again";
export const NO_SCOPES_DECLARED = "tool.json declares none.";
export const NO_RUNS = "No run of this package yet.";

/** True when the version holds files, so it is a code package. */
export function holdsCode(review: ToolReview | null | undefined): boolean {
  return !!review && Object.keys(asRec(review.files)).length > 0;
}

/**
 * The files of a version, in the order of {@link TOOL_FILE_ORDER}, then each
 * other path in sort order. Each text shows each invisible character as a
 * visible escape (`showInvisible`), and it is never cut.
 */
export function toolFiles(files: unknown): Array<{ path: string; text: string }> {
  const rec = asRec(files);
  const known = TOOL_FILE_ORDER.filter((p) => Object.hasOwn(rec, p));
  const rest = Object.keys(rec).filter((p) => !(TOOL_FILE_ORDER as readonly string[]).includes(p)).sort();
  return [...known, ...rest].map((path) => {
    const v = rec[path];
    return { path: clip(path, 200), text: showInvisible(typeof v === "string" ? v : JSON.stringify(v) ?? "") };
  });
}

/** One list of scopes as words. None means that `tool.json` declares no list. */
export function scopeWords(list: readonly unknown[] | null | undefined): string {
  if (!Array.isArray(list)) return NO_SCOPES_DECLARED;
  if (list.length === 0) return "None.";
  return list.map((s) => clip(s)).join(", ");
}

/** The pinned packages of `runtime.packages`, one line each, in name order. */
export function packageLines(packages: unknown): string[] {
  const rec = asRec(packages);
  return Object.keys(rec).sort().map((name) => `${clip(name)} ${clip(rec[name], 60)}`);
}

const count = (n: number | null | undefined) => (typeof n === "number" && Number.isFinite(n) ? n : 0);

/** One run as plain words. The time stays apart, so the page can format it. */
export function runLine(r: ToolRun): string {
  const parts = [`${clip(r.phase, 40) || "Step"}: ${clip(r.outcome, 40) || "unknown"}.`];
  if (r.version != null) parts.push(`Version ${r.version}.`);
  if (typeof r.wall_ms === "number") parts.push(`${r.wall_ms} ms.`);
  parts.push(`${count(r.api_reads)} reads.`);
  const held = count(r.writes_held);
  if (held > 0) parts.push(`Writes held ${held}, approved ${count(r.writes_approved)}, refused ${count(r.writes_refused)}.`);
  if (r.exit_code != null && r.exit_code !== 0) parts.push(`Exit code ${r.exit_code}.`);
  if (r.error_class) parts.push(`Error: ${clip(r.error_class, 60)}.`);
  return parts.join(" ");
}

/**
 * The sentence that turns Approve off for the code of a version, or null. The
 * approver sees all of what they approve, so Approve waits for the review read
 * and stays off when the read failed.
 */
export function toolBlock(load: ToolLoad): string | null {
  if (load.kind === "loading") return TOOL_LOADING_BLOCKS_APPROVE;
  if (load.kind === "error") return TOOL_ERROR_BLOCKS_APPROVE;
  return null;
}

/**
 * True when the page offers "Try again" for the review read: the read failed,
 * so Approve is off and the approver needs a next step (§10, §12 beat 4).
 */
export function toolRetry(load: ToolLoad): boolean {
  return load.kind === "error";
}

/** The `files_sha256` that the approve sends: the hash of the files on screen, or none. */
export function approveHash(load: ToolLoad): string | undefined {
  return load.kind === "ready" && holdsCode(load.review) && load.review.files_sha256
    ? load.review.files_sha256
    : undefined;
}

// ── The accounts that an app reads with (CONN-2, `ai_studio_rows/CONN-2.md`) ──
//
// A Studio app can read from a connection of the company, such as an MCP
// server under Integrations. An admin approves WHICH connection it is and
// WHOSE account it is, for one version. The approval names the `consent_id`
// on screen, so a connect after that asks again.

/** One connected account of the company, as the list names it. It holds no secret. */
export interface AccountChoice {
  connection_id: string;
  consent_id: string;
  connected_by: string | null;
  /** `account`: the person signed in. `key`: a key that the person typed. */
  sign_in: string;
}

/** One connection that a version reads with, and its state now. */
export interface AccountNeed {
  provider: string;
  label: string;
  /** `api`, `mcp` or `account` (CONN-3b). Absent from an older server, and then no kind shows. */
  kind?: string;
  /** True for an API that the company added itself (CONN-3b). */
  added_api?: boolean;
  /** `approved`, `new`, `changed`, `not_connected` or `fewer_rights`. */
  state: string;
  accounts: AccountChoice[];
}

/** What the approve of one account sends. */
export interface AccountPick {
  provider: string;
  connection_id: string;
  consent_id: string;
}

/** The pick of the member for each provider: a `connection_id`. */
export type Chosen = Readonly<Record<string, string>>;

export const ACCOUNTS_TITLE = "Accounts this app uses";
export const ACCOUNTS_HELP =
  "The app reads from these connections of your company. You approve the connection and the account together.";
export const CHOOSE_ACCOUNT = "Choose an account";
export const CHOOSE_BLOCKS_APPROVE = "Choose which account the app uses first.";
export const CONNECT_BLOCKS_APPROVE = "Nobody has connected this account. Connect it under Integrations first.";
export const NO_ACT_OWNER_ACCOUNT = "You own this app, so another member with the right approves its account.";
export const NO_ACT_PUBLISHER_ACCOUNT =
  "You published this version, so another member with the right approves its account.";

/** The rows of the page: the versions that wait, then the approved versions whose account waits. */
export function approvalRows(data: {
  approvals: PendingApproval[];
  account_approvals?: PendingApproval[];
}): PendingApproval[] {
  return [...data.approvals, ...(data.account_approvals ?? []).map((r) => ({ ...r, account_only: true }))];
}

/** The needs that this approve can end: a new account, or one that somebody connected again. */
export function openNeeds(row: Pick<PendingApproval, "accounts">): AccountNeed[] {
  return (row.accounts ?? []).filter((n) => (n.state === "new" || n.state === "changed") && n.accounts.length > 0);
}

/** The account of one need: the only one, or the one that the member chose. */
export function chosenAccount(need: AccountNeed, chosen: Chosen): AccountChoice | null {
  if (need.accounts.length === 1) return need.accounts[0];
  return need.accounts.find((a) => a.connection_id === chosen[need.provider]) ?? null;
}

/** What the approve sends for each open need. A need with no choice is not in it. */
export function accountPicks(row: Pick<PendingApproval, "accounts">, chosen: Chosen): AccountPick[] {
  return openNeeds(row).flatMap((n) => {
    const a = chosenAccount(n, chosen);
    return a ? [{ provider: n.provider, connection_id: a.connection_id, consent_id: a.consent_id }] : [];
  });
}

/**
 * The sentence that turns Approve off for the accounts, or null. A pending
 * version with an account that nobody connected can still be approved: its
 * account then waits here after the connect.
 */
export function accountBlock(row: Pick<PendingApproval, "accounts" | "account_only">, chosen: Chosen): string | null {
  const open = openNeeds(row);
  if (open.some((n) => chosenAccount(n, chosen) === null)) return CHOOSE_BLOCKS_APPROVE;
  return row.account_only && open.length === 0 ? CONNECT_BLOCKS_APPROVE : null;
}

/** Whose account it is, and how it signs in, in plain words. */
export function accountLine(a: AccountChoice): string {
  const who = clip(a.connected_by) || "a member";
  return a.sign_in === "account"
    ? `The account of ${who}. The app sees what that person sees there.`
    : `A shared connection that ${who} added. The app sees what it can read there.`;
}

/** The short name of one account in the list. Two accounts of one person get the end of their id. */
export function accountName(a: AccountChoice, all: readonly AccountChoice[]): string {
  const base = (x: AccountChoice) =>
    `${clip(x.connected_by) || "A member"}, ${x.sign_in === "account" ? "own sign-in" : "shared connection"}`;
  const twin = all.some((x) => x.connection_id !== a.connection_id && base(x) === base(a));
  return twin ? `${base(a)} (${a.connection_id.slice(-4)})` : base(a);
}

/** The kind of a connection, beside its name (CONN-3b). An MCP server and an API can have one name. */
export function kindWord(need: Pick<AccountNeed, "kind">): string | null {
  if (need.kind === "api") return "API";
  if (need.kind === "mcp") return "MCP server";
  return need.kind === "account" ? "Account" : null;
}

/**
 * The one warning before the approve of an API that the company added (CONN-3b).
 * Nobody reviewed its operations, and a GET can change data at some services.
 * The review screen of such an API (API-8a S5) shows this same sentence.
 */
export function addedApiWarning(names: readonly string[]): string {
  const one = names.length === 1;
  const all = names.join(", ");
  return `Your company added the ${one ? "API" : "APIs"} ${all}. At some services, reading data can also change it. `
    + `Approve only when you know that ${one ? `${all} does` : "they do"} not do that.`;
}

/** {@link addedApiWarning} for the APIs that this approve opens, as the last paragraph of the dialog. */
function warningNote(row: Pick<PendingApproval, "accounts">): string {
  const names = openNeeds(row).filter((n) => n.added_api === true).map((n) => clip(n.label, 80));
  return names.length > 0 ? `\n\n${addedApiWarning(names)}` : "";
}

/** The state of one need, as one sentence. */
export function needSentence(need: AccountNeed): string {
  if (need.state === "approved") return "Approved.";
  if (need.state === "changed") return "Connected again since the last approval, so it needs a new one.";
  if (need.state === "not_connected") return "Nobody has connected it. Connect it under Integrations first.";
  if (need.state === "fewer_rights") return "The account gives less than the app asks for. Connect it again under Integrations.";
  return "Waits for your approval.";
}

/** The short state of one need, for its chip. */
export function needChip(need: Pick<AccountNeed, "state">): string {
  if (need.state === "approved") return "Approved";
  return need.state === "not_connected" ? "Not connected" : "Not approved";
}

/** True when a connection stays closed after this approve, so the app reads nothing yet. */
export function stillClosed(row: Pick<PendingApproval, "accounts">): boolean {
  return (row.accounts ?? []).some((n) => n.state === "not_connected" || n.state === "fewer_rights");
}
export const STILL_CLOSED = "The app reads nothing until its other connection works too.";

/** The words after the act. */
export function doneWords(
  row: Pick<PendingApproval, "name" | "version" | "account_only" | "accounts">, state: string,
): string {
  const app = clip(row.name) || "The app";
  return row.account_only
    ? `${app}, version ${row.version}: account approved. ${stillClosed(row) ? STILL_CLOSED : "The app can read with it now."}`
    : `${app}, version ${row.version}: ${state}.`;
}
