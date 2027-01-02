/**
 * What a member who does not own a shared app may do (SHARE-1f-2, task 6600). Pure, with no I/O.
 *
 * The gateway computes `package.can` (`viewer.can_do`) from the roles of the install, behind
 * `STUDIO_APP_ROLES_ORGS`. This file reads it, and each block that writes asks {@link mayWrite}. No block has a rule of
 * its own, and none reads `owner` for a create, an update or a delete (fence: `memberCan.test.ts`).
 *
 * - No `can` means that the flag is off. Then only the owner writes, as before.
 * - `can` is about SOME record. The server decides each record, and the screen shows its words.
 * - A PDF and a logic action stay for the owner.
 */
import { APP_UPDATE_SENTENCE, CORE_CLOSED_SENTENCE, HIDDEN_RECORDS_SENTENCE, NO_RECORDS_SENTENCE, NO_ROLE_SENTENCE, READ_ONLY_SENTENCE, ROLE_AND_UPDATE_SENTENCE, UNKNOWN_HIDDEN_SENTENCE, UNKNOWN_RECORDS_SENTENCE, readSomeSentence } from "./doorWords";

export type WriteVerb = "create" | "update" | "delete";

/** The answer for one object. */
export interface ObjectCan {
  verbs: readonly string[];
  /** The keys that no write of the member sets. A write leaves them out. */
  closed: readonly string[];
  /** The keys that some record hides from the member. Null when the gateway is older than this list. */
  unread: readonly string[] | null;
  /** The lines keys that take no new line, because the server refuses each new record of the child. */
  noNew: readonly string[];
  /** What a newer publish stops: each act (`read`), or the writes (`write`). Null for nothing. Absent when the gateway is older than this mark. */
  changed?: "read" | "write" | null;
  /** No role changes a record of the app, because it reads CRM records, tasks, another app or a connected service (SHARE-3a-2b). Absent for no. */
  core?: true;
}

export type MemberCan = Readonly<Record<string, ObjectCan>>;

/** Who draws the screen. `can` is absent for the owner, and while the flag is off. */
export interface Rights {
  owner: boolean;
  can?: MemberCan;
  /** For a code screen: `<object>.<lines key>` to the object of its lines ({@link linesOf}). */
  childOf?: Readonly<Record<string, string>>;
  /** The objects of the app, so that the words can tell a member who reads nothing ({@link seesNothing}). */
  objects?: ReadObjects;
  /** BRAIN-8c. The app declares a core write, so a card can open for this member too. The CRM or Projects decides. */
  cards?: boolean;
}

type ReadObjects = readonly { name: string; fields?: readonly { key: string }[] }[];

/** The words for a member with a write role, on a change that the role does not make. */
export const ROLE_SENTENCE = "Your role in this app does not let you make this change.";

const WRITE = /^object:([a-z][a-z0-9_]{0,47})\.(create|update|delete)$/;
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const names = (v: unknown): string[] | null => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : null);

/** Read `package.can`. No key gives undefined. An entry that does not read gives no verb. `core` is `package.core`, and it goes on each entry, so each reader of the words has it. */
export function parseCan(raw: unknown, core = false): MemberCan | undefined {
  if (raw === undefined || raw === null) return undefined;
  const out: Record<string, ObjectCan> = {};
  for (const [name, one] of Object.entries(isObject(raw) ? raw : {})) {
    const o = isObject(one) ? one : {};
    const closed = names(o.closed);
    // With no list of closed keys, a write could send one. So the entry gives the reads only.
    const verbs = (names(o.verbs) ?? []).filter((v) => closed !== null || v === "list" || v === "get");
    out[name] = { verbs, closed: closed ?? [], unread: names(o.unread), noNew: names(o.no_new) ?? [],
      ...(o.changed === null || o.changed === "read" || o.changed === "write" ? { changed: o.changed } : {}), ...(core ? { core: true as const } : {}) };
  }
  return out;
}

const entry = (who: Rights, object: string): ObjectCan | undefined =>
  (who.can && Object.hasOwn(who.can, object) ? who.can[object] : undefined);

