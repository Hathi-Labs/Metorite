/**
 * The draft screens of a package, for the author compile (G16b-2, task 5072,
 * `ai_studio_rows/G16.md`).
 *
 * A screen is a file `screens/<Name>.tsx` of the draft files. The page
 * `/studio/screen-preview?pkg=<id>` draws one cell for each screen. The compile
 * map of a screen is each draft file outside `modules/`, with the screen file as
 * the entry. A file under `modules/` runs on the server, so it never enters a
 * compile map (decision D).
 *
 * Each compile gives one {@link ScreenCheck}: `{based_on, compiler, runtime, ok,
 * errors}`. It holds at most 20 errors, and each is cut at 300 characters.
 *
 * G16c-2 (task 5162): the page sends each result to `PUT
 * /api/studio/packages/{id}/files/check` (`sendScreenCheck` of `draftFiles.ts`).
 * {@link checkBody} makes a body that the gateway rules of
 * `gateway/studio/screen_checks.py` accept, or gives null. The page reads the
 * draft files again each {@link DRAFT_POLL_MS} while the tab shows
 * ({@link startDraftPoll}).
 *
 * The functions here are pure, or take the browser parts as arguments, so
 * `draftScreens.test.ts` fences them. No line here writes a storage API, a URL or
 * a console line.
 */
import { STUDIO_CODE_ERRORS } from "./codeErrors";
import type { LoadResult, LoadedFiles } from "./draftFiles";
import type { ScreenCompileOutcome, ScreenFiles } from "./screenCompile";
import { SOURCE_FACT_ERRORS } from "./screenErrors";

/** The path shape of a screen, in the words of the page. */
export const SCREEN_PATH_SHAPE = "screens/<Name>.tsx";

/** A screen file: one name of letters, digits, `_` or `-`, directly under `screens/`. */
const SCREEN_PATH = /^screens\/[A-Za-z0-9_][A-Za-z0-9_-]*\.tsx$/;

/** The most errors that one result holds. */
export const MAX_CHECK_ERRORS = 20;

/** The most characters of one error. */
export const CHECK_ERROR_CHARS = 300;

/** True for a path under `modules/`, in any case. A module file runs on the server. */
export function isUnderModules(path: string): boolean {
  return path.split("/")[0].toLowerCase() === "modules";
}

/** The screen files of a draft, sorted. */
export function draftScreenPaths(files: Readonly<Record<string, string>>): string[] {
  return Object.keys(files)
    .filter((p) => SCREEN_PATH.test(p))
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
}

