/**
 * The draft files of the Studio IDE: the map of path to text, its edits, and the two calls
 * (G8c, `ai_studio_rows/G8.md`).
 *
 * The server holds the draft files in one store (G8a). `GET /api/studio/packages/{id}/files`
 * answers the files, `draft_files_sha256`, `writable` and `refusal`. `PUT` takes the whole map and
 * `?based_on=<that hash>`, so a save that lands after another save gets 409 and writes nothing. A
 * draft with no files has no hash, and the save sends no `based_on`.
 *
 * The edits (`addFile`, `renameFile`, `deleteFile`, `setText`) are pure. They check the path rules of
 * the server (`filePaths.ts`) and the limits of the browser kind, and they give the server's
 * sentence for a refusal. The page makes no call. The editor sends a path or a text nowhere but the
 * one PUT here, and no message of this file holds the text of a file.
 */
import { STUDIO_CODE_ERRORS, type StudioCodeError } from "./codeErrors";
import { checkFilePaths, isModulePath } from "./filePaths";
import { STUDIO_LIMITS } from "./limits";
import type { CheckBody } from "./draftScreens";
import { serverMessage } from "./draftSave";

export type FilesMap = Record<string, string>;
export type CodeRefusal = Extract<StudioCodeError, "code_off" | "code_paused">;

/** The answer of the files read. */
export interface LoadedFiles {
  files: FilesMap;
  /** The `based_on` of a save. Null when the draft has no files. */
  sha: string | null;
  writable: boolean;
  /** The refusal of the code-right gate for this member, or null. */
  refusal: CodeRefusal | null;
}

export const FILES_CHANGED =
  "The files changed after you opened them. The page loaded the newer files, and your edit was not saved. Make the edit again.";
export const FILES_SAVE_FAILED = "The save got no answer. It may have been saved. Your edit is still here. Check your connection, then press Reload to see the stored files.";
export const FILES_BIG = "The files are too large to save. Nothing was saved, and your edit is still here. Remove a file or make the files smaller.";
export const FILES_BUSY = "Studio is busy with another save. Nothing was saved, and your edit is still here. Press Save again in a few seconds.";
export const FILES_READ_FAILED = "The files could not be read. Press Reload to try again.";
export const FILES_REFUSED = "Studio refused the files. Nothing was saved, and your edit is still here.";
export const FILE_EXISTS = "A file with this path is already here. Pick another path.";
export const FILE_MISSING = "That file is not in the draft.";
/** CE-3a. A module file is read only in the Files tab. Only a build writes it, after its smoke test. */
export const MODULE_READ_ONLY_LINE =
  "This file is part of a module under modules/. Only a build changes it, so you cannot edit, rename or delete it here.";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** True when the member may not write files, and the refusal says why. */
export function readOnlyLine(refusal: CodeRefusal | null): string | null {
  return refusal ? STUDIO_CODE_ERRORS[refusal] : null;
}

/**
 * The Files branch shows only when the draft holds files or the member may write them. While the
 * J7 writer list is empty, no member may write, so the branch stays out of sight.
 */
export function filesBranchShown(loaded: LoadedFiles | null): boolean {
  if (!loaded) return false;
  return Object.keys(loaded.files).length > 0 || (loaded.writable && loaded.refusal === null);
}

/** The bytes of the jsonb text that the server counts: `json.dumps` with its default separators, UTF-8. */
export function filesBytes(files: FilesMap): number {
  const n = Object.keys(files).length;
  const compact = new TextEncoder().encode(JSON.stringify(files)).length;
  return n === 0 ? compact : compact + (n - 1) + n;
}

/** The sentence for a map over the limits of the browser kind, or null. */
export function limitRefusal(files: FilesMap): string | null {
  const { source_files, source_bytes } = STUDIO_LIMITS.browser;
  return Object.keys(files).length > source_files || filesBytes(files) > source_bytes ? STUDIO_CODE_ERRORS.limit_exceeded : null;
}

export type FileEdit = { ok: true; files: FilesMap } | { ok: false; message: string };

const refuse = (message: string): FileEdit => ({ ok: false, message });

/** The map after the check of the paths and the limits. */
function checked(files: FilesMap): FileEdit {
  const bad = checkFilePaths(Object.keys(files)) ?? limitRefusal(files);
  return bad ? refuse(bad) : { ok: true, files };
}

/** The module files of `files` (CE-3a): the entries that a save must carry as they are. */
export function moduleEntries(files: FilesMap): FilesMap {
  const out: FilesMap = {};
  for (const [p, t] of Object.entries(files)) if (isModulePath(p)) out[p] = t;
  return out;
}

