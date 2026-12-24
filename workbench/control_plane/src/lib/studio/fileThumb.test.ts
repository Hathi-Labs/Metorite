/**
 * The thumbnail of a picked file fails closed (STU-FILE Q6, slice 7, task 5775, the row note under slice 7).
 *
 * Mutations, each run once (2026-12-09): let `isSofMarker` take `C4` and "skips DHT" turns red. Drop the
 * pixel cap of `mayDecode` and "makes no thumbnail above 40 million pixels" turns red. Read the kind from the
 * name and "chooses the kind by the magic bytes" turns red.
 */
import { describe, expect, it } from "vitest";

import { MAX_SOURCE_PIXELS, THUMB_SIDE, imageKind, imageSize, isSofMarker, jpegOrientation, jpegSize, makeThumbnail, thumbWidth } from "./fileThumb";

const PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const be32 = (n: number) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const be16 = (n: number) => [(n >>> 8) & 255, n & 255];

function png(width: number, height: number): Uint8Array {
  return new Uint8Array([...PNG_MAGIC, ...be32(13), 0x49, 0x48, 0x44, 0x52, ...be32(width), ...be32(height), 8, 2, 0, 0, 0]);
}

/** A segment: the marker, then a length that counts itself, then the body. */
const seg = (marker: number, body: number[]) => [0xff, marker, ...be16(body.length + 2), ...body];
const sof = (marker: number, width: number, height: number) => seg(marker, [8, ...be16(height), ...be16(width), 3, 1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1]);

/** The bytes as an ArrayBuffer, which a Blob takes. */
const bytesOf = (u: Uint8Array): ArrayBuffer => u.buffer.slice(u.byteOffset, u.byteOffset + u.byteLength) as ArrayBuffer;

function jpeg(...segments: number[][]): Uint8Array {
  return new Uint8Array([0xff, 0xd8, ...segments.flat(), 0xff, 0xd9]);
}

const exif = seg(0xe1, [0x45, 0x78, 0x69, 0x66, 0, 0, ...new Array(3000).fill(7)]);

describe("the thumbnail fails closed (STU-FILE Q6)", () => {
  it("chooses the kind by the magic bytes only", () => {
    expect(imageKind(png(1, 1))).toBe("png");
    expect(imageKind(jpeg(sof(0xc0, 1, 1)))).toBe("jpeg");
    expect(imageKind(new TextEncoder().encode("<svg xmlns=..."))).toBeNull();
    expect(imageKind(new TextEncoder().encode("%PDF-1.7"))).toBeNull();
  });

  it("reads the size of a PNG from its IHDR", () => {
    expect(imageSize(png(4000, 3000))).toEqual({ kind: "png", width: 4000, height: 3000 });
    const broken = png(10, 10);
    broken[12] = 0x58;
    expect(imageSize(broken)).toBeNull();
  });

  it("walks the JPEG segments by their length, past EXIF, and accepts each SOFn", () => {
    for (const m of [0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf]) {
      expect(isSofMarker(m)).toBe(true);
      expect(jpegSize(jpeg(seg(0xe0, [0x4a, 0x46, 0x49, 0x46, 0]), exif, sof(m, 640, 480)))).toEqual({ width: 640, height: 480 });
    }
  });

  it("skips DHT, JPG and DAC, which are not frames", () => {
    for (const m of [0xc4, 0xc8, 0xcc]) {
      expect(isSofMarker(m)).toBe(false);
      // A table that a byte scan could read as a size, then the real frame.
      expect(jpegSize(jpeg(seg(m, [8, ...be16(9999), ...be16(9999), 0, 0]), sof(0xc0, 300, 200)))).toEqual({ width: 300, height: 200 });
    }
  });

  it("gives no size when the walk finds none: no SOF before the scan, a bad length, or a cut head", () => {
    expect(jpegSize(jpeg(seg(0xe0, [1, 2]), seg(0xda, [1, 2, 3])))).toBeNull();
    expect(jpegSize(new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 1]))).toBeNull();
    expect(jpegSize(jpeg(exif).slice(0, 100))).toBeNull();
    expect(jpegSize(jpeg(sof(0xc0, 0, 480)))).toBeNull();
  });

  it("makes no thumbnail above 40 million pixels, or with no size, and decodes nothing then", async () => {
    let decodes = 0;
    const decode = async () => { decodes += 1; return new ArrayBuffer(1); };
    expect(await makeThumbnail(new Blob([bytesOf(png(8000, 5001))]), decode)).toBeNull();
    expect(8000 * 5001).toBeGreaterThan(MAX_SOURCE_PIXELS);
    expect(await makeThumbnail(new Blob([bytesOf(jpeg(seg(0xe0, [1]), seg(0xda, [1])))]), decode)).toBeNull();
    expect(await makeThumbnail(new Blob([new TextEncoder().encode("%PDF-1.7")]), decode)).toBeNull();
    expect(decodes).toBe(0);
  });

  it("decodes a known size with a width that keeps the long side at 512 px", async () => {
    const widths: number[] = [];
    const out = new ArrayBuffer(4);
    const decode = async (_f: Blob, w: number, _h: number) => { widths.push(w); return out; };
    expect(await makeThumbnail(new Blob([bytesOf(png(4000, 3000))]), decode)).toBe(out);
    expect(await makeThumbnail(new Blob([bytesOf(jpeg(exif, sof(0xc2, 1000, 4000)))]), decode)).toBe(out);
    expect(await makeThumbnail(new Blob([bytesOf(png(100, 50))]), decode)).toBe(out);
    expect(widths).toEqual([THUMB_SIDE, 128, 100]);
    expect(thumbWidth(8000, 5000)).toBe(512);
  });

  it("a decode that throws gives no thumbnail", async () => {
    expect(await makeThumbnail(new Blob([bytesOf(png(10, 10))]), async () => { throw new Error("bad"); })).toBeNull();
  });
});