/** May the member run `verb` on some record of `object`? THE question of each block that writes. */
export function mayWrite(who: Rights, object: string, verb: WriteVerb): boolean {
  return who.owner || !!entry(who, object)?.verbs.includes(verb);
}

/** May a write of the member set `key` of `object`? */
export const maySet = (who: Rights, object: string, key: string): boolean =>
  who.owner || !entry(who, object)?.closed.includes(key);

/** Is `key` closed, and hidden from the member on some record? A screen can then hold an empty value for a stored one. */
export function isBlind(who: Rights, object: string, key: string): boolean {
  const unread = entry(who, object)?.unread ?? null;
  return !maySet(who, object, key) && (unread === null || unread.includes(key));
}

/** The object of the lines of each lines field, for {@link Rights}. */
export const linesOf = (objects: readonly { name: string; fields?: readonly { key: string; to?: string | null; lines?: string | null }[] }[]): Readonly<Record<string, string>> =>
  Object.fromEntries(objects.flatMap((o) => (o.fields ?? []).flatMap((f) => (f.lines && f.to ? [[`${o.name}.${f.key}`, f.to]] : []))));

/** May a save of the member add a line under the lines field `key` of `object`? `maySet` answers for the lines there. */
export const mayAddLine = (who: Rights, object: string, key: string): boolean =>
  maySet(who, object, key) && (who.owner || !entry(who, object)?.noNew.includes(key));

/**
 * May the member run this declared action? The owner may. A member runs a create, an update or a delete only, and only
 * when no key that the action writes (`set`, and `keys`) is closed: the server refuses the whole write for one such key.
 */
export function mayRun(who: Rights, action: { uses: string; set?: unknown }, keys: readonly string[] = []): boolean {
  if (who.owner) return true;
  const m = WRITE.exec(action.uses);
  if (!m || !mayWrite(who, m[1], m[2] as WriteVerb)) return false;
  return [...(isObject(action.set) ? Object.keys(action.set) : []), ...keys].every((k) => maySet(who, m[1], k));
}

/** Does the member write anything in this app? */
export const writesAny = (who: Rights): boolean =>
  who.owner || Object.keys(who.can ?? {}).some((o) => (["create", "update", "delete"] as const).some((v) => mayWrite(who, o, v)));

/**
 * SHARE-1g-2. Does the member read nothing of `name`? A list of it is then empty for the member, and says nothing about
 * the records. So a screen shows `HIDDEN_RECORDS_SENTENCE` and no "yet". With no `can` (the owner, and the flag off)
 * the answer is false, so each screen stays as it was. The rail asks the same question (`mayRead`).
 */
export const hidesRecords = (who: Rights, name: string | null | undefined, objects: ReadObjects): boolean =>
  !!who.can && !!name && !mayRead(who, name, (objects.find((o) => o.name === name)?.fields ?? []).map((f) => f.key));

/** SHARE-1g-2. Does the member read and write nothing in this app? */
export const seesNothing = (who: Rights, objects: ReadObjects): boolean =>
  objects.length > 0 && !writesAny(who) && objects.every((o) => hidesRecords(who, o.name, objects));

/** SHARE-1g-2. The sentence in the place of the records of `name`, for a member whom {@link hidesRecords} names. */
export function hiddenWords(who: Rights, name: string | null | undefined): string {
  const one = name ? entry(who, name) : undefined;
  return one?.changed ? APP_UPDATE_SENTENCE : one?.changed === null ? HIDDEN_RECORDS_SENTENCE : UNKNOWN_HIDDEN_SENTENCE;
}

/** SHARE-1i. What a member can ask for when a form links a record of `name` that the member does not see. The same reasons as {@link hiddenWords}. */
export function askWords(who: Rights, name: string): string {
  const one = entry(who, name);
  return one?.changed ? "Ask the owner of the app to update it." : one?.changed === null ? "Ask the owner of the app for a role." : "Ask the owner of the app.";
}

