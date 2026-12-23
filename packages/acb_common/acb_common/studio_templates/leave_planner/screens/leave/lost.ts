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

/** The answer of one send. `edited`: the record is stored as the FIRST send had it, without the edits made after it. */
export type Sent = ActionResult & { edited?: boolean };

/** The words after a lost answer, when the page does not find the change. */
export const UNSURE_TEXT = "The connection dropped, and the page does not find the change yet. Your edits are still here. Try again: the page looks for it first, so it is not stored twice.";
/** The words of a second send that cannot look for the first one. Nothing is sent. */
export const LOOK_FAILED = "The page could not look for your first save, so it sent nothing.";
/** The words of a record that the first save stored, when the member typed more after it. */
export const FIRST_SAVE_TEXT = "Your first save was stored. The edits that you made after it are not in it, so make them again.";

/** A value as text, so a relation (`{ id }`) and its id compare equal, and a date compares by its day. */
function plain(v: unknown): string {
  const one = v && typeof v === "object" && "id" in v ? (v as { id: unknown }).id : v;
  return one === null || one === undefined ? "" : String(one).trim().toLowerCase();
}

/** The new record that a lost create stored, or null. `keys` name it, and the first key has an index in the store. */
export async function findLost(door: StudioDataDoor, lost: Lost, keys: readonly string[]): Promise<string | null> {
  const data = lost.data ?? {};
  const first = data[keys[0]];
  const rows: Row[] = await door.read({
    action: lost.action.replace(/create$/, "list"), args: { filter: [{ field: keys[0], op: "eq", value: first }], limit: 100, offset: 0 },
  });
  const found = rows.find((r) => !lost.known.has(String(r.id)) && keys.every((k) => plain((r as Record<string, unknown>)[k]) === plain(data[k])));
  return found ? String(found.id) : null;
}

/** Send one write. `known` gives the ids that the page held before it, and `count` counts a change that goes out. */
export async function sendOnce(
  door: StudioDataDoor, lost: { current: Lost | null }, plan: { action: string; args: Record<string, unknown> },
  keys: readonly string[], known: Iterable<string>, count: () => void,
): Promise<Sent> {
  const create = /\.create$/.test(plan.action);
  const data = create ? ((plan.args.data ?? {}) as Record<string, unknown>) : null;
  const first = lost.current;
  if (create && first?.data && first.action === plan.action) {
    let id: string | null;
    try {
      id = await findLost(door, first, keys);
    } catch {
      return { ok: false, message: LOOK_FAILED };
    }
    if (id) {
      lost.current = null;
      return { ok: true, data: { id }, edited: typed(first.data) !== typed(data) };
    }
  }
  const held = first?.data && first.action === plan.action ? first.known : new Set(known);
  count();
  const res = await door.run(plan.action, plan.args);
  if (!res.unsure) {
    if (res.ok) lost.current = null;
    return res;
  }
  lost.current = { action: plan.action, data, known: held };
  if (!create) return res;
  const id = await findLost(door, lost.current, keys).catch(() => null);
  if (!id) return res;
  lost.current = null;
  return { ok: true, data: { id } };
}

/** What the member typed, without a time that the page adds to each send. */
function typed(data: unknown): string {
  return JSON.stringify(data, (k, v: unknown) => (/_(at|since)$/.test(k) ? undefined : v));
}
