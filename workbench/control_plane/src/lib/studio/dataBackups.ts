/**
 * The data backups of one app, for the Studio IDE (`ai_studio.md` §6.9 "The page", STU-MCP S3c, task 6509).
 *
 * It reads the backup routes through the Studio proxy. A 404 of the list means that the flag is off for the
 * org or that the member does not own the app, so the menu shows no entry. A restore is a job: the route
 * answers `running`, and the same call with the same `key` reads it again. So one key lives for one
 * press of Restore, and a repeat never starts a second job.
 * Pure of React. Fence: `dataBackups.test.ts`.
 */
import { serverMessage } from "./draftSave";
import { opensAndCloses, type SensitiveChange } from "./sensitiveChange";

export interface DataBackup {
  id: string;
  state: "running" | "ready" | "failed";
  /** `before_restore` for the copy that a restore makes first. */
  reason: string | null;
  appVersion: number | null;
  createdAt: string;
  /** Null when the backup does not expire. */
  expiresAt: string | null;
  records: number;
  files: number;
  tables: number;
  /** The version that waits for the owner (S3d), or null. */
  preparedVersion: number | null;
  /** A migration used it, so no publish takes it again (S2b). */
  used: boolean;
  /** The records that a coding agent sent for it. A publish with this backup takes them. */
  staged: number;
  /** The part of `staged` that removes a record. */
  stagedRemoved: number;
}

export type BackupList = { kind: "rows"; rows: DataBackup[]; canRestore: boolean; liveVersion: number | null } | { kind: "off" } | { kind: "failed" };

export interface RestoreDone {
  version: number | null;
  beforeBackupId: string | null;
  removedRecords: number;
  staleViews: string[];
  /** The append-only tables. They keep the rows of now. */
  keptTables: string[];
  /** The words of each field that came back with no index, such as "Title of Quote". */
  unindexed: string[];
  /** What came back open or closed (S3f). */
  change: SensitiveChange;
}
export type RestoreEnd =
  | { kind: "done"; done: RestoreDone }
  /** The job may still run, or it ended and nobody read it. The caller keeps the key, and the next press reads the same job. */
  | { kind: "unknown"; message: string }
  /** The server refused, and nothing changed. The next press needs a new key. */
  | { kind: "refused"; message: string; problems: string[] };

export const LIST_FAILED = "The backups did not load. Check your connection, then press Try again.";
export const RESTORE_UNKNOWN = "The server did not answer, so the restore may still run. Press Restore again to read its result.";
export const RESTORE_LONG = "The restore still runs. Press Restore again in a moment to read its result.";
export const RESTORE_MAYBE = "The restore may have worked, but Studio could not read its result. Check the app and the list of backups before you try again.";
export const RESTORE_REFUSED = "Studio could not restore the backup. Nothing changed. Try again in a moment.";
export const OPENS_FAILED = "Studio could not read what this restore opens. Check your connection, then press Restore to try again.";
export const DELETE_FAILED = "Studio could not delete the backup. Check your connection, then try again.";
export const EMPTY_LINE = "No backups yet. An agent makes one before it changes the data of this app.";

/** The wait between two reads of a job, and the most reads of one press. */
export const POLL_MS = 2_000;
export const MAX_POLLS = 300;

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const whole = (v: unknown): number => (typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : 0);
const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
const plural = (n: number, one: string): string => `${n.toLocaleString("en-US")} ${one}${n === 1 ? "" : "s"}`;
const url = (pkg: string, rest = ""): string => `/api/studio/packages/${encodeURIComponent(pkg)}/backups${rest}`;

export function parseBackup(raw: unknown): DataBackup | null {
  if (!isObject(raw) || typeof raw.backup_id !== "string") return null;
  const { state } = raw;
  if (state !== "running" && state !== "ready" && state !== "failed") return null;
  const counts = isObject(raw.counts) ? raw.counts : {};
  return {
    id: raw.backup_id, state, reason: text(raw.reason),
    appVersion: typeof raw.app_version === "number" ? raw.app_version : null,
    createdAt: text(raw.created_at) ?? "", expiresAt: text(raw.expires_at),
    records: whole(counts.record), files: whole(counts.file),
    tables: Array.isArray(raw.objects) ? raw.objects.length : 0,
    preparedVersion: typeof raw.prepared_version === "number" ? raw.prepared_version : null,
    used: raw.used === true, staged: whole(raw.staged), stagedRemoved: whole(raw.staged_removed),
  };
}

export async function listBackups(pkg: string, fetchImpl: typeof fetch = fetch): Promise<BackupList> {
  try {
    const res = await fetchImpl(url(pkg));
    if (res.status === 404 || res.status === 403) return { kind: "off" };
    const body: unknown = res.ok ? await res.json().catch(() => null) : null;
    if (!isObject(body) || !Array.isArray(body.backups)) return { kind: "failed" };
    return {
      kind: "rows", canRestore: body.can_restore === true,
      liveVersion: typeof body.live_version === "number" ? body.live_version : null,
      rows: body.backups.map(parseBackup).filter((b): b is DataBackup => b !== null),
    };
  } catch {
    return { kind: "failed" };
  }
}