/** The name of a screen: `screens/Visits.tsx` gives `Visits`. */
export function screenName(path: string): string {
  return path.replace(/^screens\//, "").replace(/\.tsx$/, "");
}

/** The compile map of a draft: each file outside `modules/`. One map serves each screen of the draft. */
export function compileMap(files: Readonly<Record<string, string>>): ScreenFiles {
  const out: Record<string, string> = {};
  for (const [p, t] of Object.entries(files)) if (!isUnderModules(p)) out[p] = t;
  return Object.freeze(out);
}

/** The result of one compile of one screen (decision F). */
export interface ScreenCheck {
  /** The `draft_files_sha256` of the read that the compile used. */
  based_on: string | null;
  compiler: string;
  runtime: string | null;
  ok: boolean;
  errors: string[];
}

/** The result of a compile outcome, for the read with the hash `basedOn`. */
export function screenCheck(basedOn: string | null, outcome: ScreenCompileOutcome): ScreenCheck {
  const err = outcome.error;
  const lines = !err
    ? []
    : err.problems?.length
      ? err.problems.map((p) => `${p.file}:${p.line}:${p.column} ${p.text}`)
      : [`${outcome.entry}:1:1 ${err.code}: ${err.message}`];
  return {
    based_on: basedOn,
    compiler: outcome.compiler,
    runtime: outcome.runtime,
    ok: !err,
    errors: lines.slice(0, MAX_CHECK_ERRORS).map((l) => l.slice(0, CHECK_ERROR_CHARS)),
  };
}

/** The results of one read of the draft: its hash, and the result of each screen by its path. */
export interface ScreenChecks {
  based_on: string | null;
  results: Readonly<Record<string, ScreenCheck>>;
}

export const NO_CHECKS: ScreenChecks = Object.freeze({ based_on: null, results: Object.freeze({}) });

/** A read with a new hash drops each old result. A read with the same hash keeps them. */
export function checksForRead(state: ScreenChecks, basedOn: string | null): ScreenChecks {
  return state.based_on === basedOn ? state : { based_on: basedOn, results: {} };
}

/** Keep the result of one screen. A result of another read is dropped, and the state does not change. */
export function keepCheck(state: ScreenChecks, entry: string, check: ScreenCheck): ScreenChecks {
  if (check.based_on !== state.based_on) return state;
  return { based_on: state.based_on, results: { ...state.results, [entry]: check } };
}

// ─── the state of the page ─────────────────────────────────────────────────

/** The sentence of a draft with no screen. It names the path shape (acceptance 7). */
export const NO_SCREEN_LINE = `This draft has no screen. A screen is a file ${SCREEN_PATH_SHAPE} of the draft files.`;

/** The sentence of a files read that answered 404 (acceptance 5). */
export const DRAFT_NOT_FOUND_LINE = "The draft files of this app were not found.";

/** What the page knows of the package: its access, once it loaded. */
export interface DraftPackageRead {
  access?: "owner" | "viewer";
  failed: boolean;
}

/** True when the page may read the draft files: the package loaded, and the member owns it (acceptance 4). */
export function mayReadDraftFiles(pkg: DraftPackageRead): boolean {
  return !pkg.failed && pkg.access === "owner";
}

/** The one state of the page of `?pkg=`. Only `screens` compiles. */
export type DraftPageState =
  | { kind: "loading" }
  | { kind: "package_failed" }
  | { kind: "viewer" }
  | { kind: "not_found"; message: string }
  | { kind: "read_failed"; message: string }
  | { kind: "paused"; message: string }
  | { kind: "no_screens"; message: string }
  | { kind: "screens"; screens: string[] };

/**
 * The state of the page from the package read and the files read. A viewer and a
 * 404 compile nothing. `code_paused` compiles nothing (acceptance 9), and
 * `code_off` compiles: the author still checks a draft that no member may save.
 */
export function draftPageState(pkg: DraftPackageRead, read: LoadResult | undefined): DraftPageState {
  if (pkg.failed) return { kind: "package_failed" };
  if (!pkg.access) return { kind: "loading" };
  if (pkg.access === "viewer") return { kind: "viewer" };
  if (!read) return { kind: "loading" };
  if (read.kind === "off") return { kind: "not_found", message: DRAFT_NOT_FOUND_LINE };
  if (read.kind === "failed") return { kind: "read_failed", message: read.message };
  if (read.loaded.refusal === "code_paused") return { kind: "paused", message: STUDIO_CODE_ERRORS.code_paused };
  const screens = draftScreenPaths(read.loaded.files);
  return screens.length ? { kind: "screens", screens } : { kind: "no_screens", message: NO_SCREEN_LINE };
}

// ─── the check channel (G16c-2) ────────────────────────────────────────────

/** The page reads the draft files again after this many ms, while the tab shows (decision B). */
export const DRAFT_POLL_MS = 10_000;

/** The cap of a check body in bytes. The gateway refuses a larger body (`MAX_CHECK_BODY_BYTES`). */
export const MAX_CHECK_BODY_BYTES = 16 * 1024;

/** The `draft_files_sha256` of a read: 64 hexadecimal digits. */
const DRAFT_HASH = /^[0-9a-f]{64}$/;

/** A short version token. The same shape as `VERSION_TOKEN` of `screen_checks.py`. */
const VERSION_TOKEN = /^[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}$/;

/**
 * A superset of the characters that the strict rule of `acb_skills/hidden_text.py`
 * refuses: Default_Ignorable_Code_Point, category C, U+2800 and U+1D159. So each
 * joiner and each selector goes too. A new line, a tab and a carriage return stay.
 * The pattern is a string, because the TypeScript target refuses a `u` literal with `\p`.
 */
const HIDDEN_SOURCE = "[\\p{Default_Ignorable_Code_Point}\\p{Cc}\\p{Cf}\\p{Cs}\\p{Co}\\p{Cn}\\u2800\\u{1D159}]";
const KEPT_CONTROLS = new Set(["\n", "\t", "\r"]);

/** *text* with no character that the gateway calls hidden, cut at {@link CHECK_ERROR_CHARS} code points. */
export function cleanCheckLine(text: string): string {
  const clean = text.replace(new RegExp(HIDDEN_SOURCE, "gu"), (c) => (KEPT_CONTROLS.has(c) ? c : ""));
  return Array.from(clean).slice(0, CHECK_ERROR_CHARS).join("");
}

/** The body of `PUT .../files/check`: one result of one screen, with its exact six keys. */
export interface CheckBody {
  based_on: string;
  entry: string;
  compiler: string;
  runtime: string | null;
  ok: boolean;
  errors: string[];
}

/** The UTF-8 bytes of the body text that the page sends. */
export function checkBodyBytes(body: CheckBody): number {
  return new TextEncoder().encode(JSON.stringify(body)).length;
}

/**
 * The body of one result, or null when the page must send nothing.
 *
 * Null when the hash is not 64 hexadecimal digits, the entry is not a screen path,
 * or the compiler is not a version token. Null too for a failure that is not a
 * fact of the source (`compiler_slow`, `timeout`, `frame_left`): it tells nothing
 * of the code. A runtime that is not a version token is sent as null. Each error
 * loses its hidden characters and is cut at 300 code points. The page drops the
 * last errors until the body fits in {@link MAX_CHECK_BODY_BYTES}. So the gateway
 * never refuses the body by its shape (422 or 413).
 */
export function checkBody(entry: string, basedOn: string | null, outcome: ScreenCompileOutcome): CheckBody | null {
  if (!basedOn || !DRAFT_HASH.test(basedOn) || !SCREEN_PATH.test(entry)) return null;
  if (!VERSION_TOKEN.test(outcome.compiler)) return null;
  if (outcome.error && !SOURCE_FACT_ERRORS.has(outcome.error.code)) return null;
  const check = screenCheck(basedOn, outcome);
  let errors = check.errors.map(cleanCheckLine).filter((l) => l.trim() !== "");
  if (!check.ok && !errors.length) errors = [`${entry}:1:1 ${outcome.error?.code ?? "compile_failed"}`];
  const body: CheckBody = {
    based_on: basedOn,
    entry,
    compiler: outcome.compiler,
    runtime: outcome.runtime !== null && VERSION_TOKEN.test(outcome.runtime) ? outcome.runtime : null,
    ok: check.ok,
    errors: check.ok ? [] : errors,
  };
  while (body.errors.length > 1 && checkBodyBytes(body) > MAX_CHECK_BODY_BYTES) body.errors.pop();
  return checkBodyBytes(body) > MAX_CHECK_BODY_BYTES ? null : body;
}

/**
 * True when the gateway may store the results of this read: the member may write
 * code (`writable`, no `refusal`) and the draft has a hash. `code_off` and a
 * viewer send nothing (G16c-1 decision D).
 */
export function mayStoreChecks(loaded: LoadedFiles | null): boolean {
  return !!loaded && loaded.writable && loaded.refusal === null && !!loaded.sha && DRAFT_HASH.test(loaded.sha);
}

/** The key of "once per entry and draft hash". */
export function sentKey(body: CheckBody): string {
  return `${body.based_on}\n${body.entry}`;
}

/**
 * The read to keep after a new read. A failed read after a good one keeps the good
 * one, so a lost network on a timed read never swaps the cells for an error. A
 * 404 and a good read always win.
 */
export function keptRead(prev: LoadResult | undefined, next: LoadResult): LoadResult {
  return next.kind === "failed" && prev?.kind === "ok" ? prev : next;
}

/** The browser parts of the poll, passed in so a test can drive the timer and the tab. */
export interface DraftPollParts {
  /** Read the draft files again. */
  read: () => void;
  /** True while a read is in flight. The poll then skips a tick, so no two reads overlap. */
  busy: () => boolean;
  doc: { visibilityState: string };
  setIntervalFn: (fn: () => void, ms: number) => ReturnType<typeof setInterval>;
  clearIntervalFn: (handle: ReturnType<typeof setInterval>) => void;
}

/**
 * Read the draft files again each {@link DRAFT_POLL_MS} while the tab shows, and
 * never while a read is in flight. The returned function removes the timer.
 */
export function startDraftPoll(p: DraftPollParts): () => void {
  const timer = p.setIntervalFn(() => {
    if (p.doc.visibilityState === "visible" && !p.busy()) p.read();
  }, DRAFT_POLL_MS);
  return () => p.clearIntervalFn(timer);
}
