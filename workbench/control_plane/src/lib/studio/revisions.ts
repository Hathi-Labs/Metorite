/**
 * The save history of a draft, for the one IDE (`ai_studio.md` §6.3, G17, ONE-1c, task 5294).
 *
 * It reads the three routes of task 5293 through the Studio proxy. The list is newest first.
 * A page holds no manifest. A restore sends `POST .../revisions/<seq>/revert?based_on=<hash>`,
 * where the hash is the one of the draft that the page shows now. The page adopts the draft
 * that the answer carries. A 404 means the flag is off for the org, so the list shows nothing.
 * Pure of React. Fence: `revisions.test.ts`.
 */
import { serverMessage } from "./draftSave";
import type { PackageDraft } from "./packageDraft";

export interface Revision {
  seq: number;
  author: string | null;
  authorKind: string | null;
  message: string | null;
  restores: number | null;
  createdAt: string;
}

export interface RevisionPage {
  revisions: Revision[];
  nextBefore: number | null;
}

export type ListResult = { kind: "page"; page: RevisionPage } | { kind: "off" } | { kind: "failed" };

export const LIST_FAILED = "The history did not load. Check your connection, then press Try again.";
export const RESTORE_NEEDS_HASH = "The draft is still loading. Wait a moment, then press Restore again.";
export const RESTORE_CHANGED = "The draft changed while you looked at the history. The list is fresh now. Choose the version again.";
export const RESTORE_CODE_OFF = "You need the code right to restore a version that holds files. Ask an admin for it, then try again.";
export const RESTORE_SAME = "The draft already matches this version. Nothing changed.";
export const RESTORE_FAILED = "Studio could not restore the version. Nothing changed. Check your connection, then try again.";
export const RESTORE_DROPS_LIVE = "This version would remove a record type or a field that is live. Nothing changed.";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);

/** One revision of the wire, or null when it holds no number. */
export function parseRevision(raw: unknown): Revision | null {
  if (!isObject(raw) || typeof raw.seq !== "number" || !Number.isInteger(raw.seq) || raw.seq < 1) return null;
  return {
    seq: raw.seq,
    author: text(raw.author),
    authorKind: text(raw.author_kind),
    message: text(raw.message),
    restores: typeof raw.restores === "number" ? raw.restores : null,
    createdAt: typeof raw.created_at === "string" ? raw.created_at : "",
  };
}

export function parsePage(body: unknown): RevisionPage {
  const list = isObject(body) && Array.isArray(body.revisions) ? body.revisions : [];
  const next = isObject(body) && typeof body.next_before === "number" ? body.next_before : null;
  return { revisions: list.map(parseRevision).filter((r): r is Revision => r !== null), nextBefore: next };
}

/** Add an older page under the rows that show now. A row that shows twice is kept once. */
export function appendPage(rows: readonly Revision[], page: RevisionPage): Revision[] {
  const seen = new Set(rows.map((r) => r.seq));
  return [...rows, ...page.revisions.filter((r) => !seen.has(r.seq))];
}

/** Read one page. `before` is the cursor of the last page. */
export async function listRevisions(pkg: string, before: number | null, fetchImpl: typeof fetch = fetch): Promise<ListResult> {
  const q = before === null ? "" : `?before=${before}`;
  let res: Response;
  try {
    res = await fetchImpl(`/api/studio/packages/${pkg}/revisions${q}`);
  } catch {
    return { kind: "failed" };
  }
  if (res.status === 404) return { kind: "off" };
  if (!res.ok) return { kind: "failed" };
  return { kind: "page", page: parsePage(await res.json().catch(() => ({}))) };
}

export type RestoreResult =
  | { kind: "restored"; draft: PackageDraft }
  | { kind: "changed"; message: string }
  | { kind: "refused"; message: string; problems: string[] }
  | { kind: "off" };

/** The problem lines of a 409 `revert_drops_live`. At most 5. */
export function dropProblems(body: unknown): string[] {
  const detail = isObject(body) ? body.detail : null;
  const list = isObject(detail) && Array.isArray(detail.problems) ? detail.problems : [];
  return list.filter(isObject).map((p) => text(p.message)).filter((m): m is string => m !== null).slice(0, 5);
}

/** The files hash of a draft with no files: sha256 of "{}". Same as `packages_store.EMPTY_FILES_SHA` in the gateway. */
export const EMPTY_FILES_SHA = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a";

