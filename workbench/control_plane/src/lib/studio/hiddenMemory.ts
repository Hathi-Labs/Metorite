/**
 * What the document of a code screen could not show since it loaded (SHARE-1f-2, task 6600). Pure, with no I/O.
 *
 * A screen reads its records once, and the role of the member can grow later. The screen then still holds a blank in the
 * place of a stored value, and a save sends that blank. So the page notes each hidden key, and an update that names one
 * is refused until the screen loads again. ⚠️ The refusal stands also when the screen read the record again, because
 * nobody outside the frame knows that. That is the safe side.
 *
 * The memory lives as long as the document: `CustomScreen` owns it, and a new dispatcher in the same frame gets the same one.
 * ⚠️ A limit: a role that shrinks and grows between two package reads is not noted.
 * Fence: `components/studio/customScreenRights.test.ts`.
 */
import { isBlind, type Rights } from "./memberCan";

export interface HiddenMemory {
  /** Each `<object>.<key>` that some record hid. */
  keys: Set<string>;
  /** The objects that had a list or a get in EACH note, so one that was not in `can` is out too. Null before the first note. */
  read: Set<string> | null;
}

export const newHiddenMemory = (): HiddenMemory => ({ keys: new Set(), read: null });

const readable = (who: Rights, object: string): boolean => {
  const one = who.can && Object.hasOwn(who.can, object) ? who.can[object] : undefined;
  return !!one && (one.verbs.includes("list") || one.verbs.includes("get"));
};

/** Note what `who` does not read now. A member with no `can` notes nothing. It asks no verb that writes. */
export function noteHidden(memory: HiddenMemory, who: Rights | undefined): void {
  if (!who?.can) return;
  const names = Object.keys(who.can);
  for (const object of names) {
    const one = who.can[object];
    // An older gateway has no `unread` list. Then each closed key counts as hidden.
    for (const key of one.unread ?? one.closed) memory.keys.add(`${object}.${key}`);
  }
  const was = memory.read;
  memory.read = new Set(names.filter((o) => readable(who, o) && (was === null || was.has(o))));
}

/**
 * Must an update that names `key` stop? "closed": the member does not read the key now. "old": the member reads it now,
 * and this frame noted it as hidden before, so the screen can still hold a blank for a stored value. Null: the door decides.
 *
 * ⚠️ A noted key has no exception. The rights of the page can be old, so "closed now" does not say that the door refuses
 * it. So `closed` alone never gives an answer here. An object that `can` does not name was never read: each key stops.
 * An object with no list and no get stops nothing while no key of it was noted. An app can declare a write only, and its
 * screen holds no value of a record. A member who reads no record of it has each key in `unread`.
 */
export function hiddenStop(memory: HiddenMemory, who: Rights, object: string, key: string): "closed" | "old" | null {
  if (!who.can) return null;
  const one = Object.hasOwn(who.can, object) ? who.can[object] : undefined;
  if (!one) return "old";
  if (one.unread?.includes(key) || isBlind(who, object, key)) return "closed";
  const grown = memory.read !== null && !memory.read.has(object) && readable(who, object);
  return grown || memory.keys.has(`${object}.${key}`) ? "old" : null;
}
