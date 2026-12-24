/**
 * STU-LAND (task 5554): the Knowledge import reads a zip through the one zip reader
 * (`src/lib/zipRead.ts`, STORE-2, task 5573) and gives the same answer as before.
 *
 * `legacyReadZip` and `legacySafeEntryPath` below are copies of `readZip` (`zip.ts`) and of
 * `safeEntryPath` and `checkDeclared` (`limits.ts`) as `origin/main` held them at 548b8403fa,
 * before STORE-2. Do not change them. Each case runs a zip through both readers. The two must
 * give the same entries, bytes, skipped paths and refusals, or throw the same `ImportRefusal`
 * with the same words.
 *
 * Mutation: change a word of a refusal in `zip.ts` or `limits.ts`, keep a lying entry, or cut a
 * read to its declared size. A case below turns red.
 */
import { describe, expect, it } from "vitest";

import { ImportRefusal, MAX_ENTRIES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, mb, safeEntryPath } from "./limits";
import { baseName, isDocumentKind, pageKind } from "./names";
import type { Unreadable } from "./plan";
import { type ZipRead, readZip } from "./zip";
import { readZip as mainReadZip } from "./__parity__/mainZip";

// ── The reference copy of origin/main (548b8403fa). Do not change it. ───────

function legacyShown(text: string): string {
  return text.length > 60 ? `${text.slice(0, 57)}...` : text;
}

function legacySafeEntryPath(raw: string): string {
  if (raw.includes("\0")) throw new ImportRefusal(`The zip has an entry with a NUL in its path. Nothing was imported.`);
  const path = raw.replace(/\\/g, "/");
  if (path.startsWith("/") || /^[A-Za-z]:/.test(path)) {
    throw new ImportRefusal(`The zip has an entry with an absolute path ("${legacyShown(raw)}"). Nothing was imported.`);
  }
  const parts = path.split("/");
  if (parts.some((part) => part === "..")) {
    throw new ImportRefusal(`The zip has an entry that leaves its folder ("${legacyShown(raw)}"). Nothing was imported.`);
  }
  const kept = parts.filter((part, i) => part !== "." && (part !== "" || i === parts.length - 1));
  return kept.join("/");
}

function legacyCheckDeclared(entries: ReadonlyArray<{ name: string; size: number }>, alreadyBytes = 0): void {
  if (entries.length > MAX_ENTRIES) {
    throw new ImportRefusal(
      `The zip has ${entries.length} entries. The limit is ${MAX_ENTRIES}. Nothing was imported.`,
    );
  }
  let total = alreadyBytes;
  for (const entry of entries) {
    legacySafeEntryPath(entry.name);
    if (entry.size > MAX_FILE_BYTES) {
      throw new ImportRefusal(
        `"${legacyShown(entry.name)}" is ${mb(entry.size)} when it is read. The limit for one file is ${mb(MAX_FILE_BYTES)}. Nothing was imported.`,
      );
    }
    total += entry.size;
  }
  if (total > MAX_TOTAL_BYTES) {
    throw new ImportRefusal(
      `The files are ${mb(total)} when they are read. The limit for one import is ${mb(MAX_TOTAL_BYTES)}. Nothing was imported.`,
    );
  }
}

function legacyIsNoise(path: string): boolean {
  return path.startsWith("__MACOSX/") || baseName(path) === ".DS_Store" || baseName(path).startsWith("._");
}

