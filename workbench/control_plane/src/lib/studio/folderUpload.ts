/**
 * Upload an app folder as a .zip (STORE-2, task 5573, `ai_studio.md` §6.8).
 *
 * The browser reads the zip, and the server never parses one. This file holds
 * every rule of the upload, so `BuildAppDialog.tsx` only draws what it decides:
 *
 * 1. `readAppFolder` reads the zip through the one zip reader
 *    (`src/lib/zipRead.ts`) with the limits of an upload. It refuses, with
 *    words and no network call: a duplicate entry name, more than 2,500 entries,
 *    more than 6 MiB compressed or uncompressed, an entry whose real size is
 *    not its declared size, text that is not UTF-8, and no `app.json` at the
 *    root or under one common top folder. It drops the files of the desktop
 *    (`__MACOSX/`, `.DS_Store`, `Thumbs.db`, `desktop.ini`) and lists each
 *    one. It drops nothing else.
 * 2. `checkFolder` sends the whole folder to `POST /api/studio/folder/check`,
 *    the check of the ONE-5 push. It writes nothing.
 * 3. `createFromFolder` sends `{name, files}` to `POST /api/studio/packages/tree`,
 *    which makes a new private draft through the same join and store call.
 *
 * Each answer of the server has its own plain words (`uploadRefusal`).
 * Fence: `folderUpload.test.ts`.
 */
import {
  ZipDamaged,
  ZipTooManyEntries,
  listZipEntries,
  streamZipEntries,
  zipEntryPath,
} from "@/lib/zipRead";

/** The most entries in an uploaded zip, folders included. */
export const MAX_UPLOAD_ENTRIES = 2500;
/** The most bytes of the zip file itself. */
export const MAX_UPLOAD_ZIP_BYTES = 6 * 1024 * 1024;
/** The most bytes of all the files together, once read. */
export const MAX_UPLOAD_TOTAL_BYTES = 6 * 1024 * 1024;
/** The longest name of a new app (`MAX_FOLDER_NAME_CHARS` of the route). */
export const MAX_APP_NAME = 120;

/** The root file of an app folder. */
export const APP_FILE = "app.json";

/** The words of the upload path. One place, so a test can read them. */
export const UPLOAD_WORDS = {
  step:
    "Zip the files of one app: app.json, and the folders data/, pages/, workflows/ and skill/ that you have. " +
    "AGENTS.md and other .ts and .tsx files may go too. Remove every other file, such as README.md, package.json " +
    "and the files of the kit. The zip may be 6 MB at most. Studio reads it here, checks it, and saves it as a new private draft.",
  tooBig: "The zip is over 6 MB. The limit for one upload is 6 MB. Nothing was sent.",
  tooMany: `The zip has more than ${MAX_UPLOAD_ENTRIES} entries. The limit is ${MAX_UPLOAD_ENTRIES}. Nothing was sent.`,
  notZip: "This file is not a zip that can be read. Nothing was sent.",
  damaged: "This zip is damaged and cannot be read. Nothing was sent.",
  totalOver: "The files are over 6 MB when they are read. The limit for one upload is 6 MB. Nothing was sent.",
  noApp:
    "The zip has no app.json at its root, or in one folder that holds every file. Zip the app folder itself, then upload it again. Nothing was sent.",
  empty: "The zip holds no files. Nothing was sent.",
} as const;

/** A refusal in the browser, with words for the member. Nothing went to the server. */
export class FolderRefusal extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FolderRefusal";
  }
}

/** The folder of an app, read from a zip. */
export interface AppFolder {
  /** Each file of the folder, by its path from the folder root. */
  files: Record<string, string>;
  /** The desktop files that the read dropped, by their path in the zip. */
  dropped: string[];
  /** The one top folder that the read took away, or null. */
  stripped: string | null;
  /** The name of the app, for the name field: `app.json`'s name, the top folder or the file name. */
  suggestedName: string;
}

/** A file that a desktop adds to a zip, and that no app holds. */
export function isDesktopFile(path: string): boolean {
  if (path.startsWith("__MACOSX/") || path.includes("/__MACOSX/")) return true;
  const base = path.slice(path.lastIndexOf("/") + 1);
  return base === ".DS_Store" || base === "Thumbs.db" || base === "desktop.ini";
}

function quoted(path: string): string {
  return path.length > 60 ? `"${path.slice(0, 57)}..."` : `"${path}"`;
}

