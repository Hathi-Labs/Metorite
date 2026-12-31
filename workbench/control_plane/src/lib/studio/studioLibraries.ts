/**
 * The curated libraries that a Studio save adds to an app (STU-CHAT D4, task 5842).
 *
 * The coding trail of a build thread shows a "Libraries" row when a save FIRST imports a library of
 * the one list, `SCREEN_VENDOR_IMPORTS` in `screenCompile.ts`: "Added recharts (charts)", with the
 * version of that list. It reads only the ARGUMENTS of the save, because the stream cuts the result
 * at 2,000 characters, so the diff of the result is often cut.
 *
 * "First" is a claim, so the row shows only when the arguments prove it:
 *   - a new file (the result names the path with no earlier lines) that imports the library, or
 *   - a patch whose new text imports the library and whose old text does not.
 * A rewrite of an existing file cannot prove it: the old text is not in the step. It shows no row.
 *
 * Pure of React. Fence: `studioLibraries.test.ts`.
 */

import type { ToolEvent } from "@/components/MarkdownMessage";
import { SCREEN_VENDOR_IMPORTS } from "@/lib/studio/screenCompile";
import { callFailed, changedRows, notApproved } from "@/lib/studio/studioSteps";
import { bareToolName } from "@/lib/toolSteps";

/**
 * What each curated library is for, in plain words. The library and its version come from
 * `SCREEN_VENDOR_IMPORTS`. This map holds only the words, so the kit build reads no copy text.
 * `studioLibraries.test.ts` fails when a library of the list has no words here.
 */
export const LIBRARY_USE: Readonly<Record<string, string>> = Object.freeze({
  recharts: "charts",
  "date-fns": "dates",
  zod: "data checks",
  "react-hook-form": "forms",
  "@tanstack/react-table": "tables",
  papaparse: "CSV files",
  three: "3D scenes",
  "@react-three/fiber": "3D in React",
  "@react-three/drei": "3D helpers",
  mathjs: "maths",
  "@dnd-kit/core": "drag and drop",
  "@dnd-kit/sortable": "sortable lists",
  "@dnd-kit/utilities": "drag helpers",
  "@xyflow/react": "flow diagrams",
  "@dagrejs/dagre": "graph layout",
  "motion/react": "animation",
  "@fullcalendar/core": "the calendar engine",
  "@fullcalendar/react": "calendars",
  "@fullcalendar/daygrid": "month view",
  "@fullcalendar/timegrid": "week and day view",
  "@fullcalendar/list": "agenda view",
  "@fullcalendar/interaction": "calendar clicks and drags",
  "react-day-picker": "date picking",
  "react-grid-layout": "dashboard grids",
  "react-resizable-panels": "resizable panes",
  echarts: "more charts",
  konva: "canvas drawing",
  "react-konva": "canvas drawing in React",
  "@tanstack/react-virtual": "long lists",
  cmdk: "command menus",
  "embla-carousel-react": "carousels",
  "react-markdown": "Markdown",
  "remark-gfm": "Markdown tables",
  "fuse.js": "fuzzy search",
  qrcode: "QR codes",
  jsbarcode: "barcodes",
  signature_pad: "signatures",
  zustand: "shared state",
  "@tiptap/react": "a text editor",
  "@tiptap/starter-kit": "text formats",
  // STU-MAPS MAPS-1a D3: dark behind the `studio_maps` fact.
  "maplibre-gl": "the map engine",
  "@cc/ui/maps": "maps",
});

/** One library that a save added. */
export interface AddedLibrary {
  spec: string;
  version: string;
  /** "charts". Null when the map has no words for it. */
  use: string | null;
}

/**
 * `import x from "a"`, `import "a"`, `export * from "a"`, `import("a")` and `require("a")`.
 * ⚠️ One run of spaces per branch. `import\s*\(?\s*` let two runs share the spaces, and a long run
 * with no quote after it took quadratic time (review of PR 4185: 100,000 spaces froze the tab).
 */
