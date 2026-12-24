// ── The one zip reader (WS-61 KB-2m, moved here by STORE-2, task 5573) ───────
//
// Knowledge import (`app/knowledge/lib/importExport/zip.ts`) and the Studio
// folder upload (`lib/studio/folderUpload.ts`) read a zip through this file.
// Each caller passes its own limits and writes its own words. Do not add a
// second reader of zip bytes in the browser.
//
// `fflate` loads on first use, with a dynamic import, so a first paint pays
// nothing for it.
//
// ⚠️ A zip header can lie about the size of an entry (a zip bomb). So the
// read has two passes. `listZipEntries` reads the central directory and
// inflates nothing. The caller checks the declared sizes against its limits.
// `streamZipEntries` then streams only the entries that the caller wants,
// through `Unzip`. It ignores the declared size and stops at the file limit.
// The bytes go in as small slices, because one push inflates all that it gets,
// so memory stays bounded. An entry whose real size is not its declared size
// comes back in `lied`, and it is never cut to the declared size (K-6).
//
// Pass 1 takes the names from the central directory, and pass 2 takes them
// from the header in front of each entry. A zip can make the two differ, so a
// wanted name that did not come back exactly one time is in `unmatched`.
//
// Fences: `src/lib/zipRead.test.ts`, and the two callers' tests
// (`importExport/zip.test.ts`, `lib/studio/folderUpload.test.ts`).

/** What the central directory says about one entry, before any inflate. */
export interface DeclaredZipEntry {
  /** The name as the zip holds it. */
  name: string;
  /** The size once inflated, as the header declares it. */
  size: number;
}

/** The zip has more entries than the caller allows. Pass 1 stopped at the first one over. */
export class ZipTooManyEntries extends Error {
  constructor(readonly limit: number) {
    super(`more than ${limit} entries`);
    this.name = "ZipTooManyEntries";
  }
}

/** The bytes are not a zip that can be read. */
export class ZipUnreadable extends Error {
  constructor() {
    super("not a zip");
    this.name = "ZipUnreadable";
  }
}

/** The stream of pass 2 failed: the zip is damaged. */
export class ZipDamaged extends Error {
  constructor() {
    super("damaged zip");
    this.name = "ZipDamaged";
  }
}

/**
 * Pass 1: list the entries of a zip and inflate none. Throws
 * `ZipTooManyEntries` at entry `maxEntries + 1`, and `ZipUnreadable` for
 * bytes that are not a zip.
 */
export async function listZipEntries(data: Uint8Array, maxEntries: number): Promise<DeclaredZipEntry[]> {
  const { unzipSync } = await import("fflate");
  const declared: DeclaredZipEntry[] = [];
  try {
    // The filter says no to each entry, so nothing is inflated.
    unzipSync(data, {
      filter: (file) => {
        declared.push({ name: file.name, size: file.originalSize });
        if (declared.length > maxEntries) throw new ZipTooManyEntries(maxEntries);
        return false;
      },
    });
  } catch (err) {
    if (err instanceof ZipTooManyEntries) throw err;
    throw new ZipUnreadable();
  }
  return declared;
}

/** The limits of pass 2, counted on the real bytes. */
export interface ZipStreamLimits {
  /** The most bytes in one entry once it is read. */
  maxFileBytes: number;
  /** The most bytes of all the kept entries together, `alreadyBytes` included. */
  maxTotalBytes: number;
  /** Bytes that the caller already counted before this zip. */
  alreadyBytes?: number;
}

/** One entry that pass 2 read in full, at its declared size. */
export interface StreamedZipEntry {
  name: string;
  bytes: Uint8Array;
}

/** An entry whose header declares a size that is not its real size (K-6). */
export interface LyingZipEntry {
  name: string;
  declared: number | undefined;
  real: number;
}