/**
 * Read an app folder from the bytes of a zip. Throws `FolderRefusal` for each
 * refusal of point 3 of the upload contract. `fileName` is the name of the
 * picked file, for the suggested app name.
 */
export async function readAppFolder(data: Uint8Array, fileName = ""): Promise<AppFolder> {
  if (data.length > MAX_UPLOAD_ZIP_BYTES) throw new FolderRefusal(UPLOAD_WORDS.tooBig);

  // Pass 1 of the one reader: the central directory, nothing inflated.
  let declared: Awaited<ReturnType<typeof listZipEntries>>;
  try {
    declared = await listZipEntries(data, MAX_UPLOAD_ENTRIES);
  } catch (err) {
    throw new FolderRefusal(err instanceof ZipTooManyEntries ? UPLOAD_WORDS.tooMany : UPLOAD_WORDS.notZip);
  }

  // The names: each safe, and each once. Two entries with one name are one
  // file twice, and the read cannot know which one the member means.
  const seen = new Set<string>();
  const pathOf = new Map<string, string>();
  const dropped: string[] = [];
  const wanted = new Set<string>();
  let total = 0;
  for (const { name, size } of declared) {
    const safe = zipEntryPath(name);
    if (!("path" in safe)) {
      throw new FolderRefusal(
        safe.unsafe === "leaves"
          ? `The zip has an entry that leaves its folder (${quoted(name)}). Nothing was sent.`
          : `The zip has an entry with a path that is not allowed (${quoted(name.replace(/\0/g, ""))}). Nothing was sent.`,
      );
    }
    const path = safe.path;
    // A plain object cannot hold this name, so the file would go with no word.
    if (path.split("/").includes("__proto__")) {
      throw new FolderRefusal(`The zip has an entry with a path that is not allowed (${quoted(path)}). Nothing was sent.`);
    }
    if (seen.has(path)) {
      throw new FolderRefusal(`The zip holds ${quoted(path)} two times. Remove one, then upload again. Nothing was sent.`);
    }
    seen.add(path);
    if (path === "" || path.endsWith("/")) continue;
    if (isDesktopFile(path)) {
      dropped.push(path);
      continue;
    }
    total += size;
    if (total > MAX_UPLOAD_TOTAL_BYTES) throw new FolderRefusal(UPLOAD_WORDS.totalOver);
    pathOf.set(name, path);
    wanted.add(name);
  }
  if (wanted.size === 0) throw new FolderRefusal(UPLOAD_WORDS.empty);

  // Pass 2: stream the kept files. The stream ignores the declared size.
  const sizeOf = new Map(declared.map((d) => [d.name, d.size]));
  let read: Awaited<ReturnType<typeof streamZipEntries>>;
  try {
    read = await streamZipEntries(data, wanted, sizeOf, {
      maxFileBytes: MAX_UPLOAD_TOTAL_BYTES,
      maxTotalBytes: MAX_UPLOAD_TOTAL_BYTES,
    });
  } catch (err) {
    throw new FolderRefusal(err instanceof ZipDamaged ? UPLOAD_WORDS.damaged : UPLOAD_WORDS.notZip);
  }
  if (read.over !== null) throw new FolderRefusal(UPLOAD_WORDS.totalOver);
  if (read.lied.length > 0) {
    const l = read.lied[0];
    throw new FolderRefusal(
      `${quoted(pathOf.get(l.name) ?? l.name)} declares ${l.declared} bytes and holds ${l.real}. The zip may be damaged. Nothing was sent.`,
    );
  }

  // The list of the zip and its entries must agree, or the member would save a folder that differs
  // from the one their zip tool shows.
  if (read.unmatched.length > 0) {
    const name = read.unmatched[0];
    throw new FolderRefusal(
      `The zip does not agree with its own list at ${quoted(pathOf.get(name) ?? name)}. Make the zip again. Nothing was sent.`,
    );
  }

  // Each file is UTF-8 text. A decoder in fatal mode refuses a bad byte, and never puts a mark in its place.
  const decoder = new TextDecoder("utf-8", { fatal: true });
  const raw: Record<string, string> = {};
  for (const { name, bytes } of read.entries) {
    const path = pathOf.get(name) ?? name;
    try {
      raw[path] = decoder.decode(bytes);
    } catch {
      throw new FolderRefusal(
        `${quoted(path)} is not UTF-8 text. An app folder holds text files only. Remove the file or save it as UTF-8. Nothing was sent.`,
      );
    }
  }

  const { files, stripped } = rootFolder(raw);
  return { files, dropped, stripped, suggestedName: suggestName(files, stripped, fileName) };
}

