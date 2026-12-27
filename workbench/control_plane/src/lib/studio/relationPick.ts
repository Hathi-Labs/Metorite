/**
 * REL-R3. The record picker of a Studio relation field, apart from React.
 *
 * A relation whose target is an object of this app picks its record by name. The picker reads
 * `object:<to>.list` through the page's data door, so the viewer sees only what the door gives
 * them. The search is `contains` on the title field of the target (`titleFieldOf`, the REL-R1
 * rule that `studio_fields.title_key_of` twins). A title field that is not text takes no
 * `contains` (`studio_query.OPS_BY_TYPE`), so the picker then reads the first page and keeps the
 * records whose name holds the words.
 *
 * The door lists only the objects of its own app (`READ_SOURCE` of `realDoor.ts`). So a CRM core
 * target and its alias `crm.account` search the CRM list instead (`corePick.ts`, REL-R4b-2). A bare
 * `task`, `person` or `project` that the app declares as no object searches Projects or People
 * (`relatedPick.ts`, REL-R4c-3). Each other dotted target, as `crm.product` or a held target, keeps
 * the plain control of REL-R2.
 *
 * Fence: `components/studio/relationPick.test.ts`.
 */
import { LINKED_RECORD } from "./blocks";
import { type CorePickTarget, corePickFailed, corePickTarget, searchCore } from "./corePick";
import { coreKindOf } from "./coreTargets";
import { type Row, type StudioDataDoor, type StudioSource, rowsMeta } from "./dataDoor";
import type { FieldSpec } from "./fieldCheck";
import { idName, isSensitive, titleFieldOf } from "./fieldLevel";
import { pluralOf } from "./blockState";
import { type Rights, askWords, hidesRecords } from "./memberCan";
import { fieldSpecs, recordTitle } from "./packagePreview";
import { type DeclaredAction, DoorReadError, type ObjectRow, verbMap } from "./realDoor";
import { type RelatedPickTarget, relatedPickTarget, relatedPicker } from "./relatedPick";

/** One object that a relation can pick from: its label and its fields. */
export interface RelationTarget {
  label: string;
  fields: readonly FieldSpec[];
  /** SHARE-1i. The member cannot pick from this object. The sentence that the form shows in the place of the picker. */
  hidden?: string;
}

/** SHARE-1i. The target of each relation of a member that no other entry names. No object has this name. */
const ANY = "*";
/** SHARE-1i. No form asks a member for the id of a record. */
export const NO_PICK_SENTENCE = "You cannot pick a linked record here. Ask the owner of the app.";

/** The usual singular words on an "s" that no letter before it shows. A word that is not here stays as it is. */
const ONE_ON_S = /(^|[^a-z])(alias|atlas|bias|canvas|gas|lens)$/i;

/**
 * The label of more than one record, in the case of the author: "Customer" gives "Customers", "NDA" gives "NDAs".
 * A label that is plural already stays: "Customers", and never "Customerses". A word on "ss", "us" or "is", a word on a
 * capital "S" such as "GPS", and a word of `ONE_ON_S` is one thing, so it takes the ending.
 */
function manyOf(label: string): string {
  const one = label.trim();
  if (/[^suiS]s$/.test(one) && !ONE_ON_S.test(one)) return one;
  const many = pluralOf(one);
  return many.startsWith(one.toLowerCase()) ? `${one}${many.slice(one.length)}` : `${one.slice(0, -1)}ies`;
}

/** The objects of an app, by name, that a relation field can pick from. */
export type RelationTargets = Readonly<Record<string, RelationTarget>>;

/** The hits of one typed search. */
export const PICK_PAGE = 10;
/** The records that a search with no text field reads, and then filters by name. */
export const PICK_SCAN = 50;

/** The words of a search that failed with no sentence of the door. */
export const PICK_FAILED = "The search failed. Try again.";

/**
 * The pick targets of the objects of an app. Only an object whose list the app declares is a
 * target: the picker reads `object:<to>.list`. Another relation keeps the id box of REL-R2.
 * SHARE-1i: with `can`, `who` is a member. An object that the member does not read, or whose list the app does not
 * declare, gives a target with `hidden`, and so does each other relation. The owner and the flag off have none.
 */
export function relationTargets(objects: readonly ObjectRow[], actions: readonly DeclaredAction[] | undefined, who?: Rights): RelationTargets {
  const verbs = verbMap(actions);
  const out: Record<string, RelationTarget> = {};
  const member = !!who?.can;
  if (member) out[ANY] = { label: "Linked record", fields: [], hidden: NO_PICK_SENTENCE };
  for (const o of objects) {
    if (who && hidesRecords(who, o.name, objects)) {
      const label = o.label ?? o.name;
      out[o.name] = { label, fields: [], hidden: `You cannot see ${manyOf(label)}, so you cannot pick one here. ${askWords(who, o.name)}` };
      continue;
    }
    if (verbs[`object:${o.name}.list`] === undefined) continue;
    out[o.name] = { label: o.label ?? o.name, fields: fieldSpecs(o) };
  }
  return out;
}

/** One target that a relation field picks from: an object of this app, a CRM core target, or a bare core name. */
export type PickTarget = RelationTarget | CorePickTarget | RelatedPickTarget;

/**
 * The target that a relation field picks from. A CRM core target gives its CRM pick target
 * (REL-R4b-2). REL-R4c-3: a bare `task`, `person` or `project` gives its related pick target when
 * `declared` holds no object of that name. `declared` holds the names of ALL the objects that the
 * manifest declares, the rule of `_declared_objects` in `invoke.py`. With no `declared`, a bare name
 * is read as an object of this app, so the form keeps its id box and never guesses. The result is
 * null for each other dotted target, for an object the caller did not give, and for a form with no
 * `targets`.
 */
