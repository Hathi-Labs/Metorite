/**
 * The zip reader of a Blob (FILES-6b, task 6840, `team_chats.md` §7.15.9). It
 * holds the list and one entry, so a phone can open an export of 256 MB. Each
 * case here is a zip from a stranger.
 */
import { deflateRawSync } from "node:zlib";

import { beforeAll, describe, expect, it, vi } from "vitest";

import {
  ZIP_PUSH_BYTES,
  ZIP_TAIL_BYTES,
  ZipGone,
  ZipIsZip64,
  ZipOverLimit,
  ZipUnreadable,
  openBlobZip,
  type BlobLike,
  type EntryRefused,
} from "./zipRead";

const MB = 1024 * 1024;
const LIMITS = { maxBytes: 256 * MB, maxEntries: 20_000, maxListBytes: 8 * MB };
const enc = new TextEncoder();

/** The size of each push into the inflater. One push gives all of its output at one time. */
const pushes = vi.hoisted(() => [] as number[]);
vi.mock("fflate", async (original) => {
  const real = await original<typeof import("fflate")>();
  class Inflate extends real.Inflate {
    push(chunk: Uint8Array, final?: boolean) {
      pushes.push(chunk.length);
      super.push(chunk, final);
    }
  }
  return { ...real, Inflate };
});

let fflate: typeof import("fflate");
beforeAll(async () => {
  fflate = await import("fflate");
});

