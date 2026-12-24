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
 */
import { isBlind, type Rights } from "./memberCan";

export interface HiddenMemory {
  /** Each `<object>.<key>` that some record hid. */
  keys: Set<string>;
  /** The objects that were in `can` in EACH note, and those of them that had a list or a get. Null before the first note. */
  named: Set<string> | null;
  read: Set<string> | null;
}

export const newHiddenMemory = (): HiddenMemory => ({ keys: new Set(), named: null, read: null });

const both = (was: Set<string> | null, now: string[]): Set<string> => new Set(was ? now.filter((x) => was.has(x)) : now);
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
  memory.named = both(memory.named, names);
  memory.read = both(memory.read, names.filter((o) => readable(who, o)));
}

/**
 * Must an update that names `key` stop? "closed": the role does not set the key, and the screen may hold a blank for it.
 * "old": the role grew, and the screen may still hold that blank. Null: the door decides.
 *
 * ⚠️ An object with no list and no get stops nothing while that stays so. An app can declare a write only, and the door
 * takes it. A key that is hidden and not closed is a computed one, and the door refuses each write of it.
 */
export function hiddenStop(memory: HiddenMemory, who: Rights, object: string, key: string): "closed" | "old" | null {
  if (isBlind(who, object, key)) return "closed";
  const one = who.can && Object.hasOwn(who.can, object) ? who.can[object] : undefined;
  if (!one || one.closed.includes(key) || one.unread?.includes(key)) return null;
  const grown = memory.named !== null && !memory.named.has(object)
    || memory.read !== null && !memory.read.has(object) && readable(who, object);
  return grown || memory.keys.has(`${object}.${key}`) ? "old" : null;
}
