// ── Zip read and write (WS-61 KB-2m) ─────────────────────────────────────────
//
// The two passes of the read live in the one zip reader, `src/lib/zipRead.ts`
// (STORE-2, task 5573). This file passes the limits of a Knowledge import and
// keeps its own words. `fflate` loads on first use, with a dynamic import, so
// the first paint of Knowledge pays nothing for it.
//
// ⚠️ A zip header can lie about the size of an entry (a zip bomb). Pass 1
// lists the entries and inflates none. `checkDeclared` refuses over a limit.
// Pass 2 streams only the page files, ignores the declared size and stops at
// the file limit, so memory stays bounded. An entry whose real size is not the
// declared size is refused by name, and never cut to the declared size (K-6).

import { ZipTooManyEntries, listZipEntries, streamZipEntries } from "@/lib/zipRead";
import {
  ImportRefusal,
  MAX_ENTRIES,
  MAX_FILE_BYTES,
  MAX_TOTAL_BYTES,
  checkDeclared,
  mb,
  safeEntryPath,
} from "./limits";
import { baseName, isDocumentKind, pageKind } from "./names";
import type { Unreadable } from "./plan";

/** One page file read from a zip or from the disk. */
export interface RawEntry {
  /** The path in the zip, or the file name for a loose file. */
  path: string;
  /** The text of a Markdown or HTML file. Empty for a document. */
  text: string;
  /** The bytes of a Word, PDF, PowerPoint or Excel file (KB-AI-1). */
  bytes?: Uint8Array;
}

export interface ZipRead {
  entries: RawEntry[];
  /** The files that are not pages (images, PDFs and so on). */
  skipped: string[];
  /** The bytes of the page files, once read. */
  bytes: number;
  /** Entries refused because the header declares a size that is not the real size (K-6). */
  refused: Unreadable[];
}

/** Entries that carry no content of the member's. */
function isNoise(path: string): boolean {
  return path.startsWith("__MACOSX/") || baseName(path) === ".DS_Store" || baseName(path).startsWith("._");
}

/** Read the page files of a zip. Refuses over a limit and reads nothing then. */
export async function readZip(data: Uint8Array, alreadyBytes = 0): Promise<ZipRead> {
  const { strFromU8 } = await import("fflate");
  let declared: Awaited<ReturnType<typeof listZipEntries>>;
  try {
    // Pass 1: the central directory only.
    declared = await listZipEntries(data, MAX_ENTRIES);
  } catch (err) {
    if (err instanceof ZipTooManyEntries) {
      throw new ImportRefusal(`The zip has more than ${MAX_ENTRIES} entries. The limit is ${MAX_ENTRIES}. Nothing was imported.`);
    }
    throw new ImportRefusal("This file is not a zip that can be read. Nothing was imported.");
  }
  checkDeclared(declared, alreadyBytes);

  const wanted = new Set<string>();
  const skipped: string[] = [];
  for (const { name } of declared) {
    const path = safeEntryPath(name);
    if (path.endsWith("/") || isNoise(path)) continue;
    if (pageKind(path)) wanted.add(name);
    else skipped.push(path);
  }

  const sizeOf = new Map(declared.map((d) => [d.name, d.size]));
  let read: Awaited<ReturnType<typeof streamZipEntries>>;
  try {
    // Pass 2: stream the page files only. A streamed entry is not cut to its declared size.
    read = await streamZipEntries(data, wanted, sizeOf, {
      maxFileBytes: MAX_FILE_BYTES,
      maxTotalBytes: MAX_TOTAL_BYTES,
      alreadyBytes,
    });
  } catch {
    throw new ImportRefusal("This zip is damaged and cannot be read. Nothing was imported.");
  }
  const { bytes, over } = read;
  if (over !== null) {
    if (alreadyBytes + bytes > MAX_TOTAL_BYTES) {
      throw new ImportRefusal(
        `The files are over ${mb(MAX_TOTAL_BYTES)} when they are read. The limit for one import is ${mb(MAX_TOTAL_BYTES)}. Nothing was imported.`,
      );
    }
    throw new ImportRefusal(
      `"${baseName(over)}" is over ${mb(MAX_FILE_BYTES)} when it is read. The limit for one file is ${mb(MAX_FILE_BYTES)}. Nothing was imported.`,
    );
  }
  // The refusals and the entries keep the order of the stream, as before.
  const refused: Unreadable[] = read.lied.map((l) => {
    const path = safeEntryPath(l.name);
    return {
      file: path,
      reason: `"${baseName(path)}" declares ${l.declared} bytes and holds ${l.real}. It was refused and not cut.`,
    };
  });
  const entries: RawEntry[] = read.entries.map(({ name, bytes: content }) => {
    const path = safeEntryPath(name);
    return isDocumentKind(pageKind(path)) ? { path, text: "", bytes: content } : { path, text: strFromU8(content) };
  });
  return { entries, skipped, bytes, refused };
}

/** One file to write into a zip. */
export interface ZipFileSpec {
  path: string;
  text: string;
}

/** A zip of text files. */
export async function writeZip(files: readonly ZipFileSpec[]): Promise<Uint8Array> {
  const { zipSync, strToU8 } = await import("fflate");
  const tree: Record<string, Uint8Array> = {};
  for (const file of files) tree[file.path] = strToU8(file.text);
  return zipSync(tree, { level: 6 });
}
