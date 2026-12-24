/**
 * The thumbnail of a picked file (STU-FILE Q6, slice 7, task 5775).
 *
 * The parent makes it, so the frame never sees a byte of the file, its EXIF or its GPS. It FAILS CLOSED:
 * each doubt gives no thumbnail, and the upload goes on without one.
 *
 *  1. The kind comes from the magic bytes of the file, never from its name or its type: `\x89PNG\r\n\x1a\n`
 *     is PNG and `\xff\xd8\xff` is JPEG. Any other file gets no thumbnail.
 *  2. The size in pixels comes from the header, with no decode: the `IHDR` of a PNG, or the first SOFn
 *     segment of a JPEG. The JPEG walk steps from segment to segment by the length of each one. It takes
 *     each SOFn marker, `C0` to `CF`, except `C4` (DHT), `C8` (JPG) and `CC` (DAC). A walk that finds no
 *     size gives no thumbnail.
 *  3. Above {@link MAX_SOURCE_PIXELS} (`signature_image.MAX_SOURCE_PIXELS`) the parent decodes nothing.
 *  4. The EXIF orientation of a JPEG (tag 0x0112 of IFD0) turns the image, and the decode applies it. So for
 *     the orientations 5 to 8 the sides swap BEFORE the size of the decode is set (verifier P2-1: a JPEG of
 *     4000 x 4 with Orientation 6 decoded to 512 x 512000 when only `resizeWidth` was set).
 *  5. Else a Worker decodes with `createImageBitmap(file, {resizeWidth, resizeHeight})`. Both sides are set, so
 *     the bitmap is at most {@link THUMB_SIDE} x {@link THUMB_SIDE} px whatever the orientation, and a large
 *     decode never holds the page. It writes a JPEG with `OffscreenCanvas.convertToBlob`. A canvas writes no
 *     EXIF and no GPS.
 *
 * Fence: `fileThumb.test.ts`, and `e2e/studio-pick-file.spec.ts` for the Worker in a real Chromium.
 */

/** The most pixels of a source image (`signature_image.MAX_SOURCE_PIXELS`). */
export const MAX_SOURCE_PIXELS = 40_000_000;
/** The longest side of a thumbnail, in px. */
export const THUMB_SIDE = 512;
/** The bytes of the head that the size walk reads. A size past them gives no thumbnail. */
export const HEAD_BYTES = 1024 * 1024;
/** The longest wait for the Worker. */
export const THUMB_WAIT_MS = 15_000;

export type ImageKind = "png" | "jpeg";

export interface ImageSize {
  kind: ImageKind;
  width: number;
  height: number;
}

const PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

/** The kind of an image by its magic bytes, or null. */
export function imageKind(head: Uint8Array): ImageKind | null {
  if (head.length >= 8 && PNG_MAGIC.every((b, i) => head[i] === b)) return "png";
  if (head.length >= 3 && head[0] === 0xff && head[1] === 0xd8 && head[2] === 0xff) return "jpeg";
  return null;
}

const u16 = (b: Uint8Array, at: number): number => (b[at] << 8) | b[at + 1];
const u32 = (b: Uint8Array, at: number): number => ((b[at] << 24) >>> 0) + (b[at + 1] << 16) + (b[at + 2] << 8) + b[at + 3];

/** The size of a PNG from its `IHDR`, the first chunk. Null when the chunk is not there. */
export function pngSize(head: Uint8Array): { width: number; height: number } | null {
  if (head.length < 24) return null;
  // The length of the chunk (4 bytes), then the type "IHDR".
  if (head[12] !== 0x49 || head[13] !== 0x48 || head[14] !== 0x44 || head[15] !== 0x52) return null;
  const width = u32(head, 16);
  const height = u32(head, 20);
  return width > 0 && height > 0 ? { width, height } : null;
}

/** True for a SOFn marker: `C0` to `CF`, but not `C4`, `C8` and `CC`. */
export function isSofMarker(m: number): boolean {
  return m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc;
}

/**
 * The size of a JPEG from its first SOFn segment. The walk steps by the length of each segment. It stops,
 * with null, at the start of the scan (`DA`), at the end (`D9`), at a bad length, and past the head.
 */
