/**
 * Publish from the Studio IDE (`ai_studio.md` §14, slice G5).
 *
 * `POST /api/studio/packages/{id}/versions` with `{notes, based_on, files_based_on}` is the same route that
 * `studio_publish` uses, so a member and Mira share one rule and one lock. `based_on` is the
 * `manifest_hash` of the draft that the member READ, so a draft that changed meanwhile gets 409 and
 * nothing goes live. `files_based_on` is the hash of the draft files that the member SAW. A draft that holds
 * files and names no such hash gets 409 `files_unnamed`, so the client sends it. A draft with no files
 * sends none: the store compares the hash with null for that draft, and the hash of `{}` would not match.
 * The client never reads a newer hash at the click. `getVersion` reads the live version with its manifest, so the dialog can show
 * what a publish changes (`GET /api/studio/packages/{id}/versions/{n}`).
 *
 * Every answer carries words that say what happened and the next step.
 */
import type { Problem } from "./draftProblems";
import { invalidate } from "@/lib/dataCache";
import { serverMessage, serverProblems } from "./draftSave";
import { APP_PAGE_KEY_PREFIX } from "./liveKey";
import { copyBlockedLines } from "./copyBlocked";
import { COPY_HOW } from "./installWords";
import { cleanName } from "./manifestDiff";
import { EVERY, type Levels, MORE } from "./packageLevels";
import { StudioOff } from "./realDoor";

export const MAX_NOTES = 2000;

export const PUBLISH_STALE = "The draft changed after you opened this. Nothing was published. Press Reload to see the newer draft, then press Publish again.";
export const PUBLISH_BUSY = "Studio is busy with another change. Nothing was published. Press Publish again in a few seconds.";
export const PUBLISH_UNKNOWN =
  "The publish got no answer. It may have worked. Press Reload to check the live version before you press Publish again.";
export const PUBLISH_FAILED = "Studio could not publish. Nothing was published. Press Publish again, or check the Problems panel.";
/** 409 `sandbox_tool_publish_refused` (agent_sandbox.md §12.6 decision 12): a stored tool gets a new version from a build only. */
export const PUBLISH_TOOL_REFUSED = "Nothing was published. To change this tool, ask the assistant in the chat to build it again.";
/** 409 `files_unnamed`: the draft holds code, and this page did not name it. A reload cannot help. */
export const PUBLISH_FILES_UNNAMED =
  "This app holds code that this page cannot read. Nothing was published. Ask the assistant in the chat to publish it.";
/** The page has no read of the code files, so it cannot name the files that it would publish. */
export const PUBLISH_FILES_UNKNOWN = "The page has not read the code files of this app. Press Retry in the Files list, then try again.";
export const LIVE_READ_FAILED = "The live version did not load, so the page cannot list what changes. Close this box, then press Publish again.";
export const HONEST_LINE =
  "Each new record type becomes a table in your organization. No member can remove a published record type or field yet.";

export type PublishResult =
  | { kind: "published"; version: number; created: string[]; fieldsAdded: number; fieldsEdited?: number; opened?: string[] }
  | { kind: "stale"; message: string }
  | { kind: "problems"; message: string; problems: Problem[]; move?: DataMove }
  /** Another install holds the app, so a version waits for the press of the owner (STU-MCP S3d). */
  | { kind: "prepared"; backupId: string }
  | { kind: "busy"; message: string }
  | { kind: "unknown"; message: string; /** The backup of a press that may still run (S2b). */ backupId?: string }
  | { kind: "failed"; message: string };

/** What a publish that moves the data takes out of the live app (STU-MCP S2b). The server sends the whole list. */
export interface DataMove { tables: string[]; fields: { table: string; field: string }[]; /** The live version that the list was made for. */ liveVersion: number }

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

