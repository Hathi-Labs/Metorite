/**
 * The one write normaliser of a screen (STU-CF-R3, task 5554).
 *
 * The server takes exactly three body shapes for a direct write (`_WRITE_KEYS` of
 * `gateway/routes/studio/invoke.py`): a create `{data}`, an update `{id, data}` and a delete `{id}`.
 * A screen of Mira passes a bare row (`door.run("object:ticket.create", {title: "x"})`) or
 * `{id, ...fields}` for an update. This turns what a screen passes into the server shape, so every door
 * that takes a screen write (the real door, the sample doors and the mock door) reads it one way.
 *
 * Only the three verbs of an object change. Any other action (a declared custom action, `render`) keeps
 * its args. A body that already has the server shape passes through: only the keys of its verb, and a
 * `data` that is a plain object. So a field that is named `data` and holds text is a field, not the wrapper.
 *
 * STU-FILE Q6 (task 5774). It refuses args that hold a `Blob`, a `File` or an `ArrayBuffer`, at any depth.
 * `JSON.stringify` turns each of them into `{}`, so the gateway got an empty value for a file. A file goes
 * up through `door.pickFile`, and a write names only its `{id}`. The refusal is a throw of
 * {@link BytesInWriteError}, and each door that calls this turns it into a refusal with {@link BYTES_REASON}.
 *
 * Pure, and it imports nothing, so the outside kit ships this file beside `mock/door.ts`.
 * Fence: `writeBody.test.ts` beside it.
 */

const OBJECT_VERB = /^object:[a-z][a-z0-9_]{0,47}\.(create|update|delete)$/;

const isPlain = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** STU-FILE Q6. The reason of a write or a call that holds a `Blob`, a `File` or an `ArrayBuffer`. */
export const BYTES_REASON = "Pick the file with door.pickFile first, then save its {id}.";

/** STU-FILE Q6. A write that holds bytes. Its message is {@link BYTES_REASON}. */
export class BytesInWriteError extends Error {
  constructor() {
    super(BYTES_REASON);
    this.name = "BytesInWriteError";
  }
}

/**
 * True when `value` holds a `Blob`, a `File`, an `ArrayBuffer` or a view of one, at any depth of an object
 * or an array. A value deeper than a write can hold counts as bytes, so the check fails closed. It reads each object
 * once (`seen`), so an object that names one child many times costs no more than its parts.
 */
export function holdsBytes(value: unknown, depth = 0, seen: WeakSet<object> = new WeakSet()): boolean {
  if (value === null || typeof value !== "object") return false;
  if (typeof Blob !== "undefined" && value instanceof Blob) return true;
  if (value instanceof ArrayBuffer || ArrayBuffer.isView(value)) return true;
  if (typeof SharedArrayBuffer !== "undefined" && value instanceof SharedArrayBuffer) return true;
  if (depth > 32) return true;
  if (seen.has(value)) return false;
  seen.add(value);
  const items = Array.isArray(value) ? value : Object.values(value as Record<string, unknown>);
  return items.some((v) => holdsBytes(v, depth + 1, seen));
}

/** The verb of `object:<o>.create|update|delete`, or null for any other action. */
export function writeVerb(action: unknown): "create" | "update" | "delete" | null {
  const m = typeof action === "string" ? OBJECT_VERB.exec(action) : null;
  return m ? (m[1] as "create" | "update" | "delete") : null;
}

/**
 * The body for `action`, in the shape the server takes. Any action that is not an object write gives `args` back.
 * Args that hold bytes throw {@link BytesInWriteError}, for every action.
 */
export function writeBody(action: string, args?: Record<string, unknown>): Record<string, unknown> {
  // STU-FILE Q6: a file never rides in a write. It would reach the gateway as `{}`.
  if (holdsBytes(args)) throw new BytesInWriteError();
  const verb = writeVerb(action);
  const given = isPlain(args) ? args : {};
  if (!verb) return args ?? {};
  const keys = Object.keys(given);
  if (verb === "delete") {
    return keys.length === 1 && keys[0] === "id" ? given : "id" in given ? { id: given.id } : given;
  }
  if (verb === "create") {
    // Already right: only `data`, and it is a plain object.
    if (keys.length === 1 && keys[0] === "data" && isPlain(given.data)) return given;
    // `{id, data}` of a create: the id goes, the data stays.
    if (keys.length === 2 && "id" in given && isPlain(given.data) && keys.includes("data")) return { data: given.data };
    const { id: _id, ...row } = given;
    void _id;
    return { data: row };
  }
  // An update.
  if (keys.every((k) => k === "id" || k === "data") && isPlain(given.data)) return given;
  const { id, data, ...rest } = given;
  const fields = isPlain(data) ? { ...rest, ...data } : data === undefined ? rest : { ...rest, data };
  return id === undefined ? { data: fields } : { id, data: fields };
}