/**
 * The folder root. With `app.json` at the root, the paths stay. Else, when
 * every file is under one top folder that holds `app.json`, that folder goes.
 * Else the zip is no app folder.
 */
export function rootFolder(raw: Record<string, string>): { files: Record<string, string>; stripped: string | null } {
  const paths = Object.keys(raw);
  if (paths.includes(APP_FILE)) return { files: raw, stripped: null };
  const tops = new Set(paths.map((p) => (p.includes("/") ? p.slice(0, p.indexOf("/")) : "")));
  const [top] = [...tops];
  if (tops.size !== 1 || !top || !paths.includes(`${top}/${APP_FILE}`)) throw new FolderRefusal(UPLOAD_WORDS.noApp);
  const files: Record<string, string> = {};
  for (const p of paths) files[p.slice(top.length + 1)] = raw[p];
  return { files, stripped: top };
}

/** The name for the name field. The member can change it before the save. */
export function suggestName(files: Record<string, string>, stripped: string | null, fileName: string): string {
  try {
    const app = JSON.parse(files[APP_FILE] ?? "") as { name?: unknown };
    if (typeof app.name === "string" && app.name.trim()) return app.name.trim().slice(0, MAX_APP_NAME);
  } catch {
    // A bad app.json shows in the problems of the check. The name comes from elsewhere.
  }
  const fallback = stripped ?? fileName.replace(/\.zip$/i, "");
  return fallback.trim().slice(0, MAX_APP_NAME);
}

// ── The server ────────────────────────────────────────────────────────────

/** One problem of the check, placed in the folder. `file` and `line` may be null. */
export interface FolderProblem {
  file: string | null;
  line: number | null;
  path?: string;
  message: string;
  code?: string;
}

/** What a save adds and skips (`record_actions` of the route). */
export interface RecordActions {
  added: string[];
  skipped: unknown[];
}

/** The answer of `POST /studio/folder/check`. */
export interface FolderCheck {
  ok: boolean;
  problems: FolderProblem[];
  otherPaths: string[];
  recordActions: RecordActions;
}

/** Why the server did not take a check or a save. Each kind has its own words. */
export type UploadRefusal =
  | { kind: "off"; message: string }
  | { kind: "too-large"; message: string }
  | { kind: "problems"; message: string; problems: FolderProblem[] }
  | { kind: "path-collision"; message: string; path: string | null }
  | { kind: "module-read-only"; message: string }
  | { kind: "package-exists"; message: string; packageId: string | null }
  | { kind: "package-limit"; message: string }
  | { kind: "code-off"; message: string }
  | { kind: "code-paused"; message: string }
  | { kind: "network"; message: string }
  | { kind: "failed"; message: string };

export const ANSWER_WORDS = {
  off: "Upload of an app folder is not on for your organization. Ask an admin to turn it on.",
  tooLarge: "The folder is too large to send in one request. Remove a file, then upload again. Nothing was saved.",
  problems: "The folder has problems. Fix each one in your folder, then upload it again. Nothing was saved.",
  pathCollision: (path: string | null) =>
    `${path ? quoted(path) : "A path"} has no place in an app folder. Rename or remove it, then upload again. Nothing was saved.`,
  moduleReadOnly:
    "An upload cannot add files under logic/. Remove the logic/ folder from the zip, then upload again. Nothing was saved.",
  packageExists: "You already have a draft with the id in this app.json. Open that draft, or change the id and upload again.",
  packageLimit: "You hold the most apps that one member can hold. Delete an app that you do not use, then try again.",
  codeOff: "This folder holds code, and you have no code right. Ask an admin to turn code on for your group.",
  codePaused: "An admin stopped code for your organization. Ask an admin to turn it on again.",
  // No claim about the save: the server can have made the draft before the answer was lost.
  network: "Studio did not answer. Check your connection, then try again.",
  failed: "Studio could not take the folder. Nothing was saved. Try again.",
} as const;

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

function problemsOf(raw: unknown): FolderProblem[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(isObject).map((p) => ({
    file: typeof p.file === "string" ? p.file : null,
    line: typeof p.line === "number" ? p.line : null,
    path: typeof p.path === "string" ? p.path : undefined,
    message: typeof p.message === "string" ? p.message : "",
    code: typeof p.code === "string" ? p.code : undefined,
  }));
}