export interface ZipStream {
  /** The kept entries, in stream order. */
  entries: StreamedZipEntry[];
  /** The entries that pass 2 refused for a lying header. They are not counted in `bytes`. */
  lied: LyingZipEntry[];
  /** The bytes of the kept entries. */
  bytes: number;
  /**
   * The entry where a limit stopped the read, or null. When
   * `alreadyBytes + bytes` is over `maxTotalBytes`, the total stopped it.
   * Otherwise that one entry is over `maxFileBytes`.
   */
  over: string | null;
  /** Wanted names that pass 2 met zero times or more than one time. Empty when a limit stopped the read. */
  unmatched: string[];
}

/** The slice of zip bytes in one push. Deflate grows at most about 1030 times, so a chunk stays near 16 MB. */
export const ZIP_PUSH_BYTES = 16 * 1024;

/**
 * Pass 2: stream the entries named in `wanted`. `declared` maps a name to its
 * declared size, from pass 1. Throws `ZipDamaged` when the stream fails.
 */
export async function streamZipEntries(
  data: Uint8Array,
  wanted: ReadonlySet<string>,
  declared: ReadonlyMap<string, number>,
  limits: ZipStreamLimits,
): Promise<ZipStream> {
  const { Unzip, UnzipInflate, UnzipPassThrough } = await import("fflate");
  const already = limits.alreadyBytes ?? 0;
  const entries: StreamedZipEntry[] = [];
  const lied: LyingZipEntry[] = [];
  let bytes = 0;
  let over: string | null = null;
  const met = new Map<string, number>();
  try {
    // A streamed entry is not cut to its declared size.
    const unzipper = new Unzip();
    unzipper.register(UnzipInflate);
    unzipper.register(UnzipPassThrough);
    unzipper.onfile = (file) => {
      if (!wanted.has(file.name)) return;
      met.set(file.name, (met.get(file.name) ?? 0) + 1);
      const chunks: Uint8Array[] = [];
      let real = 0;
      file.ondata = (err, chunk, final) => {
        if (err) throw err;
        if (over !== null) return;
        real += chunk.length;
        if (real > limits.maxFileBytes) {
          over = file.name;
          file.terminate();
          return;
        }
        chunks.push(chunk);
        if (!final) return;
        if (real !== declared.get(file.name)) {
          lied.push({ name: file.name, declared: declared.get(file.name), real });
          return;
        }
        const content = new Uint8Array(real);
        let at = 0;
        for (const c of chunks) {
          content.set(c, at);
          at += c.length;
        }
        bytes += real;
        if (already + bytes > limits.maxTotalBytes) {
          over = file.name;
          return;
        }
        entries.push({ name: file.name, bytes: content });
      };
      file.start();
    };
    let at = 0;
    do {
      const end = Math.min(at + ZIP_PUSH_BYTES, data.length);
      unzipper.push(data.subarray(at, end), end === data.length);
      at = end;
    } while (at < data.length && over === null);
  } catch {
    throw new ZipDamaged();
  }
  const unmatched = over === null ? [...wanted].filter((name) => met.get(name) !== 1) : [];
  return { entries, lied, bytes, over, unmatched };
}

/** Why an entry path is not safe. */
export type UnsafeZipPath = "nul" | "absolute" | "leaves";

/**
 * The safe form of an entry path, with `/` between the parts and no `./`.
 * It refuses a NUL, an absolute path, a drive letter and a `..` part. A
 * trailing `/` (a folder entry) stays. Each caller turns a refusal into its
 * own words.
 */
export function zipEntryPath(raw: string): { path: string } | { unsafe: UnsafeZipPath } {
  if (raw.includes("\0")) return { unsafe: "nul" };
  const path = raw.replace(/\\/g, "/");
  if (path.startsWith("/") || /^[A-Za-z]:/.test(path)) return { unsafe: "absolute" };
  const parts = path.split("/");
  if (parts.some((part) => part === "..")) return { unsafe: "leaves" };
  const kept = parts.filter((part, i) => part !== "." && (part !== "" || i === parts.length - 1));
  return { path: kept.join("/") };
}
