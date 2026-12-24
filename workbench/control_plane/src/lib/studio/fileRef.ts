/**
 * The ref of a record file and the paths of its routes (STU-FILE Q6, slices 6 and 7, tasks 5774 and 5775).
 *
 * Spec: `project-docs/specs/ai_studio_rows/STU-FILE.md` Q6, "The parent side" and "The real door".
 *
 * ⚠️ THE PATH RULE (the P1 finding of the review). A screen names the parts of a file call: the object,
 * the field, the record and the file id. A part such as `x/../../../../email/messages` would make the
 * browser remove the dot segments, and the parent would read another route of this origin with the
 * cookie of the member. So each part passes its grammar BEFORE any URL exists:
 *
 *  - an object name and a field key match `NAME_PATTERN` of `acb_common/studio_fields.py`;
 *  - a record id and a file id are canonical UUIDs, in lower case.
 *
 * Then each part still goes into the path through `encodeURIComponent`. This module is the ONE place
 * that builds the upload path and the serve path. `realDoor.ts` and the dispatcher of a screen
 * (`ccBridge.ts`) both call it. Fence: `fileRef.test.ts`, and the cases with `..`, `%2e%2e`, `a/b`
 * and `a\b` in `ccBridge.test.ts`.
 *
 * Pure: no fetch and no DOM, so a node test drives it.
 */
import { BYTES_REASON, holdsBytes } from "./outsideKit/writeBody";

// The one bytes check and its reason live in `writeBody.ts`, which the outside kit ships and which imports nothing.
export { BYTES_REASON, holdsBytes };

/** An object name and a field key: `NAME_PATTERN` of `acb_common/studio_fields.py`. */
export const NAME_PART = /^[a-z][a-z0-9_]{0,47}$/;
/** The canonical text of a record id and a file id: a UUID in lower case. */
export const UUID_PART = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
/** The id of a package, as `realDoor.ts` takes it. */
const PACKAGE_PART = /^[0-9a-fA-F-]{36}$/;
/**
 * The `accept` text of a pick: types and extensions with commas between them, as on an input, such as
 * `image/*,.pdf`. At most 200 characters.
 */
const ACCEPT_ITEM = String.raw`(?:\.[a-z0-9]{1,10}|[a-z]+\/(?:\*|[a-z0-9.+-]{1,60}))`;
const ACCEPT = new RegExp(String.raw`^\s*${ACCEPT_ITEM}(?:\s*,\s*${ACCEPT_ITEM})*\s*$`, "i");

/** The most bytes of one stored file (`files_store.MAX_FILE_BYTES`, the CHECK of migration 523). */
export const MAX_FILE_BYTES = 10_000_000;

/** The one sentence of a refused part. It names no part, so it echoes nothing that a screen wrote. */
export const PART_REFUSED = "A file call names an object, a field, a record and a file id of the app.";
/** The sentence of an answer that is not a file of the serve route. */
export const NOT_A_FILE = "That answer is not a file of this app.";
/** The sentence of a file over `MAX_FILE_BYTES`. */
export const FILE_TOO_LARGE_TO_READ = "That file is too large to show here. Download it instead.";

/** One file of a record: where it is, and its id. */
export interface FileRef {
  object: string;
  record: string;
  field: string;
  id: string;
}

/** What `pickFile` asks for: the field that the file goes to, and an optional `accept` text. */
export interface PickRequest {
  object: string;
  field: string;
  accept?: string;
}

/** The answer of an upload: the staged row of the file (Q2 step 12). */
export interface UploadedFile {
  id: string;
  name: string;
  mime: string;
  size: number;
}

/**
 * The answer of `pickFile` to the frame. `id` is null when the door has no `upload` (the preview).
 * `preview` is a JPEG of at most 512 px that the parent made, or null.
 */
export interface PickedFile {
  id: string | null;
  name: string;
  mime: string;
  size: number;
  preview: ArrayBuffer | null;
}

/** The bytes of one file, as `door.file` gives them. */
export interface FileBytes {
  name: string;
  mime: string;
  size: number;
  bytes: ArrayBuffer;
}

/** A part of a file call that is not in its grammar. Nothing was fetched. */
export class FileRefError extends Error {
  constructor(message: string = PART_REFUSED) {
    super(message);
    this.name = "FileRefError";
  }
}

const isPlain = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** An object name or a field key, or a throw. */
export function namePart(raw: unknown): string {
  if (typeof raw !== "string" || !NAME_PART.test(raw)) throw new FileRefError();
  return raw;
}

/** A record id or a file id, or a throw. */
export function uuidPart(raw: unknown): string {
  if (typeof raw !== "string" || !UUID_PART.test(raw)) throw new FileRefError();
  return raw;
}

/** The ref of a file, from what a screen sent, or a throw. It keeps only the four keys. */
export function fileRef(raw: unknown): FileRef {
  if (!isPlain(raw)) throw new FileRefError();
  return { object: namePart(raw.object), record: uuidPart(raw.record), field: namePart(raw.field), id: uuidPart(raw.id) };
}

/** The request of a pick, from what a screen sent, or a throw. */
export function pickRequest(raw: unknown): PickRequest {
  if (!isPlain(raw)) throw new FileRefError();
  const object = namePart(raw.object);
  const field = namePart(raw.field);
  const accept = raw.accept;
  if (accept === undefined || accept === null || accept === "") return { object, field };
  if (typeof accept !== "string" || accept.length > 200 || !ACCEPT.test(accept)) {
    throw new FileRefError("The accept of a pick names types such as image/* or .pdf, with commas between them.");
  }
  return { object, field, accept };
}

function packagePart(packageId: string): string {
  if (!PACKAGE_PART.test(packageId)) throw new FileRefError();
  return encodeURIComponent(packageId);
}

/**
 * The upload path of the BFF (Q2): `/api/studio/packages/<pid>/objects/<object>/files?field=<key>&name=<name>`.
 * The name is the name of the picked file. It goes only in the query, encoded.
 */
export function uploadPath(packageId: string, object: string, field: string, name: string): string {
  const pid = packagePart(packageId);
  const o = encodeURIComponent(namePart(object));
  const f = encodeURIComponent(namePart(field));
  return `/api/studio/packages/${pid}/objects/${o}/files?field=${f}&name=${encodeURIComponent(String(name))}`;
}

/** The serve path of one file (Q7, `routes/studio/files.py`). The route finds the field itself. */
export function servePath(packageId: string, ref: FileRef): string {
  const pid = packagePart(packageId);
  const r = fileRef(ref);
  const part = encodeURIComponent;
  return `/api/studio/packages/${pid}/objects/${part(r.object)}/records/${part(r.record)}/files/${part(r.id)}`;
}

/** The name of a `Content-Disposition`: its `filename*` in UTF-8, else its plain `filename`, else null. */
export function dispositionName(value: string | null | undefined): string | null {
  if (!value) return null;
  const star = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(value);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim());
    } catch {
      /* the plain name below */
    }
  }
  const plain = /filename\s*=\s*"([^"]*)"/i.exec(value) ?? /filename\s*=\s*([^;]+)/i.exec(value);
  return plain ? plain[1].trim() : null;
}