/** Add an empty file. The path is trimmed. A module path is refused: only a build adds a module. */
export function addFile(files: FilesMap, rawPath: string, text = ""): FileEdit {
  const path = rawPath.trim();
  if (isModulePath(path)) return refuse(MODULE_READ_ONLY_LINE);
  if (Object.prototype.hasOwnProperty.call(files, path)) return refuse(FILE_EXISTS);
  return checked({ ...files, [path]: text });
}

/** Move a file to a new path, with its text. The order of the map stays. */
export function renameFile(files: FilesMap, from: string, rawTo: string): FileEdit {
  const to = rawTo.trim();
  if (!Object.prototype.hasOwnProperty.call(files, from)) return refuse(FILE_MISSING);
  if (isModulePath(from) || isModulePath(to)) return refuse(MODULE_READ_ONLY_LINE);
  if (to === from) return { ok: true, files };
  if (Object.prototype.hasOwnProperty.call(files, to)) return refuse(FILE_EXISTS);
  const next: FilesMap = {};
  for (const [p, t] of Object.entries(files)) next[p === from ? to : p] = t;
  return checked(next);
}

export function deleteFile(files: FilesMap, path: string): FileEdit {
  if (!Object.prototype.hasOwnProperty.call(files, path)) return refuse(FILE_MISSING);
  if (isModulePath(path)) return refuse(MODULE_READ_ONLY_LINE);
  const next = { ...files };
  delete next[path];
  return { ok: true, files: next };
}

export function setText(files: FilesMap, path: string, text: string): FileEdit {
  if (!Object.prototype.hasOwnProperty.call(files, path)) return refuse(FILE_MISSING);
  if (isModulePath(path)) return refuse(MODULE_READ_ONLY_LINE);
  return checked({ ...files, [path]: text });
}

/** True when two maps hold the same paths and texts. */
export function sameFiles(a: FilesMap, b: FilesMap): boolean {
  const ka = Object.keys(a);
  return ka.length === Object.keys(b).length && ka.every((k) => Object.prototype.hasOwnProperty.call(b, k) && a[k] === b[k]);
}

/** The paths, sorted, for the Explorer. */
export function sortedPaths(files: FilesMap): string[] {
  return Object.keys(files).sort((x, y) => (x < y ? -1 : x > y ? 1 : 0));
}

function readLoaded(body: unknown): LoadedFiles {
  const b = isObject(body) ? body : {};
  const raw = isObject(b.files) ? b.files : {};
  const files: FilesMap = {};
  for (const [p, t] of Object.entries(raw)) if (typeof t === "string") files[p] = t;
  const refusal = b.refusal === "code_off" || b.refusal === "code_paused" ? b.refusal : null;
  return {
    files,
    sha: typeof b.draft_files_sha256 === "string" ? b.draft_files_sha256 : null,
    writable: b.writable === true,
    refusal,
  };
}

export type LoadResult = { kind: "ok"; loaded: LoadedFiles } | { kind: "off" } | { kind: "failed"; message: string };

const filesUrl = (pkg: string) => `/api/studio/packages/${encodeURIComponent(pkg)}/files`;

/** Read the draft files. A 404 is "off": the gate is closed, or the app is not the member's. */
export async function loadFiles(pkg: string, fetchImpl: typeof fetch = fetch): Promise<LoadResult> {
  let res: Response;
  try {
    res = await fetchImpl(filesUrl(pkg));
  } catch {
    return { kind: "failed", message: FILES_READ_FAILED };
  }
  if (res.status === 404) return { kind: "off" };
  if (!res.ok) return { kind: "failed", message: FILES_READ_FAILED };
  return { kind: "ok", loaded: readLoaded(await res.json().catch(() => ({}))) };
}

/** The answer of one check PUT. The page shows none of them (G16c-2). */
export type CheckSendResult = "stored" | "refused" | "stale" | "invalid" | "failed" | "off";

/**
 * Send the compile result of one draft screen (G16c-2, `ai_studio_rows/G16.md`
 * acceptance 13). The body comes from `checkBody` of `draftScreens.ts`. The send
 * ledger of that file decides each send: a 403 (`code_off`, `code_paused`), a 404,
 * a 409 (`draft_changed`) and a 422 end it, and a fault ("failed") sends again
 * later. The body holds no file map. ⚠️ Its error lines can quote pieces of file
 * text, such as the code near an error, cleaned and capped by `checkBody`.
 */