export function pickTarget(f: FieldSpec, targets?: RelationTargets, declared?: readonly string[]): PickTarget | null {
  if (f.type !== "relation" || !f.to || !targets) return null;
  const core = corePickTarget(f.to);
  if (core) return core;
  const none = Object.hasOwn(targets, ANY) ? targets[ANY] : null;
  if (f.to.includes(".")) return none;
  const related = declared ? relatedPickTarget(coreKindOf(f.to, declared)) : null;
  if (related) return related;
  return Object.hasOwn(targets, f.to) ? targets[f.to] : none;
}

/** SHARE-1i. The sentence in the place of the picker, for a member who cannot pick. Null for a target with a picker, and for none. */
export const noPickWords = (t: PickTarget | null): string | null => (t && "hidden" in t ? t.hidden ?? null : null);

/** True when a pick target is a CRM core target. */
export const isCorePick = (t: PickTarget): t is CorePickTarget => "core" in t;

/** True when a pick target is a bare core name (REL-R4c-3). */
export const isRelatedPick = (t: PickTarget): t is RelatedPickTarget => "related" in t;

/** What the one picker control needs: the label of a pick, the search, and the words of a failure. */
export interface Picker {
  label: string;
  search: (query: string, exclude: readonly string[]) => Promise<{ id: string; name: string }[]>;
  failed: (error: unknown) => string;
}

/**
 * The picker of a target: the door for an object of this app, the CRM list for a CRM core target,
 * and Projects or People for a bare core name. Make it once for each control: the picker of a
 * project keeps the tree that it read.
 */
export function pickerOf(door: StudioDataDoor, to: string, target: PickTarget): Picker {
  // ONE-2: a door of sample rows reaches no live list. A CRM or core target gets sample names.
  if (door.sample && (isCorePick(target) || isRelatedPick(target))) return samplePicker(to, target.label);
  if (isCorePick(target)) {
    return { label: target.label, search: (q, exclude) => searchCore(target, q, exclude), failed: corePickFailed };
  }
  if (isRelatedPick(target)) return relatedPicker(target);
  return { label: target.label, search: (q, exclude) => searchRecords(door, to, target, q, exclude), failed: pickFailed };
}

/** ONE-2: the sample names that a picker of a sample door offers. */
export const SAMPLE_PICKS = 3;

/**
 * ONE-2. The picker of a CRM or core target on a door of sample rows: fixed sample names, filtered
 * by the typed words. It reads nothing, so the app pane of the Studio IDE shows no live record.
 */
export function samplePicker(to: string, label: string): Picker {
  const names = Array.from({ length: SAMPLE_PICKS }, (_, i) => ({ id: `sample-${to}-${i + 1}`, name: `Sample ${label.toLowerCase()} ${i + 1}` }));
  return {
    label,
    search: async (query, exclude) => {
      const q = query.trim().toLowerCase();
      const skip = new Set(exclude);
      return names.filter((n) => !skip.has(n.id) && (!q || n.name.toLowerCase().includes(q)));
    },
    failed: pickFailed,
  };
}

/** The title field of the target when it takes `contains`. A sensitive one names no record (SHARE-2b). */
function searchable(target: RelationTarget): string | null {
  const f = titleFieldOf(target.fields);
  return f && (f.type === "text" || f.type === "email") && !f.many && !isSensitive(f) ? f.key : null;
}

/** The list read of one search. An empty query reads the first records. */
export function pickSource(to: string, target: RelationTarget, query: string): StudioSource {
  const q = query.trim();
  const key = searchable(target);
  if (key && q) return { action: `object:${to}.list`, args: { filter: [{ field: key, op: "contains", value: q }], limit: PICK_PAGE } };
  return { action: `object:${to}.list`, args: { limit: key ? PICK_PAGE : PICK_SCAN } };
}

/** The name of one listed record, and never its whole id. A sensitive title gives `idName` (SHARE-2c-2). */
export function hitName(target: RelationTarget, row: Row, rows: readonly Row[]): string {
  const id = String(row.id ?? "");
  const title = titleFieldOf(target.fields);
  if (isSensitive(title)) return idName({ record: title?.record ?? target.label }, id);
  const words = recordTitle(target.fields, row, rowsMeta(rows)?.names);
  return words && words !== id ? words : LINKED_RECORD;
}

/**
 * The hits of one search, through the door. `exclude` drops the records that the field holds
 * already. A failed read throws, and `pickFailed` gives its words.
 */
export async function searchRecords(
  door: StudioDataDoor, to: string, target: RelationTarget, query: string, exclude: readonly string[] = [],
): Promise<{ id: string; name: string }[]> {
  const rows = await door.read(pickSource(to, target, query));
  const q = query.trim().toLowerCase();
  const local = !searchable(target) && q !== "";
  const skip = new Set(exclude);
  const out: { id: string; name: string }[] = [];
  for (const row of rows) {
    const id = typeof row.id === "string" ? row.id : "";
    if (!id || skip.has(id)) continue;
    const name = hitName(target, row, rows);
    if (local && !name.toLowerCase().includes(q)) continue;
    out.push({ id, name });
    if (out.length >= PICK_PAGE) break;
  }
  return out;
}

/** The words of a failed search: the sentence of the door, never raw error text. */
export function pickFailed(error: unknown): string {
  return error instanceof DoorReadError && error.message ? error.message : PICK_FAILED;
}

/** The ids of a picked relation draft, and the draft of a list of ids. They are pure (`relationDraft.ts`). */
export { draftIds, idsDraft } from "./relationDraft";