const IMPORT_RE = /(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\brequire\s*\(\s*)["']([^"'\n]+)["']/g;

/** The bare specifiers that a text imports, each once. */
export function importedSpecs(text: string): Set<string> {
  const out = new Set<string>();
  for (const m of text.matchAll(IMPORT_RE)) out.add(m[1]);
  return out;
}

const CURATED = new Map(SCREEN_VENDOR_IMPORTS.map((v) => [v.spec, v.version] as const));

/** The curated specifiers of a text, in the order of the list. A subpath such as `three/addons` is no match. */
function curatedOf(text: string): string[] {
  const found = importedSpecs(text);
  return SCREEN_VENDOR_IMPORTS.map((v) => v.spec).filter((s) => found.has(s));
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

/** The changes of a save, from its arguments. A JSON text of the list is read too. */
function changesOf(args: Record<string, unknown> | undefined): Record<string, unknown>[] {
  let raw: unknown = args?.changes;
  if (typeof raw === "string") {
    try {
      raw = JSON.parse(raw) as unknown;
    } catch {
      return [];
    }
  }
  return Array.isArray(raw) ? raw.filter(isObject) : [];
}

/** The paths that the result names as new files: in `changed`, with no lines before. A cut result counts too. */
function newPaths(result: string | undefined): Set<string> {
  const out = new Set<string>();
  for (const r of changedRows(result) ?? []) {
    if (typeof r.path === "string" && r.lines_before === null) out.add(r.path);
  }
  return out;
}

/**
 * The curated libraries that ONE save step added, in the order of the list. Empty for any other
 * step, a save that runs, a save that failed or that the member stopped, and a save that cannot
 * prove that the import is new.
 */
export function librariesAdded(event: Pick<ToolEvent, "name" | "args" | "result" | "status">): AddedLibrary[] {
  if (bareToolName(event.name) !== "studio_file_save" || event.status !== "done") return [];
  if (notApproved(event.result) || callFailed(event.result, "done")) return [];
  const created = newPaths(event.result);
  const added = new Set<string>();
  for (const change of changesOf(event.args)) {
    const path = typeof change.path === "string" ? change.path : "";
    if (change.op === "write" && created.has(path) && typeof change.text === "string") {
      for (const s of curatedOf(change.text)) added.add(s);
    } else if (change.op === "patch" && typeof change.replace === "string") {
      const before = new Set(curatedOf(typeof change.find === "string" ? change.find : ""));
      for (const s of curatedOf(change.replace)) if (!before.has(s)) added.add(s);
    }
  }
  return SCREEN_VENDOR_IMPORTS.filter((v) => added.has(v.spec)).map((v) => ({
    spec: v.spec,
    version: CURATED.get(v.spec) ?? v.version,
    use: LIBRARY_USE[v.spec] ?? null,
  }));
}

/**
 * The libraries of each save of a trail, keyed by the step id. A library shows once: at the first
 * save of the trail that adds it.
 */
export function librariesByStep(
  events: ReadonlyArray<Pick<ToolEvent, "id" | "name" | "args" | "result" | "status">>,
): Map<string, AddedLibrary[]> {
  const seen = new Set<string>();
  const out = new Map<string, AddedLibrary[]>();
  for (const e of events) {
    const fresh = librariesAdded(e).filter((l) => !seen.has(l.spec));
    if (fresh.length === 0) continue;
    for (const l of fresh) seen.add(l.spec);
    out.set(e.id, fresh);
  }
  return out;
}

/** "recharts (charts)", or "recharts" with no words. */
export function libraryName(l: AddedLibrary): string {
  return l.use ? `${l.spec} (${l.use})` : l.spec;
}

/** The words of a Libraries row: "Added recharts (charts)", or "Added 2 libraries". */
export function librariesLabel(libs: readonly AddedLibrary[]): string {
  if (libs.length === 1) return `Added ${libraryName(libs[0])}`;
  return `Added ${libs.length} libraries`;
}