export async function sendScreenCheck(pkg: string, body: CheckBody, fetchImpl: typeof fetch = fetch): Promise<CheckSendResult> {
  let res: Response;
  try {
    res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/files/check`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    return "failed";
  }
  if (res.ok) return "stored";
  if (res.status === 404) return "off";
  if (res.status === 403) return "refused";
  if (res.status === 409) return "stale";
  if (res.status === 422 || res.status === 413) return "invalid";
  return "failed";
}

export type SaveFilesResult =
  | { kind: "saved"; loaded: LoadedFiles }
  | { kind: "refused"; code: CodeRefusal; message: string }
  | { kind: "stale"; message: string }
  /** CE-3a. The save touched a module file. Nothing was saved, and the edit stays. */
  | { kind: "module_read_only"; message: string }
  | { kind: "invalid"; message: string }
  | { kind: "failed"; message: string }
  | { kind: "off" };

/**
 * A sentence of the server, safe to show. The server never echoes file text, and this makes it a
 * rule of the client too: a sentence that holds a file body or a path (6 characters or more) is
 * replaced with a fixed one. A path of 5 characters or less is no secret, and a sentence may hold it by chance.
 */
export function safeSentence(message: string | null, files: FilesMap): string {
  const said = (message ?? "").trim();
  if (!said) return FILES_REFUSED;
  const echoes = Object.entries(files).some(([p, t]) => (p.length >= 6 && said.includes(p)) || (t.trim().length >= 6 && said.includes(t.trim())));
  return echoes ? FILES_REFUSED : said.slice(0, 300);
}

function firstError(body: unknown): string | null {
  const detail = isObject(body) ? body.detail : null;
  const errors = isObject(detail) && Array.isArray(detail.errors) ? detail.errors : [];
  const first = errors.find(isObject);
  const m = first && typeof first.message === "string" ? first.message.trim() : "";
  return m || serverMessage(body);
}

/** Save the whole map. `basedOn` is the hash that the read gave, and null for a draft with no files. */
export async function saveFiles(
  pkg: string, files: FilesMap, basedOn: string | null, fetchImpl: typeof fetch = fetch,
): Promise<SaveFilesResult> {
  const url = basedOn ? `${filesUrl(pkg)}?based_on=${encodeURIComponent(basedOn)}` : filesUrl(pkg);
  let res: Response;
  try {
    res = await fetchImpl(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(files) });
  } catch {
    return { kind: "failed", message: FILES_SAVE_FAILED };
  }
  if (res.status === 404) return { kind: "off" };
  const body: unknown = await res.json().catch(() => ({}));
  if (res.status === 403) {
    const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
    const code: CodeRefusal = detail.code === "code_paused" ? "code_paused" : "code_off";
    return { kind: "refused", code, message: STUDIO_CODE_ERRORS[code] };
  }
  if (res.status === 409) {
    const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
    if (detail.code === "module_read_only") return { kind: "module_read_only", message: safeSentence(serverMessage(body), files) };
    return { kind: "stale", message: FILES_CHANGED };
  }
  if (res.status === 422) return { kind: "invalid", message: safeSentence(firstError(body), files) };
  if (res.status === 413) return { kind: "failed", message: FILES_BIG };
  if (res.status === 503) return { kind: "failed", message: FILES_BUSY };
  if (!res.ok) return { kind: "failed", message: FILES_SAVE_FAILED };
  return { kind: "saved", loaded: readLoaded(body) };
}

/** The words of the three questions of the Files tab. They say what happens, and that it is a draft. */
export function filesAsk(kind: "delete" | "clear" | "revert", count: number, path?: string | null): { title: string; subject?: string; body: string; confirm: string; cancel: string } {
  if (kind === "delete") {
    return {
      title: "Delete this file?", subject: path ?? undefined, confirm: "Delete", cancel: "Keep it",
      body: "The file leaves the draft when you press Save. The live app keeps its files until you publish. Nothing brings the file back after you save.",
    };
  }
  if (kind === "clear") {
    const n = count === 1 ? "1 file" : `${count} files`;
    return {
      title: "Clear all files?", confirm: "Clear all files", cancel: "Keep them",
      body: `This removes ${n} from the draft and saves the empty draft at once. The live app keeps its files until you publish. Nothing brings the files back.`,
    };
  }
  return {
    title: "Revert your changes?", confirm: "Drop my changes", cancel: "Keep editing",
    body: "Revert drops your edits to the files and shows the stored files. Nothing brings your edits back.",
  };
}
