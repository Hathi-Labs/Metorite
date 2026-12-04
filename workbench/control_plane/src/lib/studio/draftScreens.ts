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
 * errors}`. It holds at most 20 errors, and each is cut at 300 characters. This
 * slice sends the result nowhere. G16c sends it to the gateway.
 *
 * The functions here are pure, so `draftScreens.test.ts` fences them. No line here
 * writes a storage API, a URL or a console line.
 */
import { STUDIO_CODE_ERRORS } from "./codeErrors";
import type { LoadResult } from "./draftFiles";
import type { ScreenCompileOutcome, ScreenFiles } from "./screenCompile";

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
