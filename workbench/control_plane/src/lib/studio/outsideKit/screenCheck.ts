/**
 * The screen compile of the outside kit (STU-STORE-3, task 5574, `ai_studio.md` §6.5).
 *
 * A coding agent outside Metorite runs `npm run check` in an app folder. The kit file
 * `check/screen-compile.mjs` holds this module, bundled by `scripts/build-studio-kit.mjs`. It
 * compiles each screen of the folder with the policy of the Studio compile, over node esbuild:
 * `compileWithEsbuild` of `screenCompile.ts` (the limits, the import plugin and the compile
 * options), and the compile map of `draftScreens.ts` (`draftScreenPaths`, `screenSource`). So
 * this file holds no second policy. Only the paths differ: the folder shows a stored
 * `screens/<rest>` at `pages/<rest>` (`studio_folder.py` rule 4).
 *
 * Each problem prints as `file:line:column message`, with the path of the folder.
 *
 * PR 4172 review P1-2: the check follows the contract of the org that downloaded the kit. The kit route
 * stamps `kit.json` with `{"codeFirst": ...}`. Off, or with no valid stamp, the compile refuses each curated
 * library with main's words (`compileWithEsbuild` with `allowVendors` false), as the server reader fails closed.
 * STU-MAPS MAPS-4 (task 6252): the stamp also holds `maps`. Only with `maps` and `codeFirst` true does the compile take
 * `maplibre-gl` and `@cc/ui/maps`. A missing `maps` reads as off.
 * STU-CAP-4 (task 7368): the check also prints the size of the code files, as Studio counts it (`codeSize.ts`).
 * Fence: `screenCheck.test.ts`, and `kitFiles.test.ts` for the bundled copy.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import { draftScreenPaths, screenSource } from "../draftScreens";
import { compileWithEsbuild, problemLine, type EsbuildApi } from "../screenCompile";
import { readCodeFiles, sizeLines } from "./codeSize";

/** The folder of the screens in an app folder. */
export const FOLDER_SCREENS_DIR = "pages";
/** The folder of the screens in the stored draft. The gateway twin is `packages_store.SCREENS_DIR`. */
export const STORED_SCREENS_DIR = "screens";
/** The stamp of the contract of the org, at the root of the folder. The gateway twin is `kit_zip.KIT_STAMP`. */
export const KIT_STAMP = "kit.json";
/** The line that the check prints when the folder holds no valid stamp. */
export const NO_STAMP_LINE = `${KIT_STAMP} is missing or not valid, so the check refuses each library, as Studio does for an organization without code first. Download the kit again to get it.`;

const CODE_FILE = /\.(?:tsx|ts|jsx|js)$/;

/** The stored path of a folder path under `pages/`, or null for each other path. */
export function storedScreenPath(folderPath: string): string | null {
  const prefix = `${FOLDER_SCREENS_DIR}/`;
  return folderPath.startsWith(prefix) && CODE_FILE.test(folderPath) ? `${STORED_SCREENS_DIR}/${folderPath.slice(prefix.length)}` : null;
}

/** The folder path of a stored path under `screens/`. */
export function folderScreenPath(stored: string): string {
  const prefix = `${STORED_SCREENS_DIR}/`;
  return stored.startsWith(prefix) ? `${FOLDER_SCREENS_DIR}/${stored.slice(prefix.length)}` : stored;
}

/** The code files under `pages/` of a folder, at their stored paths. */
export function storedScreenFiles(folder: Readonly<Record<string, string>>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [p, text] of Object.entries(folder)) {
    const stored = storedScreenPath(p);
    if (stored) out[stored] = text;
  }
  return out;
}

/** What one check of a folder gives: each screen, by its folder path, and each problem line. */
export interface FolderCheck {
  screens: string[];
  lines: string[];
}

/**
 * Compile each screen of *folder* (folder path to text). A problem line names the folder path. *codeFirst* is
 * the stamp of the org: without it, the compile refuses each curated library. *maps* is the map stamp: without it,
 * the compile refuses the two map imports.
 */
export async function checkFolderScreens(
  esbuild: EsbuildApi, folder: Readonly<Record<string, string>>, codeFirst: boolean, maps = false,
): Promise<FolderCheck> {
  const files = storedScreenFiles(folder);
  const screens = draftScreenPaths(files);
  const lines = new Set<string>();
  for (const entry of screens) {
    const src = screenSource(files, entry);
    // A folder screen compiles its own folder, so its problem paths start at that folder.
    const base = src.entry === entry ? "" : entry.slice(0, entry.length - src.entry.length);
    const result = await compileWithEsbuild(esbuild, src.files, src.entry, undefined, codeFirst, maps);
    if (result.ok) continue;
    const err = result.error;
    if (!err.problems?.length) {
      lines.add(`${folderScreenPath(entry)}:1:1 ${err.code}: ${err.message}`);
      continue;
    }
    for (const p of err.problems) lines.add(problemLine({ ...p, file: folderScreenPath(base + p.file) }));
  }
  return { screens: screens.map(folderScreenPath), lines: [...lines] };
}

/** The code files under `pages/` of the folder at *root*, folder path to text. */
export function readFolderScreens(root: string): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (rel: string) => {
    for (const name of readdirSync(path.join(root, rel)).sort()) {
      const child = `${rel}/${name}`;
      if (statSync(path.join(root, child)).isDirectory()) walk(child);
      else if (storedScreenPath(child)) out[child] = readFileSync(path.join(root, child), "utf-8");
    }
  };
  try {
    if (statSync(path.join(root, FOLDER_SCREENS_DIR)).isDirectory()) walk(FOLDER_SCREENS_DIR);
  } catch {
    // No pages folder: the folder has no screen.
  }
  return out;
}

/** One boolean of the `kit.json` of the folder at *root*, or null when it is missing or not valid. */
function stampFact(root: string, key: "codeFirst" | "maps"): boolean | null {
  try {
    const stamp = JSON.parse(readFileSync(path.join(root, KIT_STAMP), "utf-8")) as Record<string, unknown> | null;
    const value = stamp?.[key];
    return typeof value === "boolean" ? value : null;
  } catch {
    return null;
  }
}

/** The `codeFirst` of the `kit.json` of the folder at *root*, or null when it is missing or not valid. */
export function readKitStamp(root: string): boolean | null {
  return stampFact(root, "codeFirst");
}

/** True when the `kit.json` of the folder at *root* says that maps are on (MAPS-4). Anything else reads as off. */
export function readKitMaps(root: string): boolean {
  return stampFact(root, "maps") === true;
}

/** The command `node check/screen-compile.mjs`. Prints each problem, and answers the exit code. */
export async function runScreenCheck(esbuild: EsbuildApi, root: string, print: (line: string) => void): Promise<number> {
  const stamp = readKitStamp(root);
  if (stamp === null) print(NO_STAMP_LINE);
  const { screens, lines } = await checkFolderScreens(esbuild, readFolderScreens(root), stamp === true, readKitMaps(root));
  for (const line of lines) print(line);
  // STU-CAP-4: the size of the whole app, counted as the server counts it.
  const size = sizeLines(readCodeFiles(root));
  if (!screens.length) {
    print("No screen to compile. A screen is the file pages/<name>/index.tsx.");
    for (const line of size.lines) print(line);
    return size.over ? 1 : 0;
  }
  const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
  print(lines.length ? `${count(lines.length, "problem")}. ${count(screens.length, "screen")} checked.` : `${count(screens.length, "screen")} compiled: ${screens.join(", ")}.`);
  for (const line of size.lines) print(line);
  return lines.length || size.over ? 1 : 0;
}