export function jpegSize(head: Uint8Array): { width: number; height: number } | null {
  if (head.length < 4 || head[0] !== 0xff || head[1] !== 0xd8) return null;
  let at = 2;
  while (at + 1 < head.length) {
    if (head[at] !== 0xff) return null;
    // Fill bytes: a marker may follow any count of 0xFF.
    while (at + 1 < head.length && head[at + 1] === 0xff) at += 1;
    if (at + 1 >= head.length) return null;
    const m = head[at + 1];
    // A marker with no length: TEM and RST0 to RST7. SOI again is not a valid file.
    if (m === 0x01 || (m >= 0xd0 && m <= 0xd7)) {
      at += 2;
      continue;
    }
    if (m === 0xd8 || m === 0xd9 || m === 0xda || m === 0x00) return null;
    if (at + 3 >= head.length) return null;
    const len = u16(head, at + 2);
    if (len < 2) return null;
    if (isSofMarker(m)) {
      if (len < 7 || at + 8 >= head.length) return null;
      const height = u16(head, at + 5);
      const width = u16(head, at + 7);
      return width > 0 && height > 0 ? { width, height } : null;
    }
    at += 2 + len;
  }
  return null;
}

/**
 * The EXIF orientation of a JPEG, 1 to 8, from tag 0x0112 of IFD0 of its APP1 "Exif" segment. 1 when the head
 * holds none, and 1 for a value out of range. The walk is the walk of {@link jpegSize}, by segment length.
 */
export function jpegOrientation(head: Uint8Array): number {
  if (head.length < 4 || head[0] !== 0xff || head[1] !== 0xd8) return 1;
  let at = 2;
  while (at + 3 < head.length) {
    if (head[at] !== 0xff) return 1;
    while (at + 1 < head.length && head[at + 1] === 0xff) at += 1;
    const m = head[at + 1];
    if (m === 0x01 || (m >= 0xd0 && m <= 0xd7)) {
      at += 2;
      continue;
    }
    if (m === 0xd8 || m === 0xd9 || m === 0xda || m === 0x00 || at + 3 >= head.length) return 1;
    const len = u16(head, at + 2);
    if (len < 2) return 1;
    const body = at + 4;
    const exif = m === 0xe1 && body + 6 <= head.length && head[body] === 0x45 && head[body + 1] === 0x78
      && head[body + 2] === 0x69 && head[body + 3] === 0x66 && head[body + 4] === 0 && head[body + 5] === 0;
    if (exif) {
      const tiff = body + 6;
      const end = Math.min(head.length, at + 2 + len);
      if (tiff + 8 > end) return 1;
      const le = head[tiff] === 0x49 && head[tiff + 1] === 0x49;
      if (!le && !(head[tiff] === 0x4d && head[tiff + 1] === 0x4d)) return 1;
      const r16 = (o: number) => (le ? head[o] | (head[o + 1] << 8) : u16(head, o));
      const r32 = (o: number) => (le ? (head[o] | (head[o + 1] << 8) | (head[o + 2] << 16)) + head[o + 3] * 0x1000000 : u32(head, o));
      const ifd = tiff + r32(tiff + 4);
      if (ifd + 2 > end) return 1;
      const count = r16(ifd);
      for (let i = 0; i < count; i += 1) {
        const e = ifd + 2 + i * 12;
        if (e + 12 > end) return 1;
        if (r16(e) === 0x0112) {
          const v = r16(e + 8);
          return v >= 1 && v <= 8 ? v : 1;
        }
      }
      return 1;
    }
    at += 2 + len;
  }
  return 1;
}

/**
 * The kind and the size of an image from its head, as the decode draws it, or null for each doubt. For a JPEG
 * with the EXIF orientation 5 to 8 the width and the height swap, because the decode turns the image.
 */
export function imageSize(head: Uint8Array): ImageSize | null {
  const kind = imageKind(head);
  if (kind === null) return null;
  const size = kind === "png" ? pngSize(head) : jpegSize(head);
  if (!size) return null;
  const turned = kind === "jpeg" && jpegOrientation(head) >= 5;
  return turned ? { kind, width: size.height, height: size.width } : { kind, ...size };
}

/**
 * STU-ART. The size of a WebP from its head, or null. `AppImage` uses it to keep the room of a graphic. It is not
 * part of {@link imageKind}, because the thumbnail path decides with that what the parent may decode.
 */