async function legacyReadZip(data: Uint8Array, alreadyBytes = 0): Promise<ZipRead> {
  const { Unzip, UnzipInflate, UnzipPassThrough, unzipSync, strFromU8 } = await import("fflate");
  const declared: Array<{ name: string; size: number }> = [];
  try {
    unzipSync(data, {
      filter: (file) => {
        declared.push({ name: file.name, size: file.originalSize });
        if (declared.length > MAX_ENTRIES) {
          throw new ImportRefusal(`The zip has more than ${MAX_ENTRIES} entries. The limit is ${MAX_ENTRIES}. Nothing was imported.`);
        }
        return false;
      },
    });
  } catch (err) {
    if (err instanceof ImportRefusal) throw err;
    throw new ImportRefusal("This file is not a zip that can be read. Nothing was imported.");
  }
  legacyCheckDeclared(declared, alreadyBytes);

  const wanted = new Set<string>();
  const skipped: string[] = [];
  for (const { name } of declared) {
    const path = legacySafeEntryPath(name);
    if (path.endsWith("/") || legacyIsNoise(path)) continue;
    if (pageKind(path)) wanted.add(name);
    else skipped.push(path);
  }

  const sizeOf = new Map(declared.map((d) => [d.name, d.size]));
  const entries: ZipRead["entries"] = [];
  const refused: Unreadable[] = [];
  let bytes = 0;
  let overFile: string | null = null;
  try {
    const unzipper = new Unzip();
    unzipper.register(UnzipInflate);
    unzipper.register(UnzipPassThrough);
    unzipper.onfile = (file) => {
      if (!wanted.has(file.name)) return;
      const chunks: Uint8Array[] = [];
      let real = 0;
      file.ondata = (err, chunk, final) => {
        if (err) throw err;
        if (overFile !== null) return;
        real += chunk.length;
        if (real > MAX_FILE_BYTES) {
          overFile = file.name;
          file.terminate();
          return;
        }
        chunks.push(chunk);
        if (!final) return;
        const path = legacySafeEntryPath(file.name);
        if (real !== sizeOf.get(file.name)) {
          refused.push({
            file: path,
            reason: `"${baseName(path)}" declares ${sizeOf.get(file.name)} bytes and holds ${real}. It was refused and not cut.`,
          });
          return;
        }
        const content = new Uint8Array(real);
        let at = 0;
        for (const c of chunks) {
          content.set(c, at);
          at += c.length;
        }
        bytes += real;
        if (alreadyBytes + bytes > MAX_TOTAL_BYTES) {
          overFile = file.name;
          return;
        }
        entries.push(isDocumentKind(pageKind(path)) ? { path, text: "", bytes: content } : { path, text: strFromU8(content) });
      };
      file.start();
    };
    unzipper.push(data, true);
  } catch (err) {
    if (err instanceof ImportRefusal) throw err;
    throw new ImportRefusal("This zip is damaged and cannot be read. Nothing was imported.");
  }
  if (overFile !== null) {
    if (alreadyBytes + bytes > MAX_TOTAL_BYTES) {
      throw new ImportRefusal(
        `The files are over ${mb(MAX_TOTAL_BYTES)} when they are read. The limit for one import is ${mb(MAX_TOTAL_BYTES)}. Nothing was imported.`,
      );
    }
    throw new ImportRefusal(
      `"${baseName(overFile)}" is over ${mb(MAX_FILE_BYTES)} when it is read. The limit for one file is ${mb(MAX_FILE_BYTES)}. Nothing was imported.`,
    );
  }
  return { entries, skipped, bytes, refused };
}

// ── The cases ───────────────────────────────────────────────────────────────

async function zipOf(files: Record<string, string | Uint8Array>): Promise<Uint8Array> {
  const { zipSync, strToU8 } = await import("fflate");
  const tree: Record<string, Uint8Array> = {};
  for (const [name, content] of Object.entries(files)) tree[name] = typeof content === "string" ? strToU8(content) : content;
  return zipSync(tree);
}

/** A zip whose headers declare `fake` bytes for each entry. */
function forgeSize(zip: Uint8Array, fake: number): Uint8Array {
  const out = zip.slice();
  const view = new DataView(out.buffer);
  for (let i = 0; i + 4 < out.length; i++) {
    const sig = view.getUint32(i, true);
    if (sig === 0x02014b50) view.setUint32(i + 24, fake, true);
    if (sig === 0x04034b50) view.setUint32(i + 22, fake, true);
  }
  return out;
}

type Outcome = { ok: true; read: ZipRead } | { ok: false; kind: string; message: string };

async function outcome(run: () => Promise<ZipRead>): Promise<Outcome> {
  try {
    return { ok: true, read: await run() };
  } catch (err) {
    const e = err as Error;
    return { ok: false, kind: e?.constructor?.name ?? "unknown", message: String(e?.message) };
  }
}

async function same(data: Uint8Array, alreadyBytes = 0): Promise<Outcome> {
  const before = await outcome(() => legacyReadZip(data, alreadyBytes));
  const now = await outcome(() => readZip(data, alreadyBytes));
  expect(now).toEqual(before);
  return now;
}