function problemsOf(body: unknown): string[] {
  const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
  const list = Array.isArray(detail.problems) ? detail.problems : Array.isArray(detail.errors) ? detail.errors : [];
  return list.filter(isObject).map((p) => plain(text(p.message))).filter((m): m is string => m !== null).slice(0, 5);
}

/** The server marks a name with backticks for an agent. A member reads the name alone. */
const plain = (m: string | null): string | null => m?.replaceAll("`", "") ?? null;

const pause = (ms: number): Promise<void> => new Promise((go) => { setTimeout(go, ms); });

/** A refusal of the READ of a job, which says nothing about the job (task 6887): a sign-in, a closed switch, a
 * limit, or a key whose backup went. A 403 with a code is the end of the job itself. The twin of the rule in
 * `_bkp_restore` of `studio_tools.py`. */
export function lostRead(status: number, body: unknown): boolean {
  const code = isObject(body) && isObject(body.detail) ? text(body.detail.code) : null;
  return code === "key_used" || [401, 404, 429].includes(status) || (status === 403 && code === null);
}

/** Start the restore, or read the job of `key`, until it ends. `ran`: an earlier press with this key may have started the job. */
export async function restoreBackup(
  pkg: string, { backupId: id, liveVersion }: Pick<RestoreChange, "backupId" | "liveVersion">, key: string,
  deps: { fetchImpl?: typeof fetch; wait?: (ms: number) => Promise<void>; signal?: AbortSignal; ran?: boolean } = {},
): Promise<RestoreEnd> {
  const { fetchImpl = fetch, wait = pause, signal } = deps;
  let ran = deps.ran === true;
  for (let i = 0; i < MAX_POLLS; i++) {
    if (signal?.aborted) break;
    let status: number;
    let body: unknown;
    try {
      const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/backups/${encodeURIComponent(id)}/restore`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key, live_version: liveVersion }), signal,
      });
      status = res.status;
      body = await res.json().catch(() => null);
    } catch {
      return { kind: "unknown", message: RESTORE_UNKNOWN };
    }
    // A 5xx says nothing about the job, so the key stays.
    if (status >= 500) return { kind: "unknown", message: RESTORE_UNKNOWN };
    if (status >= 400 && ran && lostRead(status, body)) return { kind: "unknown", message: RESTORE_MAYBE };
    if (status >= 400) return { kind: "refused", message: plain(serverMessage(body)) ?? RESTORE_REFUSED, problems: problemsOf(body) };
    if (isObject(body) && body.state === "done") {
      const version = isObject(body.version) ? body.version.version : null;
      const views = Array.isArray(body.stale_views) ? body.stale_views : [];
      return {
        kind: "done",
        done: {
          version: typeof version === "number" ? version : null, beforeBackupId: text(body.before_backup_id),
          removedRecords: whole(body.removed_records),
          staleViews: views.filter(isObject).map((v) => text(v.name)).filter((n): n is string => n !== null),
          keptTables: (Array.isArray(body.kept_labels) ? body.kept_labels : []).map(text).filter((n): n is string => n !== null),
          unindexed: (Array.isArray(body.unindexed) ? body.unindexed : []).filter(isObject)
            .map((u) => text(u.label)).filter((l): l is string => l !== null),
          change: opensAndCloses(body, "done"),
        },
      };
    }
    if (!isObject(body) || body.state !== "running") return { kind: "unknown", message: RESTORE_UNKNOWN };
    ran = true;
    await wait(POLL_MS);
  }
  return { kind: "unknown", message: RESTORE_LONG };
}

/** What the restore of one backup opens and closes, and the live version that it is true for. The press sends both. */
export interface RestoreChange extends SensitiveChange {
  backupId: string;
  liveVersion: number;
  /** One line for each version that waits for Publish and that the restore ends for good (task 6887). */
  ends: string[];
}

const endsLine = (n: number): string =>
  `Version ${n} waits for your Publish. It cannot go live after this restore, and the undo does not bring it back.`;

/** What a press of Restore does: nothing while a read runs, a new read when the box holds no read of THIS backup, else the restore. */
export function restorePress(change: RestoreChange | null, rowId: string, running: boolean): RestoreChange | "wait" | "read" {
  if (running) return "wait";
  return change?.backupId === rowId ? change : "read";
}

/** Read what a restore of this backup opens and closes, for the owner before the press (S3f). Else the words of the failure. */
export async function readRestore(pkg: string, id: string, fetchImpl: typeof fetch = fetch): Promise<RestoreChange | string> {
  try {
    const res = await fetchImpl(url(pkg, `/${encodeURIComponent(id)}`));
    const body: unknown = res.ok ? await res.json().catch(() => null) : null;
    const restore = isObject(body) && isObject(body.restore) ? body.restore : {};
    const { live_version: liveVersion, ends_prepared: ends } = restore;
    // With no good list of the versions that end, the box would promise a full undo. So the read then failed.
    if (typeof liveVersion === "number" && Array.isArray(ends) && ends.every((n): n is number => Number.isInteger(n))) {
      return { ...opensAndCloses(restore, "ahead"), backupId: id, liveVersion, ends: ends.map(endsLine) };
    }
    // The backup can be gone. A 5xx says nothing, so its words are ours.
    return (res.status >= 400 && res.status < 500 ? plain(serverMessage(await res.json().catch(() => null))) : null) ?? OPENS_FAILED;
  } catch {
    return OPENS_FAILED;
  }
}

/** Null when the backup is gone. Else the words of the failure. */
export async function deleteBackup(pkg: string, id: string, fetchImpl: typeof fetch = fetch): Promise<string | null> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/backups/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (res.ok || res.status === 404) return null;
    return res.status === 409 ? serverMessage(await res.json().catch(() => null)) ?? DELETE_FAILED : DELETE_FAILED;
  } catch {
    return DELETE_FAILED;
  }
}

export const day = (iso: string): string => {
  const d = new Date(iso);
  return Number.isFinite(d.getTime()) ? d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
};
const moment = (iso: string): string => {
  const d = new Date(iso);
  return Number.isFinite(d.getTime())
    ? d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "Unknown date";
};

export const titleLine = (b: DataBackup): string => moment(b.createdAt);

/** The counts of a backup, and why it exists. */
export function countsLine(b: DataBackup): string {
  if (b.state === "running") return "The copy runs now.";
  if (b.state === "failed") return "The copy did not finish. It holds nothing.";
  const from = b.appVersion === null ? "before the first publish" : `version ${b.appVersion}`;
  return `${plural(b.records, "record")}, ${plural(b.files, "file")}, ${from}`;
}

export function expiryLine(b: DataBackup): string | null {
  if (b.state !== "ready") return null;
  const why = b.reason === "before_restore" ? "Made before a restore. " : "";
  return `${why}${b.expiresAt ? `Goes on ${day(b.expiresAt)}.` : "Stays until you delete it."}`;
}

/** The backup whose prepared version waits for the owner (S3d), or null. */
export const preparedOf = (list: BackupList | null): string | null =>
  list?.kind === "rows" ? list.rows.find((b) => b.preparedVersion !== null)?.id ?? null : null;

/** How long the press of Publish waits for the list. */
export const LIST_WAIT_MS = 2_000;

/** The prepared version of now, for the press of Publish: an agent can prepare one while the page is open. A slow
 * or failed list gives the one that the page knows. An app with no backups for this member asks nothing. */
export async function freshPrepared(known: BackupList | null, load: () => Promise<BackupList>, wait: (ms: number) => Promise<void> = pause): Promise<string | null> {
  if (known?.kind === "off") return null;
  const got = await Promise.race([load(), wait(LIST_WAIT_MS).then(() => known)]);
  return preparedOf(got?.kind === "failed" ? known : got);
}

/** A backup with no published version cannot come back. */
export const canRestoreRow = (b: DataBackup): boolean => b.state === "ready" && b.appVersion !== null;

export function restoreCopy(b: DataBackup, dirty: boolean): { title: string; subject: string; body: string; note: string | null } {
  return {
    title: "Restore this backup?",
    subject: `${titleLine(b)}: ${countsLine(b)}`,
    body: "The app goes back to this backup for everyone who uses it: its version, its records and its files."
      + " Records added since then go from the app, and changed records get their old values back."
      + " An append-only table keeps its records.\n"
      + "Studio first makes a backup of the current data, so you can undo this.",
    note: dirty ? "You have an edit that is not saved. Restore drops it." : null,
  };
}

export function deleteCopy(b: DataBackup): { title: string; subject: string; body: string } {
  return {
    title: "Delete this backup?", subject: `${titleLine(b)}: ${countsLine(b)}`,
    body: "The copy of the records and the files goes for good. The app and its current data stay as they are.",
  };
}

export function doneLine(d: RestoreDone): string {
  const parts = [d.version === null ? "The backup is back." : `The backup is back, as version ${d.version}.`];
  if (d.removedRecords > 0) {
    parts.push(`${plural(d.removedRecords, "newer record")} went from the app, and the backup made before this restore holds ${d.removedRecords === 1 ? "it" : "them"}.`);
  }
  if (d.keptTables.length > 0) parts.push(`These append-only tables kept their records of now: ${d.keptTables.join(", ")}.`);
  if (d.unindexed.length > 0) {
    parts.push(`Your organization has no room for more indexes, so a search by these fields is slower or off: ${d.unindexed.join(", ")}.`);
  }
  if (d.staleViews.length > 0) parts.push(`Check these saved views: ${d.staleViews.join(", ")}.`);
  return [...parts, ...d.change.opens, ...d.change.closes].join(" ");
}