/**
 * SHARE-1g-2. The one sentence for a member who reads nothing. An update alone helps only when each object changed. When
 * some changed and some need a role, the sentence names both.
 */
export function noRecordsWords(who: Rights): string {
  const all = Object.values(who.can ?? {});
  if (all.length === 0 || all.some((o) => o.changed === undefined)) return UNKNOWN_RECORDS_SENTENCE;
  const changed = all.filter((o) => o.changed).length;
  return changed === 0 ? NO_RECORDS_SENTENCE : changed === all.length ? APP_UPDATE_SENTENCE : ROLE_AND_UPDATE_SENTENCE;
}

/**
 * The sentence in the place of a control that this member may not use. With the objects of the app, it does not say "you
 * can read" to a member who reads nothing. `object` is the one of the control: when a newer publish stops it, the app
 * needs an update, and no role helps. ⚠️ Another object that changed says nothing about this one. With no `object`, the
 * words ask for an update alone only when each object changed. When some changed, they name the update and the role.
 */
export function readOnlyWords(who: Rights, object?: string): string {
  if (object && entry(who, object)?.changed) return APP_UPDATE_SENTENCE;
  if (writesAny(who)) return ROLE_SENTENCE;
  if (!who.can) return READ_ONLY_SENTENCE;
  if (seesNothing(who, who.objects ?? [])) {
    if (!object) return noRecordsWords(who);
    return entry(who, object)?.changed === null ? NO_RECORDS_SENTENCE : UNKNOWN_RECORDS_SENTENCE;
  }
  const all = Object.values(who.can);
  const changed = all.filter((o) => o.changed);
  const core = all.some((o) => o.core);
  if (object || changed.length === 0) return core ? CORE_CLOSED_SENTENCE : NO_ROLE_SENTENCE;
  return changed.length === all.length ? APP_UPDATE_SENTENCE : readSomeSentence(changed.some((o) => o.changed === "read"), core);
}

/** The words of a refusal for this member. The door gives the owner sentence for `read_only`, and it does not know `can`. */
export const wordsFor = (who: Rights, message: string): string =>
  (who.can && message === READ_ONLY_SENTENCE ? readOnlyWords(who) : message);

/**
 * The fields of an open form. A focus read can widen `can` while the form is open, and the form opened with no value of
 * a closed or a hidden field. So a field that was closed or hidden at the open stays so until the form opens again. Else
 * the save sends an empty value over a stored one that the member never saw. The same array when nothing widened.
 */
export function asOpened<F extends { key: string; closed?: boolean; reads?: boolean }>(fields: readonly F[], opened: readonly F[]): readonly F[] {
  const was = new Map(opened.map((f) => [f.key, f]));
  const shut = (f: F) => !f.closed && was.get(f.key)?.closed === true;
  const blind = (f: F) => f.reads === true && was.get(f.key)?.reads === false;
  if (!fields.some((f) => shut(f) || blind(f))) return fields;
  return fields.map((f) => ({ ...f, ...(shut(f) ? { closed: true } : {}), ...(blind(f) ? { reads: false } : {}) }));
}

/** Does the member read `object`? `keys` are its fields. An app can declare only a sum of it, so the verbs alone do not say. */
export function mayRead(who: Rights, object: string, keys: readonly string[]): boolean {
  const one = entry(who, object);
  return who.owner || !!one && (one.verbs.includes("list") || one.verbs.includes("get")
    || (one.unread !== null && keys.some((k) => !one.unread?.includes(k))));
}

/** The objects with `closed` on each field that no write of the member sets. The same array when there is none. */
export function withClosed<O extends { name: string; fields: readonly { key: string }[] }>(objects: readonly O[], can?: MemberCan): readonly O[] {
  const who: Rights = { owner: false, can };
  if (!can || !objects.some((o) => o.fields?.some((f) => !maySet(who, o.name, f.key)))) return objects;
  return objects.map((o) => ({ ...o, fields: o.fields.map((f) => (maySet(who, o.name, f.key) ? f : { ...f, closed: true })) }));
}