/** The refusals of a sync (409 `objects_out_of_sync`), as Problems at the record or field that they name. */
export function syncProblems(body: unknown): Problem[] {
  const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
  const rows = Array.isArray(detail.problems) ? detail.problems.filter(isObject) : [];
  return rows.slice(0, 50).map((p) => {
    const obj = typeof p.object === "string" && p.object ? p.object : "";
    const field = typeof p.field === "string" && p.field ? p.field : "";
    const path = obj ? `$.objects[${obj}]${field ? `.fields[${field}]` : ""}` : "$.objects";
    const said = typeof p.message === "string" && p.message ? p.message : "This part does not fit the stored records.";
    return { severity: "error" as const, path, message: said };
  });
}

/** The `move` of a refused publish, or null when the server offers none or no migration can carry the change. */
export function moveOf(body: unknown): DataMove | null {
  const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
  const move = isObject(detail.move) ? detail.move : {};
  if (move.possible !== true || typeof move.live_version !== "number" || !Array.isArray(move.tables) || !Array.isArray(move.fields)) return null;
  const pairs = move.fields.map(strings);
  // A list that does not read whole is no list to agree to.
  if (strings(move.tables).length !== move.tables.length || pairs.some((f) => f.length !== 2)) return null;
  return { tables: strings(move.tables), fields: pairs.map(([table, field]) => ({ table, field })), liveVersion: move.live_version };
}

/** The code files that the member saw when the box opened. `known` false means the page has no read. */
export interface FilesSeen {
  known: boolean;
  /** The `draft_files_sha256` of the read, or null for a draft with no files. */
  sha: string | null;
  /** The paths that go live with the code, with no `listing.json`. Sorted. */
  paths: string[];
}

/**
 * The files that the page shows, as {@link FilesSeen}. With the Files branch off, or a read that gave 404,
 * there is no code to name, so nothing is sent. A read still loading, or one that failed, is unknown.
 */
export function filesSeenFor(
  enabled: boolean, load: "loading" | "ok" | "off" | "failed", loaded: { sha: string | null; files: Record<string, string> } | null,
): FilesSeen {
  if (!enabled || load === "off") return { known: true, sha: null, paths: [] };
  if (!loaded) return { known: false, sha: null, paths: [] };
  const paths = Object.keys(loaded.files).filter((x) => x !== "listing.json").sort();
  return { known: true, sha: loaded.sha, paths };
}

/** The line that names the code files that go live, in plain words. At most 6 names. */
export function codeFilesLine(paths: string[]): string | null {
  if (paths.length === 0) return null;
  const shown = paths.slice(0, 6).join(", ");
  const more = paths.length > 6 ? ` and ${paths.length - 6} more` : "";
  return `${paths.length === 1 ? "This code file goes" : `These ${paths.length} code files go`} live too: ${shown}${more}.`;
}

/** What the member sees when a block is the reason that Publish is off, or null. */
export function publishBlock(s: {
  dirty: boolean; saving: boolean; fault: boolean; errors: number; undoing: boolean; hash: string | null;
  /** The code files are not read yet (a Files branch that is on). */
  filesUnknown?: boolean;
}): string | null {
  if (s.fault) return "The Code tab holds JSON that does not parse. Fix it or press Revert, then save.";
  if (s.saving || s.undoing) return "A save is running. Wait for it to end.";
  if (s.dirty) return "Save your edits first. Publish sends the saved draft.";
  if (s.errors > 0) return `The Problems panel holds ${s.errors === 1 ? "an error" : `${s.errors} errors`}. Fix ${s.errors === 1 ? "it" : "them"} first.`;
  if (!s.hash) return "The page does not know which draft is stored. Press Reload, then try again.";
  if (s.filesUnknown) return PUBLISH_FILES_UNKNOWN;
  return null;
}

/**
 * Publish the stored draft. `notes` is trimmed. `filesBasedOn` is the files hash that the member saw, or
 * null for a draft with no files. Never throws, except `StudioOff` for a 404.
 */
