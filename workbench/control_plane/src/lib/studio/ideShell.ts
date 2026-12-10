/**
 * The rules of the one Studio IDE (STU-CF-R2, task 5548). Pure: no React and no I/O.
 *
 * Interaction: the member opens an app. The middle shows the app as it runs, and the left pane
 * shows its files. After a turn of Mira, each file that she added reads "new", and each file that
 * she changed reads "changed". The strip under the app says what the console and the compile said.
 * "Select" lets the member click a part of the app, and its name waits in Mira's composer.
 *
 * Each rule of those words is here, so `ideShell.test.ts` reads it with no DOM.
 */
import { draftScreenPaths, screenName, screenSource } from "./draftScreens";
import { shortTitle } from "./packageDraft";
import type { ScreenFiles } from "./screenCompile";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const count = (v: unknown): number => (Array.isArray(v) ? v.filter(isObject).length : 0);

// ── The bar ──

export const DRAFT_STATE = "Draft · only you";

/** The state pill of the bar: a draft is the member's own, and a published app names its version. */
export const stateLabel = (liveVersion: number | null): string => (liveVersion === null ? DRAFT_STATE : `Live v${liveVersion}`);

/**
 * True when the app has a test file (task 6001). The bar names tests only then: with none, "No tests yet" told the
 * member nothing to do. A test file is under `tests/`, or it ends in `.test.ts`, `.test.tsx`, `.spec.ts` or `.spec.tsx`.
 */
