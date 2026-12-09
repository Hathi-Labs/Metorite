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