/** The plain words of a refused answer. `status` is the HTTP status, `body` the JSON. */
export function uploadRefusal(status: number, body: unknown): UploadRefusal {
  const detail = isObject(body) && isObject(body.detail) ? body.detail : isObject(body) ? body : {};
  const code = typeof detail.code === "string" ? detail.code : null;
  if (status === 404) return { kind: "off", message: ANSWER_WORDS.off };
  if (status === 413) return { kind: "too-large", message: ANSWER_WORDS.tooLarge };
  if (status === 422) {
    const problems = problemsOf(detail.errors);
    // A limit of the files (G8a) names no file. Its own sentence is the problem.
    if (problems.length === 0 && typeof detail.message === "string" && detail.message) {
      problems.push({ file: null, line: null, message: detail.message });
    }
    return { kind: "problems", message: ANSWER_WORDS.problems, problems };
  }
  if (status === 409) {
    if (code === "path_collision") {
      const path = typeof detail.path === "string" ? detail.path : null;
      return { kind: "path-collision", message: ANSWER_WORDS.pathCollision(path), path };
    }
    if (code === "module_read_only") return { kind: "module-read-only", message: ANSWER_WORDS.moduleReadOnly };
    if (code === "package_exists") {
      const id = typeof detail.package_id === "string" ? detail.package_id : null;
      return { kind: "package-exists", message: ANSWER_WORDS.packageExists, packageId: id };
    }
    if (code === "package_limit") return { kind: "package-limit", message: ANSWER_WORDS.packageLimit };
  }
  if (status === 403 && code === "code_off") return { kind: "code-off", message: ANSWER_WORDS.codeOff };
  if (status === 403 && code === "code_paused") return { kind: "code-paused", message: ANSWER_WORDS.codePaused };
  return { kind: "failed", message: ANSWER_WORDS.failed };
}

type Fetch = typeof fetch;