export function hasTests(paths: readonly string[]): boolean {
  return paths.some((p) => /^tests\//.test(p) || /\.(test|spec)\.tsx?$/.test(p));
}

/** No test runner exists yet, so the pill says so and counts nothing. */
export const NO_TESTS = "No tests yet";
export const NO_TESTS_HINT = "App tests come in a later release.";

/**
 * The name in the bar. A name that is only the first words of the ask (as an older "Build it" made
 * it) is not a name, so the bar shows the short title of the ask. Each other name shows as it is.
 */
export function cleanAppName(name: string, manifest: unknown): string {
  const shown = name.trim();
  const purpose = isObject(manifest) && typeof manifest.purpose === "string" ? manifest.purpose : "";
  const ask = purpose.replace(/^\s*build me an app:\s*/i, "").replace(/\s+/g, " ").trim();
  if (!shown) return "New app";
  const words = shown.split(" ").length;
  const chopped = words >= 4 && ask.length > shown.length && ask.toLowerCase().startsWith(shown.toLowerCase());
  return chopped ? shortTitle(purpose) : shown;
}

// ── The running app ──

/** One screen of the draft files, with the map that compiles it. */
export interface IdeScreen {
  name: string;
  /** The entry of the compile, a path of `files`. */
  entry: string;
  files: ScreenFiles;
  /** The draft file that holds the screen, for "open the code". */
  path: string;
}

/** The files that a compile takes. A draft can hold `AGENTS.md`, which is no code. */
const CODE_FILE = /\.(?:tsx|ts|jsx|js)$/;

/**
 * The screens of the draft files, by name (`draftScreens.ts` owns the shapes and the compile map of
 * each). Of two screens with one name, the first one stays.
 *
 * STU-LAND (task 5554): `codeFirst` is the fact of the org (`useStudioCodeFirstOn`). On it, both
 * shapes run: `screens/<Name>.tsx` and the folder `screens/<name>/index.tsx`. Off it, only main's
 * flat shape runs, as in `draftPageState` and in `screen_checks.py`.
 */
export function ideScreens(files: Readonly<Record<string, string>>, codeFirst: boolean): IdeScreen[] {
  const out: IdeScreen[] = [];
  for (const path of draftScreenPaths(files, codeFirst)) {
    const name = screenName(path);
    if (out.some((s) => s.name === name)) continue;
    const source = screenSource(files, path);
    const code = Object.fromEntries(Object.entries(source.files).filter(([p]) => CODE_FILE.test(p)));
    out.push({ name, entry: source.entry, files: Object.freeze(code), path });
  }
  return out;
}

/** The page of the stage that is the declared app. No screen name can take this id. */
export const APP_PAGE = ":app";

/** True when the draft declares a part that the app frame draws on its own. */
export const hasFrame = (manifest: unknown): boolean =>
  isObject(manifest) && (count(manifest.views) > 0 || count(manifest.pages) > 0);

/**
 * What the middle can show: the declared app, then each screen. An app with screens and no object
 * is never empty. An empty list means that nothing is built yet.
 */
export function stagePages(manifest: unknown, screens: readonly IdeScreen[]): { id: string; label: string }[] {
  const objects = isObject(manifest) ? count(manifest.objects) : 0;
  const app = hasFrame(manifest) || (screens.length === 0 && objects > 0);
  // Task 6001: a screen that a code view of the app already draws is a part of "App", so it is no second choice.
  const inApp = app ? codeViewScreens(manifest) : new Set<string>();
  const own = screens.filter((s) => !inApp.has(s.name) && !inApp.has(s.path));
  return [...(app ? [{ id: APP_PAGE, label: "App" }] : []), ...own.map((s) => ({ id: s.name, label: s.name }))];
}

/** The screens that the code views of the manifest name. */
function codeViewScreens(manifest: unknown): Set<string> {
  const out = new Set<string>();
  const views = isObject(manifest) && Array.isArray(manifest.views) ? manifest.views.filter(isObject) : [];
  for (const v of views) if (v.block === "code" && typeof v.screen === "string" && v.screen.trim()) out.add(v.screen.trim());
  return out;
}

/** The page that shows: the member's pick while it exists, else the first. Null: nothing is built. */
export function stagePage(pages: readonly { id: string }[], picked: string | null): string | null {
  return pages.find((p) => p.id === picked)?.id ?? pages[0]?.id ?? null;
}

export const WAITING_LINE = "The app appears here as Mira builds it.";

// ── The read of the files ──

/** "none": the files are off for this app, so there is nothing to read. */
export type FilesRead = "none" | "loading" | "failed" | "ready";

export function filesRead(on: boolean, load: "loading" | "ok" | "off" | "failed"): FilesRead {
  if (!on || load === "off") return "none";
  return load === "ok" ? "ready" : load;
}

export const FILES_LOADING = "Loading the files…";
export const FILES_FAILED = "The files did not load.";
export const FILES_WAITING = "Files appear here as Mira writes them.";

/** The line of the file tree. The new-app words show only after a good read of an empty draft. */
export function treeLine(read: FilesRead, count: number): "loading" | "failed" | "waiting" | null {
  if (read === "loading" || read === "failed") return read;
  return read === "ready" && count === 0 ? "waiting" : null;
}

/**
 * What the middle shows. A declared app draws with no file. Each other app waits for the files: it
 * says "loading" or "failed", and never that Mira has not built it.
 */
export function stageState(read: FilesRead, page: string | null, manifest: unknown): "run" | "loading" | "failed" | "waiting" {
  if ((read === "loading" || read === "failed") && !hasFrame(manifest)) return read;
  return page === null ? "waiting" : "run";
}

// ── History ──

/** The History sheet with versions off. It names the Undo above only when that Undo is there. */
export const versionsOffLine = (hasUndo: boolean): string =>
  `Versions are not on for your workspace yet.${hasUndo ? " The newest change has its Undo above." : ""}`;

/** A new key reads the version count again: a save, a publish, a file change or a restore. */
export const versionKey = (manifestHash: string | null, liveVersion: number | null, filesSha: string | null, restores: number): string =>
  `${manifestHash ?? ""}:${liveVersion ?? ""}:${filesSha ?? ""}:${restores}`;

// ── The strip under the app ──

export interface CompileState {
  /** "none": the app has no screen to compile. */
  phase: "none" | "compiling" | "ok" | "failed" | "off";
  ms: number | null;
  /** One line for each problem of the compile: `file:line:column text`. */
  errors: readonly string[];
}

export const NO_COMPILE: CompileState = Object.freeze({ phase: "none", ms: null, errors: Object.freeze([]) });

/** The compile words of the strip, or null when there is nothing to compile. */
export function compileWords(c: CompileState): string | null {
  if (c.phase === "compiling") return "Compiling…";
  if (c.phase === "failed") return "Compile failed";
  if (c.phase === "off") return "Screens are off";
  if (c.phase === "ok") return c.ms === null ? "Compiled" : `Compiled ${Math.max(1, Math.round(c.ms))} ms`;
  return null;
}

/** The console words of the strip: the errors that the screen frame sent. */
export function consoleWords(errors: number): string {
  if (errors === 0) return "Console clean";
  return errors === 1 ? "Console: 1 error" : `Console: ${errors} errors`;
}

/**
 * The console line of the strip, or null. An error of the frame is always true. "Console clean" is a
 * claim about a screen that ran, so it needs a good compile: after a failed one, or during one, the
 * frame is old or absent and proves nothing.
 */
export function consoleLine(errors: number, compile: CompileState["phase"]): string | null {
  return errors > 0 || compile === "ok" ? consoleWords(errors) : null;
}

export const problemsWords = (n: number): string => `Problems ${n}`;

/**
 * The warning "The app holds no object yet". In the one IDE it is not a problem: an app of screens
 * needs no object, and a new app says on its stage that Mira has not built it yet.
 */
export const isEmptyHint = (p: { severity: string; path: string }): boolean => p.severity === "warning" && p.path === "$.objects";

// ── The marks of a turn ──

export type FileMark = "new" | "changed";

/** The files that differ from the files before the turn: "new" or "changed". */
export function turnMarks(before: Readonly<Record<string, string>>, after: Readonly<Record<string, string>>): Record<string, FileMark> {
  const out: Record<string, FileMark> = {};
  for (const [path, body] of Object.entries(after)) {
    if (!Object.prototype.hasOwnProperty.call(before, path)) out[path] = "new";
    else if (before[path] !== body) out[path] = "changed";
  }
  return out;
}

/**
 * The base of the marks after a save of the member. Each file that the save changed takes the saved
 * text in the base, so the member's own file has no mark. Mira's later change to it marks it again.
 */
export function afterOwnSave(
  base: Readonly<Record<string, string>>, was: Readonly<Record<string, string>>, now: Readonly<Record<string, string>>,
): Record<string, string> {
  const has = (m: Readonly<Record<string, string>>, p: string) => Object.prototype.hasOwnProperty.call(m, p);
  const out: Record<string, string> = { ...base };
  for (const path of new Set([...Object.keys(was), ...Object.keys(now)])) {
    if (has(was, path) === has(now, path) && was[path] === now[path]) continue;
    if (has(now, path)) out[path] = now[path];
    else delete out[path];
  }
  return out;
}

// ── Select ──

/** The least of an element that `partOf` reads, so a test needs no DOM. */
export interface PartNode {
  tagName: string;
  textContent: string | null;
  parentElement: PartNode | null;
  getAttribute(name: string): string | null;
  querySelector(selector: string): { textContent: string | null } | null;
}

const NAMED_TAGS = new Set(["BUTTON", "A", "H1", "H2", "H3", "H4", "TH", "LABEL", "SUMMARY"]);
const HEADING = "h1,h2,h3,h4,legend,caption,[data-part-title]";
export const LABEL_MAX = 60;

const short = (v: string | null | undefined): string => {
  const t = (v ?? "").replace(/\s+/g, " ").trim();
  return t.length > LABEL_MAX ? `${t.slice(0, LABEL_MAX - 1)}…` : t;
};

/**
 * The name of the part that the member clicked, and the element that holds the name. It walks up
 * from the click to `stop`: a label of the element, then a control or a heading, then the heading
 * of the card that holds it. With no name, the whole screen is the part.
 */
export function partOf<N extends PartNode>(from: N | null, stop: N | null, fallback: string): { label: string; node: N | null } {
  for (let node: N | null = from; node && node !== stop; node = node.parentElement as N | null) {
    const label = short(node.getAttribute("data-part-label") ?? node.getAttribute("aria-label"));
    if (label) return { label, node };
    if (NAMED_TAGS.has(node.tagName)) {
      const own = short(node.textContent);
      if (own) return { label: own, node };
    }
    const head = short(node.querySelector(HEADING)?.textContent);
    if (head) return { label: head, node };
    const text = node.tagName === "TD" || node.tagName === "P" || node.tagName === "SPAN" ? short(node.textContent) : "";
    if (text) return { label: text, node };
  }
  return { label: short(fallback) || "the app", node: stop };
}

/** The words that wait in Mira's composer. A name cannot close the quote early. */
export const selectDraft = (label: string): string => `About “${label.replace(/[“”]/g, "")}” in the app: `;

// ── The state of the app (task 6001) ──

/** What the page knows about the frame of the screen on the stage. */
export interface FrameFacts {
  /** The document of the frame loaded. */
  loaded: boolean;
  /** The first paint held text (true), held nothing (false), or has not come (null). */
  painted: boolean | null;
  /** The frame left its document, or its beat stopped. */
  dead: boolean;
  /** When the first empty paint came (ms), or null. */
  blankAt?: number | null;
}

export const NO_FRAME: FrameFacts = Object.freeze({ loaded: false, painted: null, dead: false });

export interface RunState {
  /** "running", "updating" or "stopped". Null: no app is on the stage, so the bar says nothing. */
  kind: "running" | "updating" | "stopped" | null;
  /** The word beside the dot. */
  label: string;
  /** One plain sentence for a stopped app. */
  reason: string | null;
  /** A quiet line for an app that runs and has drawn nothing for a while. It is no stop. */
  note: string | null;
}

export const RUNNING_WORD = "Running";
export const UPDATING_WORD = "Updating…";
export const STOPPED_WORD = "Stopped";
export const STOPPED_COMPILE = "The app stopped because its code has a fault, so ask Mira to fix it.";
export const STOPPED_DEAD = "The app stopped answering, so press Restart to start it again.";
/** How long a frame may stay empty before the bar says so. A canvas, a chart or a skeleton often draws a little late. */
export const EMPTY_AFTER_MS = 6000;
export const EMPTY_LINE = "The screen is empty. Ask Mira to look at it.";
export const STOPPED_FILES = "The app could not start because its files did not load.";

/**
 * The state of the app for the bar (task 6001). The page already knows the stage, the compile and the frame, so
 * nothing here asks the app. "Stopped" means only that the compile failed, the files did not load, or the frame died.
 * A blank frame stays "Running" (a canvas, a map or a skeleton draws late), and blankLate adds the quiet line EMPTY_LINE.
 * A console error alone is no stop, because the strip under the app already names it.
 *
 * `onScreen` is true when the stage draws a screen of code. The declared app frame draws kit parts on the page, so it has
 * no frame facts of its own, and it runs while the stage says "run". A code view inside it still reports its facts.
 */
export function runState(input: {
  stage: "run" | "loading" | "failed" | "waiting";
  compile: CompileState["phase"];
  frame: FrameFacts;
  onScreen: boolean;
  /** The frame has drawn nothing for `EMPTY_AFTER_MS` (see `blankLate`). */
  blankLate?: boolean;
}): RunState {
  const { stage, compile, frame, onScreen, blankLate: late = false } = input;
  if (stage === "waiting") return { kind: null, label: "", reason: null, note: null };
  if (stage === "failed") return { kind: "stopped", label: STOPPED_WORD, reason: STOPPED_FILES, note: null };
  if (stage === "loading" || compile === "compiling") return { kind: "updating", label: UPDATING_WORD, reason: null, note: null };
  if (compile === "failed") return { kind: "stopped", label: STOPPED_WORD, reason: STOPPED_COMPILE, note: null };
  if (frame.dead) return { kind: "stopped", label: STOPPED_WORD, reason: STOPPED_DEAD, note: null };
  // A screen of code runs once its frame has loaded. Until then the bar says that it starts.
  if (onScreen && compile !== "off" && !frame.loaded) return { kind: "updating", label: UPDATING_WORD, reason: null, note: null };
  return { kind: "running", label: RUNNING_WORD, reason: null, note: late && frame.painted === false ? EMPTY_LINE : null };
}

/** True when the frame has been empty for `EMPTY_AFTER_MS`. `since` is when the first empty report came, or null. */
export function blankLate(painted: boolean | null, since: number | null, now: number): boolean {
  return painted === false && since !== null && now - since >= EMPTY_AFTER_MS;
}

/** A frame fact joins the facts of the frame that is on the stage. */
export function withFact(
  facts: FrameFacts, fact: { kind: "loaded" } | { kind: "painted"; painted: boolean } | { kind: "dead" },
  now = 0,
): FrameFacts {
  if (fact.kind === "loaded") return { ...facts, loaded: true };
  if (fact.kind === "dead") return { ...facts, dead: true };
  // A paint that held text stays good. Only a blank first paint reads as blank.
  // A later fact that says "drawn" ends the empty state at once. A first empty paint starts the clock.
  if (fact.painted) return { ...facts, loaded: true, painted: true, blankAt: null };
  if (facts.painted === true) return facts;
  return { ...facts, loaded: true, painted: false, blankAt: facts.blankAt ?? now };
}