export function webpSize(head: Uint8Array): { width: number; height: number } | null {
  const text = (at: number) => String.fromCharCode(...head.subarray(at, at + 4));
  if (head.length < 30 || text(0) !== "RIFF" || text(8) !== "WEBP") return null;
  const le = (at: number, n: number) => head.subarray(at, at + n).reduceRight((sum, byte) => sum * 256 + byte, 0);
  const chunk = text(12);
  let size: { width: number; height: number } | null = null;
  if (chunk === "VP8X") size = { width: le(24, 3) + 1, height: le(27, 3) + 1 };
  else if (chunk === "VP8L" && head[20] === 0x2f) {
    const bits = le(21, 4);
    size = { width: (bits % 16384) + 1, height: (Math.floor(bits / 16384) % 16384) + 1 };
  } else if (chunk === "VP8 " && head[23] === 0x9d && head[24] === 0x01 && head[25] === 0x2a) {
    size = { width: le(26, 2) % 16384, height: le(28, 2) % 16384 };
  }
  return size && size.width > 0 && size.height > 0 ? size : null;
}

/** The size of the decode: the longer side ends at most at {@link THUMB_SIDE}, and each side is at least 1. */
export function thumbSize(width: number, height: number): { width: number; height: number } {
  const scale = Math.min(1, THUMB_SIDE / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

/** The `resizeWidth` of the decode. */
export function thumbWidth(width: number, height: number): number {
  return thumbSize(width, height).width;
}

/** Whether the parent may decode an image of this size: a known size of at most 40 million pixels. */
export function mayDecode(size: ImageSize | null): size is ImageSize {
  return !!size && size.width * size.height <= MAX_SOURCE_PIXELS;
}

/**
 * The source of the Worker. It decodes with `resizeWidth`, then draws on a white canvas of at most
 * `side` px, so the EXIF orientation of the decode holds and a clear pixel turns white. It answers the
 * bytes of a JPEG, or `{ok: false}`.
 */
export const THUMB_WORKER_SOURCE = `
self.onmessage = async function (e) {
  var d = e.data || {};
  try {
    var bmp = await createImageBitmap(d.file, { resizeWidth: d.width, resizeHeight: d.height, resizeQuality: "medium" });
    var scale = Math.min(1, d.side / Math.max(bmp.width, bmp.height));
    var w = Math.max(1, Math.round(bmp.width * scale));
    var h = Math.max(1, Math.round(bmp.height * scale));
    var canvas = new OffscreenCanvas(w, h);
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(bmp, 0, 0, w, h);
    bmp.close();
    var blob = await canvas.convertToBlob({ type: "image/jpeg", quality: 0.82 });
    var buf = await blob.arrayBuffer();
    self.postMessage({ ok: true, buf: buf }, [buf]);
  } catch (err) {
    self.postMessage({ ok: false });
  }
};
`;

/** The decode step: the file and the size of the bitmap, to the bytes of a JPEG or null. A test passes its own. */
export type ThumbDecode = (file: Blob, width: number, height: number) => Promise<ArrayBuffer | null>;

/** The decode in a Worker of the parent. Null when the browser has no Worker, no canvas, or the wait ends. */
export const workerDecode: ThumbDecode = (file, width, height) => {
  if (typeof Worker === "undefined" || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
    return Promise.resolve(null);
  }
  return new Promise((resolve) => {
    let url = "";
    let worker: Worker | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const done = (out: ArrayBuffer | null) => {
      if (timer) clearTimeout(timer);
      worker?.terminate();
      if (url) URL.revokeObjectURL(url);
      resolve(out);
    };
    try {
      url = URL.createObjectURL(new Blob([THUMB_WORKER_SOURCE], { type: "text/javascript" }));
      worker = new Worker(url, { name: "cc-file-thumb" });
      timer = setTimeout(() => done(null), THUMB_WAIT_MS);
      worker.onmessage = (e: MessageEvent) => {
        const d = e.data as { ok?: boolean; buf?: unknown } | null;
        done(d && d.ok === true && d.buf instanceof ArrayBuffer ? d.buf : null);
      };
      worker.onerror = () => done(null);
      worker.postMessage({ file, width, height, side: THUMB_SIDE });
    } catch {
      done(null);
    }
  });
};

/**
 * The thumbnail of `file`: the bytes of a JPEG of at most 512 px, or null. It reads the head first, and it
 * decodes only a PNG or a JPEG of a known size of at most 40 million pixels.
 */
export async function makeThumbnail(file: Blob, decode: ThumbDecode = workerDecode): Promise<ArrayBuffer | null> {
  let head: Uint8Array;
  try {
    head = new Uint8Array(await file.slice(0, HEAD_BYTES).arrayBuffer());
  } catch {
    return null;
  }
  const size = imageSize(head);
  if (!mayDecode(size)) return null;
  const fit = thumbSize(size.width, size.height);
  try {
    return await decode(file, fit.width, fit.height);
  } catch {
    return null;
  }
}
