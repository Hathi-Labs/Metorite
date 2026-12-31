/**
 * The size of the code files of an app folder, for `npm run check` of the outside kit (STU-CAP-4, task 7368).
 *
 * Studio refuses an app over 5 MiB of code files. It counts the files at their stored paths, as JSON text. This file
 * picks the same files from a folder on a disk, and `filesBytes` counts them as the server does. So a folder that
 * passes here passes the size limit of a push.
 *
 * The folder rules are those of `acb_common/studio_folder.py`: a part of the manifest is no code file, and the folder
 * shows `screens/` at `pages/` and `modules/` at `logic/`. A test of a page counts, because Studio keeps it in the app.
 * Fence: `codeSize.test.ts` and `tests/unit/test_studio_code_size.py`, over one fixture.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { filesBytes } from "../filesSize";
import { STUDIO_LIMITS } from "../limits";

/** The top folders of the kit itself. A push does not send them. `test_studio_code_size.py` compares them with the zip. */
export const KIT_FOLDERS = ["check", "examples", "mock", "samples", "schemas", "types"] as const;
/** The folders that the check does not open. */
const SKIPPED = new Set<string>([...KIT_FOLDERS, "node_modules"]);

/** The manifest files with one fixed path. `_part` of `studio_folder.py` is the rule, and the fixture holds the two equal. */
const MANIFEST_FILES = new Set(["app.json", "skill/SKILL.md", "skill/skill.json"]);
/** The manifest files that hold one object, one page of blocks or one workflow. */
const MANIFEST_PART = /^(?:data\/[^/]+\.json|pages\/[^/]+\.page\.json|workflows\/[^/]+\.json)$/;
const CODE_FILE = /\.tsx?$/;
/** The files at the root that Studio keeps by their own name. */
const NAMED = new Set(["AGENTS.md", "listing.json"]);

/** The stored path of a code file of the folder, or null for a file that the size limit does not count. */
export function storedCodePath(folderPath: string): string | null {
  if (MANIFEST_FILES.has(folderPath) || MANIFEST_PART.test(folderPath)) return null;
  if (folderPath.startsWith("logic/")) return `modules/${folderPath.slice("logic/".length)}`;
  if (NAMED.has(folderPath)) return folderPath;
  if (!CODE_FILE.test(folderPath)) return null;
  return folderPath.startsWith("pages/") ? `screens/${folderPath.slice("pages/".length)}` : folderPath;
}

/** The code files of a folder (folder path to text), at their stored paths. */
export function codeFiles(folder: Readonly<Record<string, string>>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [p, text] of Object.entries(folder)) {
    const stored = storedCodePath(p);
    if (stored) out[stored] = text;
  }
  return out;
}

/** The code files of the folder at *root*, folder path to text. It opens no folder of the kit, of a package or of a Python cache, and no hidden folder. */
export function readCodeFiles(root: string): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (rel: string) => {
    for (const entry of readdirSync(path.join(root, rel), { withFileTypes: true })) {
      const child = rel ? `${rel}/${entry.name}` : entry.name;
      if (entry.isDirectory()) {
        if (!entry.name.startsWith(".") && entry.name !== "node_modules" && entry.name !== "__pycache__" && !(rel === "" && SKIPPED.has(entry.name))) walk(child);
      } else if (entry.isFile() && storedCodePath(child)) out[child] = readFileSync(path.join(root, child), "utf-8");
    }
  };
  walk("");
  return out;
}

const count = (n: number) => n.toLocaleString("en-US");

/** What the check prints about the size. `over` is true when Studio refuses the folder for it. */
export function sizeLines(folder: Readonly<Record<string, string>>): { over: boolean; lines: string[] } {
  const { source_bytes, source_files } = STUDIO_LIMITS.browser;
  const files = codeFiles(folder);
  const bytes = filesBytes(files);
  const n = Object.keys(files).length;
  const over = bytes > source_bytes || n > source_files;
  const lines = [
    `${over ? "limit_exceeded: " : ""}Code size: ${count(bytes)} of ${count(source_bytes)} bytes, in ${count(n)} of ${count(source_files)} files. Studio counts the bytes as JSON text.`,
  ];
  if (over) {
    const enc = new TextEncoder();
    const largest = Object.entries(folder)
      .filter(([p]) => storedCodePath(p))
      .map(([p, text]) => [p, enc.encode(text).length] as const)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3);
    lines.push(`The largest files, in bytes: ${largest.map(([p, size]) => `${p} (${count(size)})`).join(", ")}.`);
  }
  lines.push(
    "Counted: each .ts and .tsx file, also the test files of a page, with logic/, AGENTS.md and listing.json. " +
      "Not counted: app.json, data/, workflows/, skill/ and pages/<name>.page.json, which have a limit of their own, and the files of this kit.",
  );
  return { over, lines };
}
