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
// ⚠️ Both passes need the whole zip in memory. `openBlobZip` does not: it takes
// a `Blob`, and it holds the list and one entry at most (FILES-6b, for a
// WhatsApp export of 256 MB on a phone).
//
// Fences: `src/lib/zipRead.test.ts`, `src/lib/zipReadBlob.test.ts`, and the two callers' tests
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

// ── The reader of a Blob (FILES-6b, task 6840) ──────────────────────────────

/** The zip is over a limit of the caller: its bytes, its list or its count of entries. */
export class ZipOverLimit extends Error {
  constructor() {
    super("over a limit");
    this.name = "ZipOverLimit";
  }
}

/** A zip64. Its sizes and places stand in fields that this reader does not read. */
export class ZipIsZip64 extends Error {
  constructor() {
    super("zip64");
    this.name = "ZipIsZip64";
  }
}

/** The browser cannot read the file any more: it moved, or its folder went away. */
export class ZipGone extends Error {
  constructor() {
    super("the file went away");
    this.name = "ZipGone";
  }
}

/** The part of a `Blob` that the reader uses. */
export type BlobLike = Pick<Blob, "size" | "slice">;

export interface BlobZipLimits {
  maxBytes: number;
  maxEntries: number;
  /** The most bytes of the list at the end of the zip. */
  maxListBytes: number;
}

/** One entry, as the list at the end of the zip says it. */
export interface BlobZipEntry {
  /** The name as the zip holds it. It is no path that is safe to write. */
  readonly name: string;
  /** The declared size, once inflated. */
  readonly size: number;
  readonly packed: number;
  readonly method: number;
  readonly flags: number;
  readonly crc: number;
  readonly at: number;
}

/** Why an entry does not come back. */
export type EntryRefused = "encrypted" | "method" | "too_large" | "lied" | "damaged";

export interface BlobZip {
  readonly entries: readonly BlobZipEntry[];
  /**
   * One entry in full, or the reason why not. Its size, its CRC-32 and its
   * place are checked. Throws `ZipGone`, or the reason of `signal`.
   */
  read(entry: BlobZipEntry, maxBytes: number, signal?: AbortSignal): Promise<Uint8Array | { refused: EntryRefused }>;
}

const END_BYTES = 22;
const LOCATOR_BYTES = 20;
const LISTED_BYTES = 46;
const HEADER_BYTES = 30;
/** The end record, the longest comment behind it, and the zip64 locator before it. */
export const ZIP_TAIL_BYTES = END_BYTES + 0xffff + LOCATOR_BYTES;
/**
 * The most bytes that an honest packer needs for *size* bytes. Data that does not
 * pack grows by 4 % at worst (zlib with its smallest memory), and by 0.1 % as a
 * rule. An entry over this holds bytes that its size does not name.
 */
const mostPacked = (size: number) => size + Math.ceil(size / 16) + 1024;
/** How much of a packed entry one read takes from the disk. */
const READ_BYTES = 256 * 1024;

async function bytesOf(blob: BlobLike, from: number, to: number): Promise<Uint8Array> {
  let buffer: ArrayBuffer;
  try {
    buffer = await blob.slice(from, to).arrayBuffer();
  } catch {
    throw new ZipGone();
  }
  if (buffer.byteLength !== to - from) throw new ZipGone();
  return new Uint8Array(buffer);
}

const viewOf = (b: Uint8Array) => new DataView(b.buffer, b.byteOffset, b.byteLength);

/** Some phones write UTF-8 and do not set its flag, so UTF-8 comes first. */
function entryName(raw: Uint8Array): string {
  try {
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(raw);
  } catch {
    return new TextDecoder("windows-1252").decode(raw);
  }
}

let crcTable: Uint32Array | null = null;