// Verifier P2-1 (task 5775). The decode applies the EXIF orientation, so the sides of a turned JPEG swap before the
// size of the decode is set, and both sides are bounded. Mutation (2026-12-09): drop the swap in `imageSize` -> red.
describe("the thumbnail and the EXIF orientation (STU-FILE Q6)", () => {
  /** An APP1 Exif segment, little-endian, whose IFD0 holds one tag: the orientation. */
  const orient = (o: number) => seg(0xe1, [0x45, 0x78, 0x69, 0x66, 0, 0,
    0x49, 0x49, 0x2a, 0x00, 0x08, 0x00, 0x00, 0x00,
    0x01, 0x00, 0x12, 0x01, 0x03, 0x00, 0x01, 0x00, 0x00, 0x00, o, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00]);
  /** The same tag in a big-endian TIFF. */
  const orientBig = (o: number) => seg(0xe1, [0x45, 0x78, 0x69, 0x66, 0, 0,
    0x4d, 0x4d, 0x00, 0x2a, 0x00, 0x00, 0x00, 0x08,
    0x00, 0x01, 0x01, 0x12, 0x00, 0x03, 0x00, 0x00, 0x00, 0x01, 0x00, o, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00]);

  it("reads the orientation in both byte orders, and 1 when there is none", () => {
    expect(jpegOrientation(jpeg(orient(6), sof(0xc0, 10, 10)))).toBe(6);
    expect(jpegOrientation(jpeg(orientBig(8), sof(0xc0, 10, 10)))).toBe(8);
    expect(jpegOrientation(jpeg(exif, sof(0xc0, 10, 10)))).toBe(1);
    expect(jpegOrientation(jpeg(orient(9), sof(0xc0, 10, 10)))).toBe(1);
  });

  it("a JPEG of 4000 x 4 with Orientation 6 decodes to at most 512 x 512, never 512 x 512000", async () => {
    const asked: [number, number][] = [];
    const decode = async (_f: Blob, w: number, h: number) => { asked.push([w, h]); return new ArrayBuffer(1); };
    expect(imageSize(jpeg(orient(6), sof(0xc0, 4000, 4)))).toEqual({ kind: "jpeg", width: 4, height: 4000 });
    await makeThumbnail(new Blob([bytesOf(jpeg(orient(6), sof(0xc0, 4000, 4)))]), decode);
    await makeThumbnail(new Blob([bytesOf(jpeg(sof(0xc0, 4000, 4)))]), decode);
    await makeThumbnail(new Blob([bytesOf(jpeg(orient(6), sof(0xc0, 4000, 3000)))]), decode);
    expect(asked).toEqual([[1, 512], [512, 1], [384, 512]]);
    for (const [w, h] of asked) expect(Math.max(w, h)).toBeLessThanOrEqual(THUMB_SIDE);
  });
});