async function post(url: string, body: unknown, fetchImpl: Fetch): Promise<{ status: number; json: unknown } | null> {
  try {
    const res = await fetchImpl(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return { status: res.status, json: await res.json().catch(() => null) };
  } catch {
    return null;
  }
}

/** The answer of a check route, `POST /studio/folder/check` or `POST .../tree/check`. */
export function folderCheckOf(j: Record<string, unknown>): FolderCheck {
  const record = isObject(j.record_actions) ? j.record_actions : {};
  return {
    ok: j.ok === true,
    problems: problemsOf(j.problems),
    otherPaths: Array.isArray(j.other_paths) ? j.other_paths.filter((p): p is string => typeof p === "string") : [],
    recordActions: {
      added: Array.isArray(record.added) ? record.added.filter((a): a is string => typeof a === "string") : [],
      skipped: Array.isArray(record.skipped) ? record.skipped : [],
    },
  };
}

/**
 * Check the whole folder, and write nothing. A refusal comes back as
 * `{ok: false, refusal}`. A check with problems is still `{ok: true}`: the
 * server answered, and `check.ok` says whether a save may go.
 */
export async function checkFolder(
  files: Record<string, string>,
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true; check: FolderCheck } | { ok: false; refusal: UploadRefusal }> {
  const answer = await post("/api/studio/folder/check", { files }, fetchImpl);
  if (answer === null) return { ok: false, refusal: { kind: "network", message: ANSWER_WORDS.network } };
  if (answer.status !== 200 || !isObject(answer.json)) return { ok: false, refusal: uploadRefusal(answer.status, answer.json) };
  return { ok: true, check: folderCheckOf(answer.json) };
}

/** Make a new private draft from the whole folder. Answers the id of the new draft. */
export async function createFromFolder(
  name: string,
  files: Record<string, string>,
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true; packageId: string } | { ok: false; refusal: UploadRefusal }> {
  const answer = await post("/api/studio/packages/tree", { name, files }, fetchImpl);
  if (answer === null) return { ok: false, refusal: { kind: "network", message: ANSWER_WORDS.network } };
  if (answer.status === 201 && isObject(answer.json) && typeof answer.json.package_id === "string") {
    return { ok: true, packageId: answer.json.package_id };
  }
  return { ok: false, refusal: uploadRefusal(answer.status, answer.json) };
}

/**
 * The sentence of the store for a path that is not a .ts or a .tsx file
 * (G8a, `packages_store.check_draft_files`). It names no file.
 */
export const STORE_FILE_RULE = "Each file is a .ts or a .tsx file with a name.";

/** A path that the store keeps as an other path: a .ts or a .tsx file with a name. */
const CODE_FILE = /[^/]\.tsx?$/;

/** Two files of the Studio kit. A zip that holds them is the whole kit folder, not one app. */
const KIT_MARKS = ["SHA256SUMS", "schemas/app.schema.json"];

/** What the check panel says. Each list comes from the answer of the check, and nothing is dropped. */
export interface CheckView {
  /** The problems as lines. The G8a sentence goes when `notApp` names the files. */
  problems: string[];
  /** The other paths that the store refuses: an app folder cannot hold them. Empty when the check passed. */
  notApp: string[];
  /** The other paths that Studio keeps. Only a passed check names them. */
  kept: string[];
  /** True when the zip holds the files of the kit, so the member zipped the whole kit folder. */
  wholeKit: boolean;
}

export const CHECK_WORDS = {
  notApp: "An app folder cannot hold these files. Remove them from the zip, then choose it again:",
  wholeKit:
    "This zip holds the files of the kit. Zip only app.json and the folders data/, pages/, workflows/ and skill/ that you have.",
  kept: "Studio keeps these files, and the app does not read them:",
} as const;

/**
 * The words of a check (STORE-2 review F1). The server keeps an other path
 * (`studio_folder.other_paths`) in the draft, and the store then refuses each
 * one that is not a .ts or a .tsx file, with one sentence and no file. So a
 * failed check names those files here, and it never says that Studio keeps a
 * file. It reads nothing.
 */
export function checkView(check: FolderCheck): CheckView {
  if (check.ok) return { problems: [], notApp: [], kept: [...check.otherPaths], wholeKit: false };
  const notApp = check.otherPaths.filter((p) => !CODE_FILE.test(p));
  const named = notApp.length > 0;
  const problems = check.problems
    .filter((p) => !(named && p.file === null && p.message === STORE_FILE_RULE))
    .map(problemLine);
  return { problems, notApp, kept: [], wholeKit: KIT_MARKS.some((m) => notApp.includes(m)) };
}

/** One problem as one line: "pages/Home/index.tsx, line 4: the message". */
export function problemLine(p: FolderProblem): string {
  const where = p.file ? (p.line ? `${p.file}, line ${p.line}` : p.file) : null;
  return where ? `${where}: ${p.message}` : p.message;
}

/** The state of the upload path, one value at a time. */
export type UploadState =
  | { at: "idle" }
  | { at: "reading"; file: string }
  | { at: "refused"; file: string; message: string }
  | { at: "checking"; file: string; folder: AppFolder }
  | { at: "checked"; file: string; folder: AppFolder; check: FolderCheck }
  | { at: "answer"; file: string; folder: AppFolder | null; refusal: UploadRefusal };

/** The answer of one save. */
export type SaveAnswer = Awaited<ReturnType<typeof createFromFolder>>;

/**
 * What the answer of a save does (STORE-2 review F4 and F5). `here` is false
 * when the panel is gone (Escape or Back) or a newer zip was chosen: then the
 * answer opens no page and shows nothing. A made draft opens. A refusal is an
 * error beside the checked folder: the state stays `checked`, so the name
 * field stays and Save may run again. A retry after the server made the
 * draft answers 409 `package_exists` with the id of that draft, and the
 * panel offers to open it. The route takes no lock for the folder create, so
 * a retry that overlaps a first request that is still in the server is not
 * covered.
 */
export function afterSave(made: SaveAnswer, here: boolean): { open: string | null; error: UploadRefusal | null } {
  if (!here) return { open: null, error: null };
  return made.ok ? { open: made.packageId, error: null } : { open: null, error: made.refusal };
}

/** Save is on for a checked folder that passed, with a name, while no save runs. */
export function canSaveFolder(state: UploadState, name: string, saving: boolean): boolean {
  return state.at === "checked" && state.check.ok && name.trim().length > 0 && !saving;
}

/**
 * A save that runs once. A second call while the first is in flight, or after
 * it made a draft, gets the same promise and sends nothing (M3). A refused
 * save may run again, after the member changes the name.
 */
export function onceSave<A extends unknown[], T>(run: (...args: A) => Promise<T>): (...args: A) => Promise<T> {
  let made: Promise<T> | null = null;
  return (...args: A) => {
    if (made === null) {
      made = run(...args).then(
        (value) => {
          if (isObject(value) && value.ok === false) made = null;
          return value;
        },
        (err: unknown) => {
          made = null;
          throw err;
        },
      );
    }
    return made;
  };
}
