import type { ActionResult, Row, StudioDataDoor } from "@cc/ui/blocks";

/**
 * One save makes one record, also when its answer is lost.
 *
 * `door.run` answers `unsure: true` when the connection dropped, so the change may be stored. A second create could
 * then store the record twice. `sendOnce` looks for the record first: at once after the lost answer, and again before
 * each later send. Each reference app holds the same copy of this file, and `referenceApps.test.ts` compares them.
 */

/** A write whose answer was lost. `data` is null for an update: the app compares the record itself before a write. */
export interface Lost {
  action: string;
  data: Record<string, unknown> | null;
  known: ReadonlySet<string>;
}

/**
 * The lost writes of a page. The key names the form or the record that sent the write: the id of a stored record, or a
 * name of its own for each new form. So a write never counts for another form, and it never replaces the write of one.
 */
export type LostWrites = Map<string, Lost>;

/** The answer of one send. `edited`: the record is stored as the FIRST send had it, without the edits made after it. */
export type Sent = ActionResult & { edited?: boolean };

/** The words after a lost answer, when the page does not find the change. */
export const UNSURE_TEXT = "The connection dropped, and the page does not find the change yet. Your edits are still here. Try again: the page looks for it first, so it is not stored twice.";
/** The words of a second send that cannot look for the first one. Nothing is sent. */
export const LOOK_FAILED = "The page could not look for your first save, so it did not send this one. Your edits are still here. Try again when the connection is back.";
/** The words of a record that the first save stored, when the second save holds something else. */
export const FIRST_SAVE_TEXT = "Your first save was stored, and this is the record as it is now. A change that you made after it is not in it, so make that change again.";
/** The words of a page that cannot read a record after its write lost the answer. */
export const READ_FAILED = "The connection dropped during your last change, and the page cannot read what is stored now. The change may be saved. Try again when the connection is back.";
/** The words of a record that is not as the page read it, after a write of this page lost its answer. */
export const STORED_NOW = "The connection dropped during your last change. The page now shows what is stored. Text that you typed after that change is not kept.";

/** A value as text, so a relation (`{ id }`) and its id compare equal, and a date compares by its day. */
function plain(v: unknown): string {
  const one = v && typeof v === "object" && "id" in v ? (v as { id: unknown }).id : v;
  return one === null || one === undefined ? "" : String(one).trim().toLowerCase();
}

/**
 * The new record that a lost create stored, or null. `keys` name it, with its author when the record has one, so the
 * record of another member with the same number is never the one. The first key has an index in the store.
 */
export async function findLost(door: StudioDataDoor, lost: Lost, keys: readonly string[]): Promise<string | null> {
  const data = lost.data ?? {};
  const first = data[keys[0]];
  const rows: Row[] = await door.read({
    action: lost.action.replace(/create$/, "list"), args: { filter: [{ field: keys[0], op: "eq", value: first }], limit: 100, offset: 0 },
  });
  const found = rows.find((r) => !lost.known.has(String(r.id)) && keys.every((k) => plain((r as Record<string, unknown>)[k]) === plain(data[k])));
  return found ? String(found.id) : null;
}

/** Send one write of the form or the record `at`. An answer with `unsure` holds the words for the member. `known` gives the ids that the page held before it, and `count` counts a change that goes out. */
export async function sendOnce(
  door: StudioDataDoor, lost: LostWrites, at: string, plan: { action: string; args: Record<string, unknown> },
  keys: readonly string[], known: Iterable<string>, count: () => void,
): Promise<Sent> {
  const create = /\.create$/.test(plan.action);
  const data = create ? ((plan.args.data ?? {}) as Record<string, unknown>) : null;
  const before = lost.get(at);
  const first = before?.action === plan.action ? before : null;
  if (create && first?.data) {
    let id: string | null;
    try {
      id = await findLost(door, first, keys);
    } catch {
      return { ok: false, unsure: true, message: LOOK_FAILED };
    }
    if (id) {
      lost.delete(at);
      return { ok: true, data: { id }, edited: typed(first.data, at) !== typed(data, at) };
    }
  }
  const held = first?.data ? first.known : new Set(known);
  count();
  const res = await door.run(plan.action, plan.args);
  if (!res.unsure) {
    if (res.ok) lost.delete(at);
    return res;
  }
  const mark: Lost = { action: plan.action, data, known: held };
  lost.set(at, mark);
  const open: Sent = { ok: false, unsure: true, message: UNSURE_TEXT };
  if (!create) return open;
  const id = await findLost(door, mark, keys).catch(() => null);
  if (!id) return open;
  lost.delete(at);
  return { ok: true, data: { id } };
}

/** What the member typed, without the time of a send. A copy of a sample (`copy-`) takes its number at each send, so it does not count there. */
function typed(data: unknown, at: string): string {
  return JSON.stringify(data, (k, v: unknown) => ((k === "number" && at.startsWith("copy-")) || /_(at|since)$/.test(k) ? undefined : v));
}