export async function publishDraft(
  pkg: string, notes: string, basedOn: string, filesBasedOn: string | null, fetchImpl: typeof fetch = fetch,
): Promise<PublishResult> {
  let res: Response;
  try {
    res = await fetchImpl(`/api/studio/packages/${pkg}/versions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notes: notes.trim(), based_on: basedOn, ...(filesBasedOn ? { files_based_on: filesBasedOn } : {}) }),
    });
  } catch {
    return { kind: "unknown", message: PUBLISH_UNKNOWN };
  }
  if (res.status === 404) throw new StudioOff();
  const body: unknown = await res.json().catch(() => ({}));
  const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
  if (res.status === 409) {
    if (detail.code === "sandbox_tool_publish_refused") return { kind: "failed", message: PUBLISH_TOOL_REFUSED };
    if (detail.reason === "files_unnamed") return { kind: "failed", message: PUBLISH_FILES_UNNAMED };
    if (detail.code === "objects_out_of_sync") {
      const problems = syncProblems(body);
      return { kind: "problems", problems, ...(moveOf(body) ? { move: moveOf(body)! } : {}), message: `The records of the live app do not fit this draft. Nothing was published. ${problems.length === 1 ? "The problem is" : "The problems are"} in the Problems panel.` };
    }
    return { kind: "stale", message: PUBLISH_STALE };
  }
  if (res.status === 422) {
    const problems = serverProblems(body);
    const said = problems.length === 0 ? serverMessage(body) : null;
    const where = problems.length > 0 ? ` ${problems.length === 1 ? "The problem is" : "The problems are"} in the Problems panel.` : said ? ` ${said}` : "";
    return { kind: "problems", problems, message: `Studio refused to publish this draft.${where} Nothing was published. Fix ${problems.length === 1 ? "it" : "them"}, save, then press Publish again.` };
  }
  if (res.status === 503) return { kind: "busy", message: PUBLISH_BUSY };
  if (!res.ok) return { kind: "failed", message: PUBLISH_FAILED };
  return publishedOf(pkg, body);
}

const edited = (v: unknown): number =>
  new Set((Array.isArray(v) ? v : []).map(strings).filter((r) => r.length === 3).map(([o, key]) => `${o}.${key}`)).size;

/** The answer of a publish that went live. */
export function publishedOf(pkg: string, body: unknown): PublishResult {
  const v = isObject(body) && isObject(body.version) ? body.version : {};
  const sync = isObject(body) && isObject(body.sync) ? body.sync : {};
  // The app page of this package reads the new version, so it never draws the screen of the old one.
  invalidate(`${APP_PAGE_KEY_PREFIX}${pkg}`);
  if (typeof v.version !== "number") return { kind: "unknown", message: PUBLISH_UNKNOWN };
  return {
    kind: "published", version: v.version, created: strings(sync.objects_created),
    fieldsAdded: Array.isArray(sync.fields_added) ? sync.fields_added.length : 0,
    // STU-MCP S3h: one row for each part, so a field with two parts counts one time.
    ...(edited(sync.fields_edited) > 0 ? { fieldsEdited: edited(sync.fields_edited) } : {}),
    ...(openedLines(sync).length > 0 ? { opened: openedLines(sync) } : {}),
  };
}

/** SHARE-2c-2. What the publish opened, in words: the sync names each new `reveal` and each lower level.
 * With *ahead* (STU-MCP S3d) nothing is live yet, and it gives the words of the page for a table. */
export function openedLines(sync: Record<string, unknown>, ahead?: (table: string) => string): string[] {
  const raw = (v: unknown, size: number): string[][] => (Array.isArray(v) ? v : []).map(strings).filter((r) => r.length === size);
  // BRAIN-9d and BRAIN-9c. One line for each record type.
  const byTable = (v: unknown, line: (keys: string, table: string) => string): string[] => [...new Set(raw(v, 2).map(([o]) => o))].map((o) =>
    line(raw(v, 2).filter(([t]) => t === o).map(([, key]) => `«${ahead ? key : cleanName(key)}»`).join(", "), `«${ahead ? ahead(o) : cleanName(o)}»`));
  const given = (v: unknown, does: string): string[] => byTable(v, (keys, table) => `Other apps can ${does} ${keys} in ${table}`);
  const others = [
    ...given(sync.exported, "read").map((line) => `${line}, with the access of the person who uses them.`),
    ...given(sync.copied, "keep a copy of").map((line) => `${line}. ${COPY_HOW}`),
    // BRAIN-10g. The words of `send-add` in `manifestDiff.ts`.
    ...byTable(sync.sent, (keys, table) => `The text of ${keys} in each record of ${table} goes to an outside AI service, so that search finds it by meaning.`),
  ];
  if (ahead) {
    return [
      ...raw(sync.revealed, 3).map(([o, role, key]) => `${role === EVERY ? "Every member who reaches the app" : `The role «${cleanName(role)}»`} will read the field «${key}» in «${ahead(o)}».`),
      ...raw(sync.lowered, 4).map(([o, key, was, now]) => `The field «${key}» in «${ahead(o)}» goes from ${was} to ${now}.`),
      ...raw(sync.chat_readers, 3).map(([o, role, key]) => `${role === MORE ? "A member with more than one role" : `The role «${cleanName(role)}»`} will read the field «${key}» in «${ahead(o)}» in the AI chat too.`),
      ...others,
      ...copyBlockedLines(sync.copy_blocked, ahead),
    ];
  }
  const rows = (v: unknown, size: number): string[][] =>
    (Array.isArray(v) ? v : []).map((r) => strings(r).map(cleanName)).filter((r) => r.length === size);
  return [
    ...rows(sync.revealed, 3).map(([o, role, key]) => `${role === EVERY ? "Every member who reaches the app" : `The role «${role}»`} reads the field «${key}» in «${o}» now.`),
    ...rows(sync.lowered, 4).map(([o, key, was, now]) => `The field «${key}» in «${o}» went from ${was} to ${now}.`),
    ...rows(sync.chat_readers, 3).map(([o, role, key]) => `${role === MORE ? "A member with more than one role" : `The role «${role}»`} reads the field «${key}» in «${o}» in the AI chat too now.`),
    ...others,
    ...copyBlockedLines(sync.copy_blocked),
  ];
}

/** The words for a good publish: the version and what the sync made. */
export function publishedWords(r: Extract<PublishResult, { kind: "published" }>): string {
  const made: string[] = [];
  if (r.created.length > 0) made.push(`${r.created.length} new table${r.created.length === 1 ? "" : "s"}`);
  if (r.fieldsAdded > 0) made.push(`${r.fieldsAdded} new field${r.fieldsAdded === 1 ? "" : "s"}`);
  const changed = r.fieldsEdited ? ` ${r.fieldsEdited} published field${r.fieldsEdited === 1 ? "" : "s"} changed in place.` : "";
  return `Published version ${r.version}.${made.length > 0 ? ` Studio added ${made.join(" and ")} to your organization.` : " Studio added no tables or fields."}${changed}`;
}

/** Read the manifest of one version, and the stored field levels when it is the live one. Throws an `Error` with words, or `StudioOff`. */
export async function getVersionManifest(
  pkg: string, version: number, fetchImpl: typeof fetch = fetch,
): Promise<{ manifest: unknown; levels?: Levels }> {
  let res: Response;
  try {
    res = await fetchImpl(`/api/studio/packages/${pkg}/versions/${version}`);
  } catch {
    throw new Error(LIVE_READ_FAILED);
  }
  if (res.status === 404) throw new StudioOff();
  if (!res.ok) throw new Error(LIVE_READ_FAILED);
  const body: unknown = await res.json().catch(() => ({}));
  const v = isObject(body) && isObject(body.version) ? body.version : null;
  if (!v || !isObject(v.manifest)) throw new Error(LIVE_READ_FAILED);
  return { manifest: v.manifest, ...(isObject(body) && isObject(body.levels) ? { levels: body.levels as Levels } : {}) };
}

/** Escape and a press outside close the box. While a publish runs they must not, or the member could press Publish twice. */
export function guardedClose(busy: boolean, close: () => void): void {
  if (!busy) close();
}
