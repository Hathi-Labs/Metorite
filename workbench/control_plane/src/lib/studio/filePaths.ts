/**
 * The path rules of a draft file, in the browser (G8c, `ai_studio_rows/G8.md`).
 *
 * The twin of `check_file_paths` in `apps/services/gateway/gateway/studio/packages_store.py`.
 * It follows the same rules in the same order and gives the same sentence. So the page refuses a
 * bad path before the save, with the words that the server would use. The server stays the
 * authority: it checks again on each save. `tests/fixtures/studio_file_path_cases.json` holds the
 * cases, and `tests/unit/test_studio_file_path_cases.py` and `filePaths.test.ts` both read it.
 */

export const MAX_FILE_PATH_CHARS = 200;
export const MAX_FILE_PATH_DEPTH = 8;
export const FILE_EXTENSIONS = [".ts", ".tsx"] as const;
/** CE-3a. The first folder of a module path: `modules/<name>/<file>`. */
export const MODULES_DIR = "modules";
/** CE-3a. The five files of one module, as `MODULE_FILES` of the store holds them. */
export const MODULE_FILES = ["SKILL.md", "tool.json", "main.py", "requirements.lock", "smoke.json"] as const;
const MODULE_NAME = /^[a-z][a-z0-9_]{0,39}$/;
/** ONE-3. The rules for a coding agent, at the top level in this exact case. The code right counts it as code. */
export const AGENTS_FILE = "AGENTS.md";
/** PUB-2a. The facts of a release, at the top level in this exact case. It runs nothing, so it is not code. */
export const LISTING_FILE = "listing.json";
/** CE-3a. The sentence for a path under `modules/` that is not a module file. */
export const MODULE_PATH_TEXT =
  "Each path under modules/ is a module file, modules/<name>/<file>. The name " +
  "starts with a to z, and has only a to z, 0 to 9 and _, up to 40 " +
  "characters. The name is not a Windows name, such as con. The file is " +
  "SKILL.md, tool.json, main.py, requirements.lock or smoke.json.";
const WINDOWS_RESERVED = new Set([
  "CON", "PRN", "AUX", "NUL",
  ...Array.from({ length: 9 }, (_, i) => `COM${i + 1}`),
  ...Array.from({ length: 9 }, (_, i) => `LPT${i + 1}`),
]);
const SEGMENT = /^[A-Za-z0-9._-]+$/;

/** The sentence for one segment of a path, or null when the segment passes. */
function segmentRefusal(segment: string): string | null {
  if (segment === "" || segment === "." || segment === "..") return "A path holds an empty, a . or a .. part.";
  if (!SEGMENT.test(segment)) return "Each part of a path uses only A to Z, a to z, 0 to 9, ., _ and -.";
  if (segment.startsWith("-") || segment.endsWith(".") || segment.endsWith(" ")) {
    return "A part of a path starts with - or ends with a . or a space.";
  }
  if (WINDOWS_RESERVED.has(segment.split(".", 1)[0].toUpperCase())) {
    return "A part of a path is a reserved Windows name, such as CON or COM1. Rename it.";
  }
  return null;
}

/**
 * True when `path` is `modules/<name>/<file>` at depth 3 exactly (CE-3a), and the name is no
 * Windows name. The twin of `is_module_path` in the store.
 */
export function isModulePath(path: string): boolean {
  const parts = path.split("/");
  return (
    parts.length === 3 &&
    parts[0] === MODULES_DIR &&
    MODULE_NAME.test(parts[1]) &&
    !WINDOWS_RESERVED.has(parts[1].toUpperCase()) &&
    (MODULE_FILES as readonly string[]).includes(parts[2])
  );
}

/**
 * The sentence for the first rule that one path breaks alone, or null when it passes. The twin of
 * `_check_one_path` in the store: the rules of {@link checkFilePaths} that read one path, in their
 * order. The rules that compare two paths stay in {@link checkFilePaths}.
 */
function onePathRefusal(path: string): string | null {
  if (!path) return "Each path must be text that is not empty.";
  if ([...path].length > MAX_FILE_PATH_CHARS) return `A path is longer than ${MAX_FILE_PATH_CHARS} characters.`;
  if (path.startsWith("/")) return "A path is relative. Remove the first /.";
  if (/[\\:]/.test(path) || [...path].some((ch) => ch.charCodeAt(0) < 32 || ch.charCodeAt(0) === 127)) {
    return "A path holds a \\, a : or a control character. Use / only.";
  }
  const segments = path.split("/");
  if (segments.length > MAX_FILE_PATH_DEPTH) return `A path has more than ${MAX_FILE_PATH_DEPTH} folders and files.`;
  // CE-3c: `modules` in any case takes the module rule. `isModulePath` keeps the exact case.
  if (segments[0].toLowerCase() === MODULES_DIR && !isModulePath(path)) return MODULE_PATH_TEXT;
  for (const segment of segments) {
    const refused = segmentRefusal(segment);
    if (refused) return refused;
  }
  const name = segments[segments.length - 1];
  const ext = FILE_EXTENSIONS.find((e) => name.endsWith(e));
  if ((!ext || name.length === ext.length) && !isModulePath(path) && path !== AGENTS_FILE && path !== LISTING_FILE) {
    return "Each file is a .ts or a .tsx file with a name.";
  }
  return null;
}

/**
 * True when `path` alone passes each path rule of a draft file, and it is a `.ts` or `.tsx` file
 * outside `modules/` in any case (L1b-2 D9). A module file, `AGENTS.md` and `listing.json` are not. The twin of
 * `is_source_file` in the store, which the approve reads. `isScreenSource` of `draftScreens.ts`
 * narrows it for a compile map. `tests/fixtures/studio_screen_source_cases.json` pins both twins.
 */
export function isSourceFile(path: unknown): boolean {
  if (typeof path !== "string" || onePathRefusal(path) !== null) return false;
  return path.split("/")[0].toLowerCase() !== MODULES_DIR && path !== AGENTS_FILE && path !== LISTING_FILE;
}

/**
 * The sentence for the first path rule that `paths` breaks, or null when they pass. The paths are
 * the keys of the files map, in order. The refusal names the rule, never the path.
 */
export function checkFilePaths(paths: readonly string[]): string | null {
  const foldedFiles = new Set<string>();
  const folders = new Map<string, string>(); // the folded folder prefix -> the prefix as sent
  for (const path of paths) {
    const refused = onePathRefusal(path);
    if (refused) return refused;
    const segments = path.split("/");
    const key = path.toLowerCase();
    if (foldedFiles.has(key)) return "Two paths differ only in case. Rename one of them.";
    foldedFiles.add(key);
    for (let depth = 1; depth < segments.length; depth++) {
      const prefix = segments.slice(0, depth).join("/");
      const seen = folders.get(prefix.toLowerCase());
      if (seen === undefined) folders.set(prefix.toLowerCase(), prefix);
      else if (seen !== prefix) return "Two folders differ only in case. Rename one of them.";
    }
  }
  for (const key of foldedFiles) {
    if (folders.has(key)) return "A file and a folder have the same name. Rename one of them.";
  }
  return null;
}
