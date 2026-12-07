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
import { compileMap, draftScreenPaths, screenName } from "./draftScreens";
import { nameFromBrief } from "./packageDraft";
import { SCREENS_DIR, screenSubtree } from "./screenFiles";
import { SCREEN_ENTRY, type ScreenFiles } from "./screenCompile";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const count = (v: unknown): number => (Array.isArray(v) ? v.filter(isObject).length : 0);

// ── The bar ──

export const DRAFT_STATE = "Draft · only you";

/** The state pill of the bar: a draft is the member's own, and a published app names its version. */
export const stateLabel = (liveVersion: number | null): string => (liveVersion === null ? DRAFT_STATE : `Live v${liveVersion}`);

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
  return chopped ? nameFromBrief(purpose) : shown;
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

const FOLDER_SCREEN = new RegExp(`^${SCREENS_DIR}/([A-Za-z0-9_][A-Za-z0-9_-]*)/${SCREEN_ENTRY.replace(".", "\\.")}$`);

/**
 * The screens of the draft files, by name. Both shapes count: `screens/<Name>.tsx` (the author
 * compile, G16b-2) and `screens/<name>/index.tsx` (the `code` view, L1b).
 */
export function ideScreens(files: Readonly<Record<string, string>>): IdeScreen[] {
  const flat = draftScreenPaths(files);
  const map = flat.length ? Object.freeze(Object.fromEntries(Object.entries(compileMap(files)).filter(([p]) => CODE_FILE.test(p)))) : {};
  const out: IdeScreen[] = flat.map((path) => ({ name: screenName(path), entry: path, files: map, path }));
  for (const path of Object.keys(files).sort()) {
    const hit = FOLDER_SCREEN.exec(path);
    if (hit && !out.some((s) => s.name === hit[1])) {
      out.push({ name: hit[1], entry: SCREEN_ENTRY, files: Object.freeze(screenSubtree(files, hit[1])), path });
    }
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
  return [...(app ? [{ id: APP_PAGE, label: "App" }] : []), ...screens.map((s) => ({ id: s.name, label: s.name }))];
}

/** The page that shows: the member's pick while it exists, else the first. Null: nothing is built. */
export function stagePage(pages: readonly { id: string }[], picked: string | null): string | null {
  return pages.find((p) => p.id === picked)?.id ?? pages[0]?.id ?? null;
}

export const WAITING_LINE = "The app appears here as Mira builds it.";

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