describe("the Knowledge zip read is the same as before STORE-2", () => {
  it("a mixed folder: pages, a document, a picture, folders and Mac noise", async () => {
    const got = await same(await zipOf({
      "a/one.md": "# One", "a/two.html": "<p>two</p>", "a/b/deep.markdown": "deep",
      "a/report.pdf": new Uint8Array([37, 80, 68, 70, 1, 2, 3]), "a/pic.png": new Uint8Array([1, 2, 3]),
      "__MACOSX/a/._one.md": "junk", ".DS_Store": "x", "a/._x.md": "y", "./a/dot.md": "dot",
      "été/naïve.md": "non-ASCII", "a\\back.md": "backslash",
    }));
    expect(got.ok).toBe(true);
  });

  it("each lie of a header, with an honest entry beside it (K-6)", async () => {
    await same(forgeSize(await zipOf({ "lie.md": "x".repeat(5000), "ok.md": "fine" }), 10));
    await same(forgeSize(await zipOf({ "big-claim.md": "small" }), 4096));
    await same(await zipOf({ "ok.md": "fine", "also.html": "<b>x</b>" }), 7);
  });

  it("each limit: entries, the declared file, the real file, and the total", async () => {
    const many: Record<string, string> = {};
    for (let i = 0; i <= MAX_ENTRIES; i++) many[`f${i}.md`] = "x";
    expect((await same(await zipOf(many))).ok).toBe(false);
    expect((await same(forgeSize(await zipOf({ "bomb.md": "tiny" }), MAX_FILE_BYTES + 1))).ok).toBe(false);
    const big = new Uint8Array(MAX_FILE_BYTES + 1).fill(97);
    expect((await same(forgeSize(await zipOf({ "a.md": "first", "big.md": big }), 10))).ok).toBe(false);
    expect((await same(await zipOf({ "a.md": "12345" }), MAX_TOTAL_BYTES - 2)).ok).toBe(false);
    expect((await same(await zipOf({ "a.md": "12345" }), MAX_TOTAL_BYTES - 5)).ok).toBe(true);
  });

  it("each unsafe path, and bytes that are not a zip or are damaged", async () => {
    for (const name of ["../evil.md", "a/../../evil.md", "/abs.md", "C:/x.md", "c:x.md", "\\\\server\\x.md",
      `${"long".repeat(30)}/../x.md`]) {
      expect((await same(await zipOf({ [name]: "x" }))).ok, name).toBe(false);
    }
    await same(new Uint8Array([1, 2, 3, 4]));
    const whole = await zipOf({ "a.md": "x".repeat(4000), "b.md": "y".repeat(4000) });
    await same(whole.slice(0, Math.floor(whole.length / 2)));
    const broken = whole.slice();
    broken[40] ^= 0xff;
    await same(broken);
    // The central directory reads, and the deflate data of the first entry is junk: pass 2 fails.
    const junk = whole.slice();
    const view = new DataView(junk.buffer);
    const start = 30 + view.getUint16(26, true) + view.getUint16(28, true);
    junk.fill(0xff, start, start + view.getUint32(18, true));
    const damaged = await same(junk);
    expect(damaged).toEqual({ ok: false, kind: "ImportRefusal", message: "This zip is damaged and cannot be read. Nothing was imported." });
  });

  it("the entry path rule gives the same path or the same refusal", () => {
    const run = (f: (raw: string) => string, raw: string): string => {
      try {
        return `path:${f(raw)}`;
      } catch (err) {
        return `refused:${(err as Error).message}`;
      }
    };
    for (const raw of ["a/b.md", "./a/./b.md", "a//b.md", "dir/", "a\\b\\c.md", "/x", "\\x", "C:\\x", "z:y",
      "a/../b", "..", "a\0b", `${"n".repeat(70)}/../x`, "", ".", "a/.", "a/./"]) {
      expect(run(safeEntryPath, raw), raw).toBe(run(legacySafeEntryPath, raw));
    }
  });
});

// ── The same zip through the real reader of origin/main (STORE-2 review, P2-3) ──────────────
//
// `__parity__/mainZip.ts` and `mainLimits.ts` are verbatim copies of `origin/main` at 8a0cedcf7e
// (`git show origin/main:<path>`). Only their import paths change. Do not edit them. The odd zips
// below come from a raw writer, because `zipSync` makes none of them.

