/**
 * STU-CF-R3 D (task 5549). The limits of `cc.files.upload` of a custom screen, shared by the bridge
 * of the page (`ccBridge.ts`), the door (`realDoor.ts`) and the BFF (`/api/studio/[…path]`).
 *
 * The gateway route is `POST /studio/apps/<id>/screen/files` (`screen_files.py`). Its body is the
 * bytes of the file, and its query holds `object`, `id`, `field` and `name`. Each layer caps the
 * size, so no layer holds a large body: the bridge before it posts, the BFF while it reads the
 * stream, and the gateway while it reads the stream. The gateway alone decides the type, by the
 * magic bytes of the file.
 */

/** The most bytes of one file: `files_store.MAX_FILE_BYTES` of the gateway. */
export const SCREEN_FILE_MAX_BYTES = 10_000_000;

/** The most characters of the name of a file: `files_store.MAX_NAME` of the gateway. */
export const SCREEN_FILE_NAME_MAX = 255;

/** The refusal of a file over {@link SCREEN_FILE_MAX_BYTES}. The gateway says the same words. */
export const FILE_TOO_LARGE_SENTENCE = "A file holds at most 10,000,000 bytes, so pick a smaller file.";

/** The code of that refusal, as `screen_files.FILE_TOO_LARGE` of the gateway. */
export const FILE_TOO_LARGE_CODE = "file_too_large";

/**
 * The bytes of the body of *req*, or null when they pass *max*. A `Content-Length` over *max*
 * refuses before any read. Else the read of the stream stops at the first chunk past *max*, and
 * it cancels the stream. So the BFF holds at most one chunk over the cap.
 */
export async function readCappedBody(req: Request, max: number): Promise<Uint8Array<ArrayBuffer> | null> {
  const said = req.headers.get("content-length");
  if (said !== null && said.trim() !== "") {
    const declared = Number(said);
    if (!Number.isFinite(declared) || declared > max) return null;
  }
  const body = req.body;
  if (!body) return new Uint8Array(0);
  const reader = body.getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > max) {
      await reader.cancel().catch(() => undefined);
      return null;
    }
    parts.push(value);
  }
  const out = new Uint8Array(size);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.byteLength;
  }
  return out;
}