function crc32(b: Uint8Array): number {
  let c = 0xffffffff;
  for (const x of b) {
    c ^= x;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  return (c ^ 0xffffffff) >>> 0;
}

interface Made {
  name: string | Uint8Array;
  data: Uint8Array;
  method?: number;
  /** The packed bytes of another packer. */
  raw?: Uint8Array;
  flags?: number;
  /** What the list says, when it is not true. */
  says?: { size?: number; packed?: number; crc?: number; at?: number };
  /** Zero sizes in the header of the entry, with a data descriptor behind it. */
  descriptor?: boolean;
}

/** The bytes of a record: `[value, bytes]` pairs, low byte first. */
function record(...fields: [number, 2 | 4][]): Uint8Array {
  const out: number[] = [];
  for (const [v, n] of fields) for (let i = 0; i < n; i += 1) out.push(Math.floor(v / 2 ** (8 * i)) & 0xff);
  return new Uint8Array(out);
}
const join = (...parts: Uint8Array[]) => new Uint8Array(Buffer.concat(parts));

interface End { comment?: Uint8Array; count?: number; listAt?: number; listBytes?: number; before?: Uint8Array }

function zipParts(files: Made[], end: End = {}, start = 0): Uint8Array {
  const body: Uint8Array[] = [];
  const list: Uint8Array[] = [];
  let at = start;
  for (const f of files) {
    const method = f.method ?? 8;
    const name = typeof f.name === "string" ? enc.encode(f.name) : f.name;
    const packed = f.raw ?? (method === 8 ? fflate.deflateSync(f.data) : f.data);
    const crc = f.says?.crc ?? crc32(f.data);
    const size = f.says?.size ?? f.data.length;
    const [c, p, s] = f.descriptor ? [0, 0, 0] : [crc, packed.length, size];
    const flags = (f.flags ?? 0) | (f.descriptor ? 8 : 0);
    const local = join(
      record([0x04034b50, 4], [20, 2], [flags, 2], [method, 2], [0, 4], [c, 4], [p, 4], [s, 4], [name.length, 2], [0, 2]),
      name, packed,
      f.descriptor ? record([0x08074b50, 4], [crc, 4], [packed.length, 4], [size, 4]) : new Uint8Array(),
    );
    list.push(record(
      [0x02014b50, 4], [20, 2], [20, 2], [flags, 2], [method, 2], [0, 4], [crc, 4], [f.says?.packed ?? packed.length, 4],
      [size, 4], [name.length, 2], [0, 4], [0, 2], [0, 2], [0, 4], [f.says?.at ?? at, 4],
    ), name);
    body.push(local);
    at += local.length;
  }
  const central = join(...list);
  const comment = end.comment ?? new Uint8Array();
  const count = end.count ?? files.length;
  return join(
    ...body, central, end.before ?? new Uint8Array(),
    record([0x06054b50, 4], [0, 4], [count, 2], [count, 2], [end.listBytes ?? central.length, 4], [end.listAt ?? at, 4], [comment.length, 2]),
    comment,
  );
}

const blobOf = (b: Uint8Array) => new Blob([b as BlobPart]);
const open = (files: Made[], end?: End) => openBlobZip(blobOf(zipParts(files, end)), LIMITS);

async function readOnly(made: Made, max = 16 * MB) {
  const zip = await open([made]);
  return zip.read(zip.entries[0], max);
}
const refused = (why: EntryRefused) => ({ refused: why });

/** A blob that counts what a slice gives, and can hold a big hole of zeros. */
function counted(parts: { at: number; bytes: Uint8Array }[], size: number) {
  const seen = { total: 0, largest: 0, slices: 0 };
  const blob: BlobLike = {
    size,
    slice: (from = 0, to = size) =>
      ({
        arrayBuffer: async () => {
          const out = new Uint8Array(to - from);
          for (const p of parts) {
            const a = Math.max(from, p.at);
            const b = Math.min(to, p.at + p.bytes.length);
            if (a < b) out.set(p.bytes.subarray(a - p.at, b - p.at), a - from);
          }
          seen.total += out.length;
          seen.largest = Math.max(seen.largest, out.length);
          seen.slices += 1;
          return out.buffer;
        },
      }) as Blob,
  };
  return { blob, seen };
}

describe("openBlobZip reads an honest zip", () => {
  it("a packed entry, a stored entry, and one with a data descriptor", async () => {
    const data = new Uint8Array(700_000).map((_, i) => (i * 7919) & 0xff);
    const zip = await open([
      { name: "a.jpg", data },
      { name: "dir/b.pdf", data: enc.encode("stored"), method: 0 },
      { name: "c.jpg", data, descriptor: true },
    ]);
    expect(zip.entries.map((e) => [e.name, e.size])).toEqual([["a.jpg", 700_000], ["dir/b.pdf", 6], ["c.jpg", 700_000]]);
    for (const e of zip.entries) {
      const want = e.size === 6 ? enc.encode("stored") : data;
      expect(Buffer.compare(Buffer.from((await zip.read(e, 16 * MB)) as Uint8Array), Buffer.from(want))).toBe(0);
    }
  });

  it("a zip of the library itself, and a zip with a long comment that holds the end mark", async () => {
    const own = fflate.zipSync({ "x.txt": enc.encode("hello") });
    const zip = await openBlobZip(blobOf(own), LIMITS);
    expect(Buffer.from((await zip.read(zip.entries[0], 10)) as Uint8Array).toString()).toBe("hello");
    const comment = new Uint8Array(0xffff).fill(32);
    comment.set(record([0x06054b50, 4]), 100);
    expect((await open([{ name: "y", data: enc.encode("1") }], { comment })).entries).toHaveLength(1);
  });

  it("a name with no UTF-8 flag, and a name of an old code page", async () => {
    const names = (await open([
      { name: "चालान.pdf", data: new Uint8Array(1) },
      { name: new Uint8Array([0x63, 0x61, 0x66, 0xe9]), data: new Uint8Array(1) },
    ])).entries.map((e) => e.name);
    expect(names).toEqual(["चालान.pdf", "café"]);
  });

  it("an entry with no bytes", async () => {
    expect(await readOnly({ name: "e", data: new Uint8Array(), method: 0 })).toEqual(new Uint8Array());
  });
});

describe("openBlobZip holds the list and one entry", () => {
  it("opens 256 MB, and reads no more than the end, the list and the entry", async () => {
    const photo = new Uint8Array(3 * MB).map((_, i) => (i * 31) & 0xff);
    const at = 200 * MB;
    const tail = zipParts([{ name: "p.jpg", data: photo, method: 0 }], {}, at);
    const size = 256 * MB;
    // The list and the end go to the last bytes. The photo stands in the middle.
    const listAt = 30 + 5 + photo.length;
    const last = tail.slice(listAt);
    new DataView(last.buffer).setUint32(last.length - 6, size - last.length, true);
    const { blob, seen } = counted([{ at, bytes: tail.subarray(0, listAt) }, { at: size - last.length, bytes: last }], size);

    const zip = await openBlobZip(blob, LIMITS);
    const list = last.length - 22;
    expect(seen).toEqual({ total: ZIP_TAIL_BYTES + list, largest: ZIP_TAIL_BYTES, slices: 2 });
    const got = await zip.read(zip.entries[0], 16 * MB);
    expect(Buffer.compare(Buffer.from(got as Uint8Array), Buffer.from(photo))).toBe(0);
    expect(seen.total).toBe(ZIP_TAIL_BYTES + list + 30 + photo.length);
    expect(seen.largest).toBeLessThanOrEqual(256 * 1024);
  });

  it("refuses more bytes, more entries and a longer list before it reads them", async () => {
    const over = counted([], 256 * MB + 1);
    await expect(openBlobZip(over.blob, LIMITS)).rejects.toBeInstanceOf(ZipOverLimit);
    expect(over.seen.slices).toBe(0);
    const bytes = zipParts([{ name: "a", data: enc.encode("a") }, { name: "b", data: enc.encode("b") }]);
    for (const limit of [{ maxEntries: 1 }, { maxListBytes: 50 }]) {
      const { blob, seen } = counted([{ at: 0, bytes }], bytes.length);
      await expect(openBlobZip(blob, { ...LIMITS, ...limit })).rejects.toBeInstanceOf(ZipOverLimit);
      expect(seen.slices).toBe(1);
    }
  });

  it("refuses an entry over the limit from its declared size, with no read", async () => {
    const bytes = zipParts([{ name: "v.mp4", data: new Uint8Array(1), says: { size: 16 * MB + 1 } }]);
    const { blob, seen } = counted([{ at: 0, bytes }], bytes.length);
    const zip = await openBlobZip(blob, LIMITS);
    const before = seen.slices;
    expect(await zip.read(zip.entries[0], 16 * MB)).toEqual(refused("too_large"));
    expect(seen.slices).toBe(before);
  });
});

describe("openBlobZip refuses a zip that is not honest", () => {
  it.each<[string, Made, EntryRefused]>([
    ["a password", { name: "a", data: new Uint8Array(9), flags: 1 }, "encrypted"],
    ["a strong password", { name: "a", data: new Uint8Array(9), flags: 0x40 }, "encrypted"],
    ["an unknown method", { name: "a", data: new Uint8Array(9), method: 12 }, "method"],
    ["more bytes than it declares", { name: "a", data: new Uint8Array(99), says: { size: 9 } }, "lied"],
    ["fewer bytes than it declares", { name: "a", data: new Uint8Array(9), says: { size: 99 } }, "lied"],
    ["a stored size that is not true", { name: "a", data: new Uint8Array(9), method: 0, says: { size: 8 } }, "lied"],
    ["a wrong CRC", { name: "a", data: new Uint8Array(9), says: { crc: 1 } }, "damaged"],
    ["a place past the entries", { name: "a", data: new Uint8Array(9), says: { at: 0x7fffffff } }, "damaged"],
    ["a packed size past the entries", { name: "a", data: new Uint8Array(9), says: { packed: 900 } }, "damaged"],
    ["a place in the middle of nothing", { name: "a", data: new Uint8Array(99), method: 0, says: { at: 3 } }, "damaged"],
  ])("%s", async (_, made, why) => {
    expect(await readOnly(made)).toEqual(refused(why));
  });

  it("refuses a bomb of 64 MB that declares 16 MB", async () => {
    const bytes = zipParts([{ name: "b.jpg", data: new Uint8Array(64 * MB), says: { size: 16 * MB, crc: 0 } }]);
    const zip = await openBlobZip(blobOf(bytes), LIMITS);
    expect(await zip.read(zip.entries[0], 16 * MB)).toEqual(refused("lied"));
  }, 30_000);

  it("stops at the declared size, and reads the rest of a lying entry never", async () => {
    // Noise does not pack, so the bytes that a slice gives count the real bytes too.
    let n = 1;
    const noise = new Uint8Array(6 * MB).map(() => (n = (n * 48271) % 2147483647) & 0xff);
    const bytes = zipParts([{ name: "b.jpg", data: noise, says: { size: MB } }]);
    const { blob, seen } = counted([{ at: 0, bytes }], bytes.length);
    const zip = await openBlobZip(blob, LIMITS);
    const before = seen.total;
    expect(await zip.read(zip.entries[0], 16 * MB)).toEqual(refused("lied"));
    expect(seen.total - before).toBeLessThanOrEqual(1.5 * MB);
  });

  it("gives the inflater 16 KB at a time, so one push never holds a whole bomb", async () => {
    const bytes = zipParts([{ name: "b.jpg", data: new Uint8Array(64 * MB), says: { size: 16 * MB, crc: 0 } }]);
    const zip = await openBlobZip(blobOf(bytes), LIMITS);
    pushes.length = 0;
    await zip.read(zip.entries[0], 16 * MB);
    expect(pushes.length).toBeGreaterThan(0);
    expect(Math.max(...pushes)).toBe(ZIP_PUSH_BYTES);
    expect(pushes.length * ZIP_PUSH_BYTES).toBeLessThan(bytes.length);
  }, 30_000);

  it("refuses a packed size that no packer needs, before it reads the entry", async () => {
    const raw = new Uint8Array(3 * MB);
    raw.set(fflate.deflateSync(new Uint8Array(1000)));
    const bytes = zipParts([{ name: "b.jpg", data: new Uint8Array(1000), raw }]);
    const { blob, seen } = counted([{ at: 0, bytes }], bytes.length);
    const zip = await openBlobZip(blob, LIMITS);
    const before = seen.slices;
    expect(await zip.read(zip.entries[0], 16 * MB)).toEqual(refused("lied"));
    expect(seen.slices).toBe(before);
  });

  it("takes data that does not pack, of each packer at its worst, and a stored entry", async () => {
    let n = 7;
    for (const size of [1, 1000, 50_000, 3 * MB]) {
      const data = new Uint8Array(size).map(() => (n = (n * 48271) % 2147483647) >> 7);
      const packed = [undefined, ...[1, 8, 9].map((memLevel) => new Uint8Array(deflateRawSync(data, { level: 1, memLevel })))];
      const zip = await open([...packed.map((raw, i) => ({ name: `${i}`, data, raw })), { name: "s", data, method: 0 }]);
      for (const e of zip.entries) expect((await zip.read(e, 16 * MB) as Uint8Array).length, `${size} ${e.name} ${e.packed}`).toBe(size);
    }
  });

  it("an entry that lies over the list is damaged, also when it ends inside the zip", async () => {
    const made: Made = { name: "a", data: new Uint8Array(40), method: 0 };
    const { blob, seen } = (() => {
      const bytes = zipParts([{ ...made, says: { packed: 50, size: 50 } }]);
      return counted([{ at: 0, bytes }], bytes.length);
    })();
    const zip = await openBlobZip(blob, LIMITS);
    const before = seen.total;
    expect(await zip.read(zip.entries[0], MB)).toEqual(refused("damaged"));
    expect(seen.total - before).toBe(30);
  });

  it("a zip64, by its marks and by its locator", async () => {
    const one = [{ name: "a", data: new Uint8Array(1) }];
    const ends: End[] = [
      { count: 0xffff }, { listAt: 0xffffffff }, { listBytes: 0xffffffff }, { before: record([0x07064b50, 4], [0, 4], [0, 4], [0, 4], [1, 4]) },
    ];
    for (const end of ends) await expect(open(one, end)).rejects.toBeInstanceOf(ZipIsZip64);
    await expect(open([{ ...one[0], says: { size: 0xffffffff } }])).rejects.toBeInstanceOf(ZipIsZip64);
  });

  it("bytes that are no zip, a cut zip, and a list that is not where the end says", async () => {
    const one = [{ name: "a", data: new Uint8Array(1) }];
    const whole = zipParts(one);
    for (const b of [new Uint8Array(3), new Uint8Array(500), whole.slice(0, -1), whole.slice(0, 60)]) {
      await expect(openBlobZip(blobOf(b), LIMITS)).rejects.toBeInstanceOf(ZipUnreadable);
    }
    for (const end of [{ count: 2 }, { listAt: 1 }, { listAt: 90_000 }]) {
      await expect(open(one, end)).rejects.toBeInstanceOf(ZipUnreadable);
    }
  });
});

describe("openBlobZip and a file that goes away", () => {
  const gone = (): BlobLike => ({
    size: 5000,
    slice: () => ({ arrayBuffer: () => Promise.reject(new DOMException("x", "NotReadableError")) }) as unknown as Blob,
  });
  it("says so at the list", async () => {
    await expect(openBlobZip(gone(), LIMITS)).rejects.toBeInstanceOf(ZipGone);
  });
  it("says so in the middle of an entry, and does not call the entry damaged", async () => {
    const bytes = zipParts([{ name: "a", data: new Uint8Array(9), method: 0 }]);
    const { blob } = counted([{ at: 0, bytes }], bytes.length);
    let reads = 0;
    const flaky: BlobLike = { size: blob.size, slice: (a, b) => ((reads += 1) > 3 ? gone().slice() : blob.slice(a, b)) };
    const zip = await openBlobZip(flaky, LIMITS);
    await expect(zip.read(zip.entries[0], MB)).rejects.toBeInstanceOf(ZipGone);
  });
  it("reads no more after an abort", async () => {
    const bytes = zipParts([{ name: "a", data: new Uint8Array(9), method: 0 }]);
    const { blob, seen } = counted([{ at: 0, bytes }], bytes.length);
    const zip = await openBlobZip(blob, LIMITS);
    const before = seen.slices;
    await expect(zip.read(zip.entries[0], MB, AbortSignal.abort())).rejects.toMatchObject({ name: "AbortError" });
    expect(seen.slices).toBe(before);
  });
});
