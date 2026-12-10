/**
 * The draft screens of a package, for the author compile (G16b-2, task 5072,
 * `ai_studio_rows/G16.md`).
 *
 * A screen is a file `screens/<Name>.tsx` of the draft files. The page
 * `/studio/screen-preview?pkg=<id>` draws one cell for each screen. The compile
 * map of a screen is each `.ts` and `.tsx` file outside `modules/`, with the
 * screen file as the entry. A file under `modules/` runs on the server, so it
 * never enters a compile map (decision D).
 *
 * L1b-2 D9 (task 5543, `ai_studio_rows/L1.md`). This module holds the ONE path
 * rule of a screen on the client: {@link isScreenSource}, {@link compileMap} and
 * {@link screenEntry}. The draft preview and the `code` cell of an app page
 * (`screenFiles.ts`) both read it. The gateway twin is
 * `packages_store.is_screen_source`, which the approve and the viewer read use.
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
import type { CheckSendResult, LoadResult, LoadedFiles } from "./draftFiles";
import { isSourceFile } from "./filePaths";
import type { ScreenCompileOutcome, ScreenFiles } from "./screenCompile";
import { SOURCE_FACT_ERRORS } from "./screenErrors";

/** The path shape of a screen, in the words of the page. */
export const SCREEN_PATH_SHAPE = "screens/<name>/index.tsx";

/**
 * A screen file. STU-CF-R2: two shapes, as `SCREEN_PATH` of `screen_checks.py`. The folder screen
 * `screens/<name>/index.tsx` is the one that a `code` view names. The flat screen `screens/<Name>.tsx`
 * is the screen of G16b-2. A name is letters, digits, `_` or `-`.
 */
const SCREEN_PATH = /^screens\/(?:[A-Za-z0-9_][A-Za-z0-9_-]*\.tsx|[A-Za-z0-9_][A-Za-z0-9_-]*\/index\.tsx)$/;
/** STU-LAND (task 5554): main's one shape, for an org off STUDIO_CODE_FIRST_ORGS. */
const FLAT_SCREEN_PATH = /^screens\/[A-Za-z0-9_][A-Za-z0-9_-]*\.tsx$/;
/** Main's words of the screen shape. */
export const FLAT_SCREEN_PATH_SHAPE = "screens/<Name>.tsx";

/** The most errors that one result holds. */
export const MAX_CHECK_ERRORS = 20;

/** The most characters of one error. */
export const CHECK_ERROR_CHARS = 300;

/** True for a path under `modules/`, in any case. A module file runs on the server. */
export function isUnderModules(path: string): boolean {
  return path.split("/")[0].toLowerCase() === "modules";
}

/**
 * True for a file that a screen compiles (L1b-2 D9): a source file of `isSourceFile`
 * (`filePaths.ts`, each path rule of a draft file) with no segment that starts with `.`. The
 * compiler refuses such a segment (`PATH_RE` of `screenCompile.ts`), and one such file would fail
 * the whole map. So such a file is approved and hashed, and it never runs. The gateway twin is
 * `packages_store.is_screen_source`, and `tests/fixtures/studio_screen_source_cases.json` pins both.
 */
export function isScreenSource(path: unknown): boolean {
  return isSourceFile(path) && !(path as string).split("/").some((part) => part.startsWith("."));
}

/** The screen files of a draft, sorted. */
export function draftScreenPaths(files: Readonly<Record<string, string>>, folder = true): string[] {
  const shape = folder ? SCREEN_PATH : FLAT_SCREEN_PATH;
  return Object.keys(files)
    .filter((p) => shape.test(p))
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
}