function crcOf(bytes: Uint8Array): number {
  if (crcTable === null) {
    crcTable = new Uint32Array(256);
    for (let n = 0; n < 256; n += 1) {
      let c = n;
      for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      crcTable[n] = c;
    }
  }
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i += 1) crc = crcTable[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

/** The place and the size of the list, from the last bytes of the zip. */
function findList(tail: Uint8Array, tailAt: number): { at: number; bytes: number; count: number } {
  const view = viewOf(tail);
  let end = tail.length - END_BYTES;
  // The comment must end where the zip ends. Else these marks are its text.
  while (
    end >= 0 &&
    !(view.getUint32(end, true) === 0x06054b50 && end + END_BYTES + view.getUint16(end + 20, true) === tail.length)
  ) end -= 1;
  if (end < 0) throw new ZipUnreadable();
  const [disk, listDisk, here, count] = [4, 6, 8, 10].map((o) => view.getUint16(end + o, true));
  const [bytes, at] = [12, 16].map((o) => view.getUint32(end + o, true));
  const locator = end >= LOCATOR_BYTES && view.getUint32(end - LOCATOR_BYTES, true) === 0x07064b50;
  if (locator || here === 0xffff || count === 0xffff || bytes === 0xffffffff || at === 0xffffffff) {
    throw new ZipIsZip64();
  }
  if (disk !== 0 || listDisk !== 0 || here !== count || at + bytes > tailAt + end) throw new ZipUnreadable();
  return { at, bytes, count };
}

function parseList(list: Uint8Array, count: number): BlobZipEntry[] {
  const view = viewOf(list);
  const out: BlobZipEntry[] = [];
  let p = 0;
  for (let i = 0; i < count; i += 1) {
    if (p + LISTED_BYTES > list.length || view.getUint32(p, true) !== 0x02014b50) throw new ZipUnreadable();
    const [nameBytes, extra, comment] = [28, 30, 32].map((o) => view.getUint16(p + o, true));
    const [crc, packed, size] = [16, 20, 24].map((o) => view.getUint32(p + o, true));
    const at = view.getUint32(p + 42, true);
    const next = p + LISTED_BYTES + nameBytes + extra + comment;
    if (next > list.length) throw new ZipUnreadable();
    if (packed === 0xffffffff || size === 0xffffffff || at === 0xffffffff) throw new ZipIsZip64();
    out.push({
      name: entryName(list.subarray(p + LISTED_BYTES, p + LISTED_BYTES + nameBytes)),
      size, packed, crc, at,
      flags: view.getUint16(p + 8, true),
      method: view.getUint16(p + 10, true),
    });
    p = next;
  }
  return out;
}

/** The bytes of an entry that grow past its declared size stop the read. */
class Lied extends Error {}

/**
 * Open a zip and read its list, and no entry. Throws `ZipOverLimit`,
 * `ZipIsZip64`, `ZipUnreadable` or `ZipGone`.
 */
export async function openBlobZip(blob: BlobLike, limits: BlobZipLimits): Promise<BlobZip> {
  if (blob.size > limits.maxBytes) throw new ZipOverLimit();
  if (blob.size < END_BYTES) throw new ZipUnreadable();
  const tailAt = Math.max(0, blob.size - ZIP_TAIL_BYTES);
  const list = findList(await bytesOf(blob, tailAt, blob.size), tailAt);
  if (list.count > limits.maxEntries || list.bytes > limits.maxListBytes) throw new ZipOverLimit();
  const entries = parseList(await bytesOf(blob, list.at, list.at + list.bytes), list.count);

  async function read(
    entry: BlobZipEntry,
    maxBytes: number,
    signal?: AbortSignal,
  ): Promise<Uint8Array | { refused: EntryRefused }> {
    // Bit 0 is a password, and bit 6 is the strong form of it.
    if (entry.flags & 0x41) return { refused: "encrypted" };
    if (entry.method !== 0 && entry.method !== 8) return { refused: "method" };
    if (entry.size > maxBytes) return { refused: "too_large" };
    if (entry.method === 0 ? entry.packed !== entry.size : entry.packed > mostPacked(entry.size)) {
      return { refused: "lied" };
    }
    if (entry.at + HEADER_BYTES > list.at) return { refused: "damaged" };
    signal?.throwIfAborted();
    const header = viewOf(await bytesOf(blob, entry.at, entry.at + HEADER_BYTES));
    // The sizes of this header can be zero (a data descriptor), so the list gives them.
    if (header.getUint32(0, true) !== 0x04034b50 || header.getUint16(8, true) !== entry.method) {
      return { refused: "damaged" };
    }
    const from = entry.at + HEADER_BYTES + header.getUint16(26, true) + header.getUint16(28, true);
    const to = from + entry.packed;
    if (to > list.at) return { refused: "damaged" };

    const out = new Uint8Array(entry.size);
    let real = 0;
    const take = (chunk: Uint8Array) => {
      if (real + chunk.length > out.length) throw new Lied();
      out.set(chunk, real);
      real += chunk.length;
    };
    const { Inflate } = await import("fflate");
    const inflate = entry.method === 8 ? new Inflate(take) : null;
    try {
      for (let at = from; at < to; at += READ_BYTES) {
        signal?.throwIfAborted();
        const part = await bytesOf(blob, at, Math.min(at + READ_BYTES, to));
        if (inflate === null) {
          take(part);
          continue;
        }
        // One push inflates all that it gets, so a bomb stops after one small push.
        for (let p = 0; p < part.length; p += ZIP_PUSH_BYTES) {
          const end = Math.min(p + ZIP_PUSH_BYTES, part.length);
          inflate.push(part.subarray(p, end), at + end === to);
        }
      }
    } catch (err) {
      signal?.throwIfAborted();
      if (err instanceof ZipGone) throw err;
      return { refused: err instanceof Lied ? "lied" : "damaged" };
    }
    if (real !== entry.size) return { refused: "lied" };
    return crcOf(out) === entry.crc ? out : { refused: "damaged" };
  }

  return { entries, read };
}