interface RawEntry2 {
  /** The name in the local header. */
  name: string;
  /** The name in the central directory. It is `name` unless a case sets it. */
  centralName?: string;
  data: Uint8Array;
  /** 0 is stored. 8 is deflate, and `data` is then the raw deflate stream. */
  method: 0 | 8;
  /** The real size once inflated. */
  size: number;
  declared?: number;
  descriptor?: boolean;
  zip64?: boolean;
  /** The Unix mode, for a symlink (0o120777). */
  mode?: number;
}

function crc32(data: Uint8Array): number {
  let c = ~0;
  for (const b of data) {
    c ^= b;
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
  }
  return ~c >>> 0;
}

function rawZip(entries: RawEntry2[], rawCrc?: (e: RawEntry2) => number): Uint8Array {
  const enc = new TextEncoder();
  const parts: Uint8Array[] = [];
  const central: Uint8Array[] = [];
  let at = 0;
  const push = (b: Uint8Array): void => {
    parts.push(b);
    at += b.length;
  };
  const u16 = (v: DataView, o: number, n: number): void => v.setUint16(o, n, true);
  const u32 = (v: DataView, o: number, n: number): void => v.setUint32(o, n, true);
  for (const e of entries) {
    const name = enc.encode(e.name);
    const cname = enc.encode(e.centralName ?? e.name);
    const declared = e.declared ?? e.size;
    const crc = rawCrc ? rawCrc(e) : 0;
    const extra64 = (): Uint8Array => {
      const x = new Uint8Array(20);
      const v = new DataView(x.buffer);
      u16(v, 0, 1);
      u16(v, 2, 16);
      v.setBigUint64(4, BigInt(declared), true);
      v.setBigUint64(12, BigInt(e.data.length), true);
      return x;
    };
    const extra = e.zip64 ? extra64() : new Uint8Array(0);
    const flags = e.descriptor ? 8 : 0;
    const local = new Uint8Array(30 + name.length + extra.length);
    const lv = new DataView(local.buffer);
    u32(lv, 0, 0x04034b50);
    u16(lv, 4, e.zip64 ? 45 : 20);
    u16(lv, 6, flags);
    u16(lv, 8, e.method);
    u32(lv, 14, e.descriptor ? 0 : crc);
    u32(lv, 18, e.descriptor ? 0 : e.zip64 ? 0xffffffff : e.data.length);
    u32(lv, 22, e.descriptor ? 0 : e.zip64 ? 0xffffffff : declared);
    u16(lv, 26, name.length);
    u16(lv, 28, extra.length);
    local.set(name, 30);
    local.set(extra, 30 + name.length);
    const offset = at;
    push(local);
    push(e.data);
    if (e.descriptor) {
      const d = new Uint8Array(16);
      const dv = new DataView(d.buffer);
      u32(dv, 0, 0x08074b50);
      u32(dv, 4, crc);
      u32(dv, 8, e.data.length);
      u32(dv, 12, declared);
      push(d);
    }
    const c = new Uint8Array(46 + cname.length + extra.length);
    const cv = new DataView(c.buffer);
    u32(cv, 0, 0x02014b50);
    u16(cv, 4, 0x031e);
    u16(cv, 6, e.zip64 ? 45 : 20);
    u16(cv, 8, flags);
    u16(cv, 10, e.method);
    u32(cv, 16, crc);
    u32(cv, 20, e.zip64 ? 0xffffffff : e.data.length);
    u32(cv, 24, e.zip64 ? 0xffffffff : declared);
    u16(cv, 28, cname.length);
    u16(cv, 30, extra.length);
    if (e.mode !== undefined) u32(cv, 38, (e.mode << 16) >>> 0);
    u32(cv, 42, offset);
    c.set(cname, 46);
    c.set(extra, 46 + cname.length);
    central.push(c);
  }
  const cdStart = at;
  for (const c of central) push(c);
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  u32(ev, 0, 0x06054b50);
  u16(ev, 8, entries.length);
  u16(ev, 10, entries.length);
  u32(ev, 12, at - cdStart);
  u32(ev, 16, cdStart);
  push(end);
  const out = new Uint8Array(at);
  let o = 0;
  for (const p of parts) {
    out.set(p, o);
    o += p.length;
  }
  return out;
}

async function deflated(text: string | Uint8Array): Promise<{ data: Uint8Array; size: number; crc: number }> {
  const { deflateSync, strToU8 } = await import("fflate");
  const raw = typeof text === "string" ? strToU8(text) : text;
  return { data: deflateSync(raw), size: raw.length, crc: crc32(raw) };
}

