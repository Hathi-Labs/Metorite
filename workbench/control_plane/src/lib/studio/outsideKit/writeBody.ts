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
 * Pure, and it imports nothing, so the outside kit ships this file beside `mock/door.ts`.
 * Fence: `writeBody.test.ts` beside it.
 */

const OBJECT_VERB = /^object:[a-z][a-z0-9_]{0,47}\.(create|update|delete)$/;

const isPlain = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The verb of `object:<o>.create|update|delete`, or null for any other action. */
export function writeVerb(action: unknown): "create" | "update" | "delete" | null {
  const m = typeof action === "string" ? OBJECT_VERB.exec(action) : null;
  return m ? (m[1] as "create" | "update" | "delete") : null;
}

/** The body for `action`, in the shape the server takes. Any action that is not an object write gives `args` back. */
export function writeBody(action: string, args?: Record<string, unknown>): Record<string, unknown> {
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