/** The name of a screen: `screens/Visits.tsx` and `screens/Visits/index.tsx` give `Visits`. */
export function screenName(path: string): string {
  return path.replace(/^screens\//, "").replace(/\/index\.tsx$/, "").replace(/\.tsx$/, "");
}

/**
 * The files and the entry of one compile. A folder screen compiles its own folder with the entry `index.tsx`
 * (STU-CF-R2, and the outside kit of STU-STORE-3). A flat screen compiles the map of the draft (`compileMap`).
 *
 * STU-LAND (task 5554): `CodeScreenCell` compiles the whole map of the draft with the path as the entry
 * (`screenFiles.screenSource`, L1b-2 D9). So a folder screen that passes this check also draws in the cell.
 * A folder screen that imports a file outside its folder fails this check and still draws in the cell. The
 * check is the stricter of the two, and `draftScreens.test.ts` holds that direction.
 */
export function screenSource(files: Readonly<Record<string, string>>, entry: string): { files: ScreenFiles; entry: string } {
  const folder = entry.match(/^screens\/([^/]+)\/index\.tsx$/);
  if (!folder) return { files: compileMap(files), entry };
  const prefix = `screens/${folder[1]}/`;
  const out: Record<string, string> = {};
  for (const [p, t] of Object.entries(files)) if (p.startsWith(prefix)) out[p.slice(prefix.length)] = t;
  return { files: Object.freeze(out), entry: "index.tsx" };
}

/**
 * The compile map of a set of files: each text of {@link isScreenSource}. One map serves each
 * screen. `AGENTS.md`, `listing.json`, a module file and a value that is not text stay out (L1b-2 D9).
 */
export function compileMap(files: Readonly<Record<string, unknown>>): ScreenFiles {
  const out: Record<string, string> = {};
  for (const [p, t] of Object.entries(files)) if (typeof t === "string" && isScreenSource(p)) out[p] = t;
  return Object.freeze(out);
}

/**
 * The entry of the screen `name` of a `code` view in a compile map, or null (L1b-2 D9). The
 * entry is `screens/<Name>.tsx`. The `screen` of a view is lower case (L1b D1), so the match
 * ignores the case of the letters. The gateway refuses two paths that differ only in case, so one
 * name finds one file at most. A map with no such file keeps the old shape
 * `screens/<name>/index.tsx`. The rest of the map is the compile map of the screen in both shapes.
 */
export function screenEntry(files: ScreenFiles, name: string): string | null {
  if (!name) return null;
  const want = `screens/${name}.tsx`.toLowerCase();
  const found = Object.keys(files).find((p) => SCREEN_PATH.test(p) && p.toLowerCase() === want);
  if (found) return found;
  const old = `screens/${name}/index.tsx`;
  return Object.hasOwn(files, old) ? old : null;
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
/** Main's line, for an org off STUDIO_CODE_FIRST_ORGS (STU-LAND, task 5554). */
export const FLAT_NO_SCREEN_LINE = `This draft has no screen. A screen is a file ${FLAT_SCREEN_PATH_SHAPE} of the draft files.`;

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
export function draftPageState(pkg: DraftPackageRead, read: LoadResult | undefined, codeFirst = true): DraftPageState {
  if (pkg.failed) return { kind: "package_failed" };
  if (!pkg.access) return { kind: "loading" };
  if (pkg.access === "viewer") return { kind: "viewer" };
  if (!read) return { kind: "loading" };
  if (read.kind === "off") return { kind: "not_found", message: DRAFT_NOT_FOUND_LINE };
  if (read.kind === "failed") return { kind: "read_failed", message: read.message };
  if (read.loaded.refusal === "code_paused") return { kind: "paused", message: STUDIO_CODE_ERRORS.code_paused };
  const screens = draftScreenPaths(read.loaded.files, codeFirst);
  if (screens.length) return { kind: "screens", screens };
  return { kind: "no_screens", message: codeFirst ? NO_SCREEN_LINE : FLAT_NO_SCREEN_LINE };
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

/** The body of `PUT .../files/check`: one result of one screen, with its exact seven keys. */
export interface CheckBody {
  /**
   * STU-CF-R3. True only when the screen compiled, mounted, painted text with no runtime error. A body with
   * `ok` true and `rendered` false cannot exist: `ok` waits for the paint.
   */
  rendered?: boolean;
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
    rendered: false,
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

// ─── the send ledger: once, again after a fault, and again before the TTL ───

/**
 * The page sends a stored result again after this many ms, so the gateway hash
 * (TTL `CHECK_SECONDS`, 7200 s) never ends while an open tab holds the same draft.
 */
export const CHECK_RESEND_MS = 90 * 60_000;

/** The waits after a failed send (a 503 or a lost network): 10 s, 30 s, 1 min, 2 min, then 5 min each. */
export const CHECK_RETRY_MS: readonly number[] = [10_000, 30_000, 60_000, 120_000, 300_000];

/** What the page knows of one send. `final` is a 403, a 404, a 409 or a 422: never sent again. */
export interface SentCheck {
  body: CheckBody;
  state: "pending" | "stored" | "failed" | "final";
  /** The time of the last answer, in ms. */
  at: number;
  /** The failed sends in a row. */
  fails: number;
}

/** Each send of the page, by {@link sentKey}. A value: each change gives a new map. */
export type CheckLedger = ReadonlyMap<string, SentCheck>;

export const NO_SENDS: CheckLedger = new Map();

/** The wait after `fails` failed sends in a row. */
export function retryWait(fails: number): number {
  return CHECK_RETRY_MS[Math.min(Math.max(fails, 1), CHECK_RETRY_MS.length) - 1];
}

/**
 * A new result. The page sends it when the ledger has no send of its key, and the
 * send is then pending. A key that the ledger knows sends nothing here: a pending
 * send waits for its answer, and {@link dueChecks} owns each send again.
 */
export function offerCheck(ledger: CheckLedger, body: CheckBody): { ledger: CheckLedger; send: boolean } {
  const key = sentKey(body);
  if (ledger.has(key)) return { ledger, send: false };
  const next = new Map(ledger);
  next.set(key, { body, state: "pending", at: 0, fails: 0 });
  return { ledger: next, send: true };
}

/** The answer of one send. A 403, a 404, a 409 and a 422 are final. A fault counts one more failure. */
export function answerCheck(ledger: CheckLedger, key: string, answer: CheckSendResult, now: number): CheckLedger {
  const had = ledger.get(key);
  if (!had) return ledger;
  const next = new Map(ledger);
  if (answer === "stored") next.set(key, { ...had, state: "stored", at: now, fails: 0 });
  else if (answer === "failed") next.set(key, { ...had, state: "failed", at: now, fails: had.fails + 1 });
  else next.set(key, { ...had, state: "final", at: now });
  return next;
}

/**
 * The sends that are due at `now` for the read with the hash `sha`, and the ledger
 * with each of them pending. A failed send is due after {@link retryWait}. A stored
 * send is due after {@link CHECK_RESEND_MS}. A pending or final send is never due.
 * A send of another hash leaves the ledger. The caller calls this only while the
 * read says writable, with no refusal, and the tab shows.
 */
export function dueChecks(ledger: CheckLedger, sha: string, now: number): { ledger: CheckLedger; due: CheckBody[] } {
  const next = new Map<string, SentCheck>();
  const due: CheckBody[] = [];
  for (const [key, sent] of ledger) {
    if (sent.body.based_on !== sha) continue;
    const wait = sent.state === "failed" ? retryWait(sent.fails) : sent.state === "stored" ? CHECK_RESEND_MS : null;
    if (wait !== null && now - sent.at >= wait) {
      due.push(sent.body);
      next.set(key, { ...sent, state: "pending" });
    } else next.set(key, sent);
  }
  return { ledger: due.length || next.size !== ledger.size ? next : ledger, due };
}

/** STU-CF-R2: how long the frame of a screen runs, after its load, before the page calls the screen `ok`. */
export const RUNTIME_SETTLE_MS = 2_500;

/** The most runtime error lines in one result. The view walk writes a few lines for each view (task 5761). */
export const MAX_RUNTIME_LINES = 12;

/**
 * STU-CF-R3. How long after its load a frame has to report its first paint. A frame that says nothing in
 * this time is a blank screen: the result is not `ok`.
 */
export const RENDER_WAIT_MS = 8_000;

/** A blank or crashed frame sends its result after this. The error that says why, and in which view, comes just after it. */
export const BLANK_SETTLE_MS = 1_200;

/** The words of a screen that never painted, for a member who reads the check lines. */
export const NO_PAINT_LINE = "The screen did not paint within 8 seconds.";

/**
 * The box of the hidden frames of the render check (task 5554, round 2). It stays INSIDE the window, behind
 * the page and transparent. Chrome does not draw a cross-origin frame that is off screen, and a sandboxed
 * frame is cross-origin. So a frame at -10000px got no animation frame, never reported its paint, and every
 * screen read as blank. A screen with a canvas, such as 3D, needs a real size to draw.
 */
export const CHECK_FRAME_BOX = "pointer-events-none fixed bottom-0 right-0 -z-10 h-[480px] w-[720px] overflow-hidden opacity-0";

/**
 * The body of a result that holds the verdict of the first paint (STU-CF-R3). `painted` true keeps a body that
 * compiled as `ok` and sets `rendered`. `painted` false makes it not `ok` and adds one line with the reason. A body
 * that did not compile stays as it is.
 */
export function withRender(body: CheckBody, painted: boolean, note?: string): CheckBody {
  if (!body.ok) return body;
  if (painted) return { ...body, rendered: true };
  const line = cleanCheckLine(`${body.entry}:1:1 render error: ${(note ?? "").replace(/\s+/g, " ").trim() || NO_PAINT_LINE}`);
  return { ...body, ok: false, rendered: false, errors: [line] };
}

/**
 * The body of a result that also holds the runtime errors of the frame (STU-CF-R2). A screen that throws,
 * rejects a promise or logs `console.error` is not `ok`. The lines keep the six keys of the body, and each line
 * loses its hidden characters and is cut. No line: the body stays as it is.
 */
export function withRuntimeErrors(body: CheckBody, messages: readonly string[]): CheckBody {
  const lines = messages
    .map((m) => cleanCheckLine(`${body.entry}:1:1 runtime error: ${m.replace(/\s+/g, " ").trim()}`))
    .filter((l) => l.trim() !== "")
    .slice(0, MAX_RUNTIME_LINES);
  if (!lines.length) return body;
  const errors = [...body.errors, ...lines].slice(0, MAX_CHECK_ERRORS);
  return { ...body, ok: false, rendered: false, errors };
}

/** A new body for a key that the ledger holds: a runtime error that came after the first send. The send is pending. */
export function replaceCheck(ledger: CheckLedger, body: CheckBody): CheckLedger {
  const next = new Map(ledger);
  next.set(sentKey(body), { body, state: "pending", at: 0, fails: 0 });
  return next;
}

/**
 * What the check frame of one screen has seen (`DraftScreenChecker`): the compile verdict, the verdict of the first
 * paint, the runtime errors of the frame, and whether a body went out. A new draft hash starts a new probe.
 */
export interface ProbeSeen {
  outcome: ScreenCompileOutcome | null;
  render: { painted: boolean; note: string } | null;
  runtime: readonly string[];
  sent: boolean;
}

/** A probe that has seen nothing. */
export const PROBE_START: ProbeSeen = Object.freeze({ outcome: null, render: null, runtime: Object.freeze([]) as readonly string[], sent: false });

/**
 * A console event of the check frame. An error joins the runtime errors, at most `MAX_RUNTIME_LINES`. After a body
 * went out, the error goes out at once (`resend`), so it replaces a stored ok of the same draft hash. Before that,
 * the timer of the paint sends it. Each other level changes nothing.
 */
export function probeConsole(seen: ProbeSeen, e: { level: string; message: string }): { seen: ProbeSeen; resend: boolean } {
  if (e.level !== "error" || seen.runtime.length >= MAX_RUNTIME_LINES) return { seen, resend: false };
  return { seen: { ...seen, runtime: [...seen.runtime, e.message] }, resend: seen.sent };
}

/**
 * The body that the check frame sends now: the compile verdict, the paint verdict and the runtime errors. A frame
 * that never reported a paint counts as a blank screen, so an ok always holds a paint. Null before the compile answers.
 */
export function probeBody(seen: ProbeSeen, entry: string, basedOn: string, notes: readonly string[]): CheckBody | null {
  if (!seen.outcome) return null;
  // The outcome of a folder screen names `index.tsx`. The body names the path of the draft.
  const base = checkBody(entry, basedOn, { ...seen.outcome, entry });
  if (!base) return null;
  const render = seen.render ?? { painted: false, note: "" };
  return withRuntimeErrors(withRender(base, render.painted, render.note), [...notes, ...seen.runtime]);
}

/**
 * The ledger move of a body of the check frame. A first body is offered, so one key goes out once. A body that a later
 * runtime error made (`again`) replaces the body that this page sent for the same key, and it always goes out.
 */
export function reportCheck(ledger: CheckLedger, body: CheckBody, again: boolean): { ledger: CheckLedger; send: boolean } {
  if (again) return { ledger: replaceCheck(ledger, body), send: true };
  // A first body for a key that holds ANOTHER body: the manifest changed (sample rows, action names) while the
  // files hash stayed. The new result replaces the stored one. The same body for the same key sends nothing.
  const held = ledger.get(sentKey(body));
  if (held && JSON.stringify(held.body) !== JSON.stringify(body)) return { ledger: replaceCheck(ledger, body), send: true };
  return offerCheck(ledger, body);
}

/** The browser parts of the poll, passed in so a test can drive the timer and the tab. */
export interface DraftPollParts {
  /** Read the draft files again. */
  read: () => void;
  /** Each tick while the tab shows, also over a read in flight: the page sends each due check. */
  tick?: () => void;
  /** True while a read is in flight. The poll then skips a tick, so no two reads overlap. */
  busy: () => boolean;
  doc: { visibilityState: string };
  setIntervalFn: (fn: () => void, ms: number) => ReturnType<typeof setInterval>;
  clearIntervalFn: (handle: ReturnType<typeof setInterval>) => void;
  /** The period in ms. Default: {@link DRAFT_POLL_MS}. The IDE reads faster while Mira builds. */
  ms?: number;
}

/**
 * Read the draft files again each {@link DRAFT_POLL_MS} while the tab shows, and
 * never while a read is in flight. The returned function removes the timer.
 */
export function startDraftPoll(p: DraftPollParts): () => void {
  const timer = p.setIntervalFn(() => {
    if (p.doc.visibilityState !== "visible") return;
    p.tick?.();
    if (!p.busy()) p.read();
  }, p.ms ?? DRAFT_POLL_MS);
  return () => p.clearIntervalFn(timer);
}