async function sameAsMain(data: Uint8Array, alreadyBytes = 0): Promise<Outcome> {
  const before = await outcome(() => mainReadZip(data, alreadyBytes));
  const now = await outcome(() => readZip(data, alreadyBytes));
  expect(now).toEqual(before);
  return now;
}

describe("the Knowledge zip read is the same as the real reader of origin/main", () => {
  it("the ordinary zips of the cases above", async () => {
    const got = await sameAsMain(await zipOf({ "a/one.md": "# One", "a/two.html": "<p>two</p>", "pic.png": new Uint8Array([1, 2]) }));
    expect(got.ok).toBe(true);
  });

  it("a data descriptor: the local header holds no size", async () => {
    const d = await deflated("# with a descriptor");
    const got = await sameAsMain(rawZip([{ name: "d.md", data: d.data, method: 8, size: d.size, descriptor: true }], () => d.crc));
    expect(got.ok).toBe(true);
    if (got.ok) expect(got.read.entries.map((e) => e.path)).toEqual(["d.md"]);
  });

  it("a zip64 entry: both headers hold 0xFFFFFFFF and the extra field holds the sizes", async () => {
    const d = await deflated("# zip64");
    await sameAsMain(rawZip([{ name: "z.md", data: d.data, method: 8, size: d.size, zip64: true }], () => d.crc));
  });

  it("a symlink entry: the mode says link and the data is the target", async () => {
    const target = new TextEncoder().encode("../../etc/passwd");
    await sameAsMain(rawZip([
      { name: "link.md", data: target, method: 0, size: target.length, mode: 0o120777 },
      { name: "ok.md", data: new TextEncoder().encode("fine"), method: 0, size: 4 },
    ]));
  });

  it("a duplicate name, in two entries", async () => {
    const a = new TextEncoder().encode("first");
    const b = new TextEncoder().encode("second one");
    await sameAsMain(rawZip([
      { name: "dup.md", data: a, method: 0, size: a.length },
      { name: "dup.md", data: b, method: 0, size: b.length },
    ]));
  });

  it("a local name that differs from the central name", async () => {
    const a = new TextEncoder().encode("hello");
    await sameAsMain(rawZip([{ name: "local.md", centralName: "central.md", data: a, method: 0, size: a.length }]));
    await sameAsMain(rawZip([{ name: "../evil.md", centralName: "fine.md", data: a, method: 0, size: a.length }]));
    await sameAsMain(rawZip([{ name: "fine.md", centralName: "../evil.md", data: a, method: 0, size: a.length }]));
  });

  it("a lying header that holds a bomb: the entry inflates over the limit", async () => {
    const big = await deflated(new Uint8Array(MAX_FILE_BYTES + 1).fill(97));
    const got = await sameAsMain(rawZip([{ name: "a.md", data: big.data, method: 8, size: big.size, declared: 10 }], () => big.crc));
    expect(got).toEqual({ ok: false, kind: "ImportRefusal", message: expect.stringContaining('"a.md" is over 25 MB') });
  });

  it("a lying header over the limit, and a damaged entry 100 KB later: both refuse and import nothing", async () => {
    // The ONE accepted difference from origin/main. Main pushes the whole zip, so it meets the damaged
    // entry and says "This zip is damaged". The branch pushes 16 KB slices and stops at the limit, so it
    // never reads the damaged entry and names the file that is over. Both refuse, and neither imports.
    const big = await deflated(new Uint8Array(MAX_FILE_BYTES + 1).fill(97));
    const pad = new Uint8Array(100 * 1024).fill(7);
    const junk = new Uint8Array(2000).fill(0xff);
    const zip = rawZip([
      { name: "a.md", data: big.data, method: 8, size: big.size, declared: 10 },
      { name: "pad.png", data: pad, method: 0, size: pad.length },
      { name: "b.md", data: junk, method: 8, size: 5000 },
    ], () => big.crc);
    const before = await outcome(() => mainReadZip(zip));
    const now = await outcome(() => readZip(zip));
    expect(before).toEqual({ ok: false, kind: "ImportRefusal", message: "This zip is damaged and cannot be read. Nothing was imported." });
    expect(now).toEqual({ ok: false, kind: "ImportRefusal", message: expect.stringMatching(/^"a\.md" is over .* MB when it is read\./) });
  });
});