/**
 * The `files_based_on` of a restore, from the last files read of the page. A read with a hash gives the
 * hash. A read of a draft with no files (`sha` null) gives EMPTY_FILES_SHA. No read, or a failed first
 * read (`loaded` null), gives null: the guard is opt-in, so the restore then omits it.
 */
export function filesBasedOnFor(loaded: { sha: string | null } | null): string | null {
  if (!loaded) return null;
  return loaded.sha ?? EMPTY_FILES_SHA;
}

/** Restore revision `seq` on top of the draft with the hash `basedOn`. `filesBasedOn` null sends no files guard. */
export async function restoreRevision(
  pkg: string, seq: number, basedOn: string | null, prev: PackageDraft, fetchImpl: typeof fetch = fetch,
  filesBasedOn: string | null = null,
): Promise<RestoreResult> {
  if (!basedOn) return { kind: "refused", message: RESTORE_NEEDS_HASH, problems: [] };
  let res: Response;
  try {
    const guard = filesBasedOn ? `&files_based_on=${encodeURIComponent(filesBasedOn)}` : "";
    res = await fetchImpl(`/api/studio/packages/${pkg}/revisions/${seq}/revert?based_on=${encodeURIComponent(basedOn)}${guard}`, { method: "POST" });
  } catch {
    return { kind: "refused", message: RESTORE_FAILED, problems: [] };
  }
  if (res.status === 404) return { kind: "off" };
  const body: unknown = await res.json().catch(() => ({}));
  const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
  if (res.status === 409) {
    if (detail.code === "revert_drops_live") return { kind: "refused", message: RESTORE_DROPS_LIVE, problems: dropProblems(body) };
    return { kind: "changed", message: RESTORE_CHANGED };
  }
  if (res.status === 403) return { kind: "refused", message: RESTORE_CODE_OFF, problems: [] };
  if (res.status === 422) {
    const said = serverMessage(body);
    return { kind: "refused", message: detail.code === "based_on_required" ? RESTORE_NEEDS_HASH : said ?? RESTORE_SAME, problems: [] };
  }
  if (!res.ok) return { kind: "refused", message: RESTORE_FAILED, problems: [] };
  const out = isObject(body) && isObject(body.package) ? body.package : {};
  return {
    kind: "restored",
    draft: {
      ...prev,
      name: typeof out.name === "string" ? out.name : prev.name,
      manifest: out.manifest ?? prev.manifest,
      liveVersion: typeof out.live_version === "number" ? out.live_version : prev.liveVersion,
      manifestHash: typeof out.manifest_hash === "string" ? out.manifest_hash : null,
    },
  };
}

/** The words of a row: the note, or what the row restores, or the number. */
export function revisionLine(r: Revision): string {
  if (r.message) return r.message;
  if (r.restores !== null) return `Restored version ${r.restores}`;
  return `Version ${r.seq}`;
}

/** Who made it: a member by email, or the agent. */
export function whoLine(r: Revision): string {
  if (r.author) return r.author;
  return r.authorKind === "agent" ? "Mira" : "A member";
}

/** The confirm words of a restore. */
export function restoreCopy(r: Revision, dirty: boolean): { title: string; body: string; note: string | null } {
  return {
    title: "Restore this version?",
    body: `The draft returns to "${revisionLine(r)}". Your current draft stays in the history as a version, so you can restore it again.`,
    note: dirty ? "You have an edit that is not saved. Restore drops it." : null,
  };
}

export function relativeTime(iso: string, now: number = Date.now()): string {
  const t = new Date(iso).getTime();
  if (!Number.isFinite(t)) return "";
  const mins = Math.floor((now - t) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return days < 7 ? `${days}d ago` : new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** What the page does when a restore lands: adopt the new draft first, then drop the local edits. */
export function applyRestored(
  next: PackageDraft, parts: { adopt: (d: PackageDraft) => void; reloadEditor: () => void; reloadFiles: () => void },
): void {
  parts.adopt(next);
  parts.reloadEditor();
  parts.reloadFiles();
}

/** True when the list must read again: the draft hash moved since the last read, and no restore runs. */
export function listIsStale(seen: string | null | undefined, hash: string | null, busy: boolean): boolean {
  return seen !== undefined && seen !== hash && !busy;
}

/** True when no newer read started since read `mine`. Only the newest read may draw. */
export function isLatest(mine: number, current: number): boolean {
  return mine === current;
}
