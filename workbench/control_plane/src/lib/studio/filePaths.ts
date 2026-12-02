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
 * The sentence for the first path rule that `paths` breaks, or null when they pass. The paths are
 * the keys of the files map, in order. The refusal names the rule, never the path.
 */
export function checkFilePaths(paths: readonly string[]): string | null {
  const foldedFiles = new Set<string>();
  const folders = new Map<string, string>(); // the folded folder prefix -> the prefix as sent
  for (const path of paths) {
    if (!path) return "Each path must be text that is not empty.";
    if ([...path].length > MAX_FILE_PATH_CHARS) return `A path is longer than ${MAX_FILE_PATH_CHARS} characters.`;
    if (path.startsWith("/")) return "A path is relative. Remove the first /.";
    if (/[\\:]/.test(path) || [...path].some((ch) => ch.charCodeAt(0) < 32 || ch.charCodeAt(0) === 127)) {
      return "A path holds a \\, a : or a control character. Use / only.";
    }
    const segments = path.split("/");
    if (segments.length > MAX_FILE_PATH_DEPTH) return `A path has more than ${MAX_FILE_PATH_DEPTH} folders and files.`;
    for (const segment of segments) {
      const refused = segmentRefusal(segment);
      if (refused) return refused;
    }
    const name = segments[segments.length - 1];
    const ext = FILE_EXTENSIONS.find((e) => name.endsWith(e));
    if (!ext || name.length === ext.length) return "Each file is a .ts or a .tsx file with a name.";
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
