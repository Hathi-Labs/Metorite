/**
 * The pure half of `/studio/package-preview` (`ai_studio.md` §14 D2b-1, slice STU-D2b).
 *
 * The route reads a package and its object rows from the gateway, and turns an
 * object into the fields that the Table, the Form and the Detail take. It maps
 * no view to a node and reads no page of the manifest (PKG-8 owns that).
 */
import type { FieldSpec } from "./fieldCheck";
import { cardSlots, idName, isSensitive, isWithheld, readsFor, titleFieldOf, titleSlot, withReads } from "./fieldLevel";
import { type RelationNames, FIELD_TYPE_LIST, displayValue, extrasOf } from "./blocks";
import { boardBlock, MAX_CARD_FIELDS } from "./boardModel";
import type { FieldType } from "./manifest";
import { isCoreWrite } from "./doorVet";
import { type MemberCan, type Rights, mayRun, withClosed } from "./memberCan";
import { viewerActions, type DeclaredAction, type ObjectRow, type PackageAccess } from "./realDoor";

/** The most columns that the Table draws. The Form and the Detail show every field. */
export const MAX_TABLE_COLUMNS = 8;

/**
 * What the page offers to who reads it (J2a). The owner gets every control, as
 * before. A viewer reads an app that another member owns, through an install, and
 * gets only the reads: no cell edit, no drag, no form, no record delete, no IDE and
 * no app delete. The door of a viewer holds the read actions, and the core writes (BRAIN-8c), which run only after
 * an approval card and with the access of the viewer. SHARE-1f-2: with `can`, it also holds each create, update and
 * delete that the roles of the viewer run, and the blocks draw them.
 */
export interface PreviewControls extends Rights {
  /** The actions that the door of the page holds. */
  actions: DeclaredAction[];
}

export function previewControls(
  access: PackageAccess, actions: readonly DeclaredAction[] | undefined, can?: MemberCan,
): PreviewControls {
  if (access === "owner") return { owner: true, actions: [...(actions ?? [])] };
  const held = viewerActions(actions);
  if (!can) return { owner: false, actions: held };
  const who = { owner: false, can };
  return {
    ...who, ...(held.some((a) => isCoreWrite(a.uses)) ? { cards: true } : {}),
    actions: (actions ?? []).filter((a) => held.includes(a) || (!!a && mayRun(who, a))),
  };
}

/** The empty state of a viewer when the installed version has no object. */
export const VIEWER_NO_OBJECT = "This app has nothing to show yet. Its owner can change that in Studio.";

/** SHARE-1f-2. The `reads` mark of `withReads`. A hidden field also names its object, for `idName`. */
const marksOf = (f: object, record: string | undefined): { reads?: boolean; record?: string } => {
  const { reads } = f as { reads?: unknown };
  return typeof reads !== "boolean" ? {} : reads ? { reads } : { reads, ...(record ? { record } : {}) };
};

/** The fields of an object row of the gateway, as the blocks read them. */
export function fieldSpecs(object: Pick<ObjectRow, "fields"> & Partial<Pick<ObjectRow, "name" | "label">>): FieldSpec[] {
  const out: FieldSpec[] = [];
  for (const f of object.fields ?? []) {
    if (!f || typeof f.key !== "string" || !FIELD_TYPE_LIST.includes(f.type as FieldType)) continue;
    out.push({
      key: f.key,
      type: f.type as FieldType,
      label: f.label ?? undefined,
      required: f.required === true,
      many: f.many === true,
      options: Array.isArray(f.options) ? f.options : undefined,
      to: f.to ?? undefined,
      ...extrasOf(f as unknown as Record<string, unknown>),
      ...(typeof f.lines === "string" ? { lines: f.lines } : {}),
      ...(typeof f.sensitivity === "string" ? { sensitivity: f.sensitivity, record: object.label || object.name } : {}),
      ...marksOf(f, object.label || object.name),
      ...(f.closed === true ? { closed: true } : {}),
    });
  }
  return out;
}

/** C13. A lines relation holds no value: its lines are records of another object. */
export const isLinesField = (f: FieldSpec): boolean => typeof f.lines === "string";

/**
 * The columns of the Table: the first fields, with a field of many values last.
 * A long text stays out, as in the sample Table. It wraps into a tall, narrow
 * cell, and the Detail sheet shows it whole. A lines relation stays out too,
 * because it holds no value to show.
 */
export function tableFields(fields: readonly FieldSpec[]): FieldSpec[] {
  const shown = fields.filter((f) => f.type !== "longText" && !isLinesField(f));
  const single = shown.filter((f) => !f.many);
  const many = shown.filter((f) => f.many);
  return [...single, ...many].slice(0, MAX_TABLE_COLUMNS);
}

/**
 * The fields of a Form. A field that a `formula` or `rollup` rule fills is left out:
 * the store refuses a write to it (422 `computed_field`), even `null`. The Detail
 * sheet and the Table still show it. A lines relation (C13) is left out too: it
 * holds no value, and the store refuses one. The grid of D17 edits the lines.
 */
export function formFields(fields: readonly FieldSpec[], computed: ReadonlySet<string>): FieldSpec[] {
  // C15a: the store fills an autonumber, so no form holds it.
  return fields.filter((f) => !computed.has(f.key) && !isLinesField(f) && f.type !== "autonumber");
}

/**
 * The fields of the Detail sheet: every field but a lines relation (C13). A lines
 * relation holds no value on the record, so a dash there would read as "no lines".
 * A computed field stays, because the Detail shows what the store filled.
 */
export function detailFields(fields: readonly FieldSpec[]): FieldSpec[] {
  return fields.filter((f) => !isLinesField(f));
}

/**
 * The select field that makes the lanes of a Board: the first select field of one value
 * that carries options and that no `formula` or `rollup` rule fills. The store refuses a
 * write to a computed key, so a drop on such a field would always fail.
 */
export function boardGroupKeys(fields: readonly FieldSpec[], computed: ReadonlySet<string>): string[] {
  return fields.filter((x) => x.type === "select" && x.many !== true && !computed.has(x.key)
    && (x.options?.length ?? 0) > 0).map((x) => x.key);
}

/** The lane field: `prefer` when it can make lanes (STU-AF4, the group of the list bar), else the first one. */
export function boardGroupKey(fields: readonly FieldSpec[], computed: ReadonlySet<string>, prefer?: string | null): string | null {
  const keys = boardGroupKeys(fields, computed);
  return (prefer && keys.includes(prefer) ? prefer : keys[0]) ?? null;
}

/** Why an object has no Board, in the words of a member (UX_RUBRIC U12). {@link boardNext} says what comes next. */
export function noBoardReason(fields: readonly FieldSpec[]): string {
  if (!fields.some((f) => f.type === "select")) return "A Board needs a list of choices, such as a status. These records have none.";
  return "A Board needs a list of choices where a person picks one, such as a status. These records have a list, but not of this kind.";
}

/** What helps when there is no Board. Only the owner can change the app. */
export const boardNext = (owner: boolean): string =>
  (owner ? "Ask Mira to add such a list, then publish the app." : "The owner of the app can add such a list.");

/**
 * The Board node of an object (`ai_studio.md` §14 D3b): lanes by the select field, a card per
 * record, and a drop that runs `object:<name>.update`. It is `boardBlock` from D3 with the
 * object's own fields. It returns null when the object has no select field to group by.
 */
export function objectBoardBlock(
  object: { name: string; label?: string | null },
  fields: readonly FieldSpec[],
  computed: ReadonlySet<string>,
  source: { action: string; args?: Record<string, unknown> },
  /** Does the manifest declare `object:<name>.update`? Without it the cards do not drag. */
  canUpdate = true,
  /** The lane field that the member picked in the list bar (AF-4). */
  groupKey: string | null = null,
  /** The start of the record link of a card (STU-AF5). */
  openBase?: string,
): ReturnType<typeof boardBlock> | null {
  const groupBy = boardGroupKey(fields, computed, groupKey);
  if (!groupBy) return null;
  const title = titleFieldOf(fields.filter((f) => f.key !== groupBy));
  const titleKey = titleSlot(title);
  const listed = fields
    .filter((f) => f.key !== groupBy && f.key !== titleKey && f.type !== "longText" && f.many !== true);
  const cardFields = listed.slice(0, cardSlots(MAX_CARD_FIELDS, title, listed)).map((f) => f.key);
  return boardBlock({
    fields, groupBy, ...(titleKey ? { titleField: titleKey } : {}), cardFields,
    // SHARE-1f-2: a drop sets the lane field, so a closed one gives no drag.
    ...(canUpdate && !fields.some((f) => f.key === groupBy && f.closed) ? { update: `object:${object.name}.update` } : {}), title: object.label ?? object.name,
    ...(openBase ? { openBase } : {}),
  }, source);
}

/** The sentence for a query that names no object, or null. The page then shows the first object. */
export function missingObjectNote(
  objects: readonly Pick<ObjectRow, "name" | "label">[], wanted: string | null,
): string | null {
  if (!wanted || objects.length === 0 || objects.some((o) => o.name === wanted)) return null;
  return `This app has no records with the name ${wanted}. This page shows ${objects[0].label ?? objects[0].name}.`;
}

/**
 * SHARE-2c-2. The app as this member reads it: each sensitive field says if the member reads it (`readsFor`), and each
 * field that no write of the member sets says so (`withClosed`, SHARE-1f-2).
 */
export function readableDetail<D extends { access: "owner" | "viewer"; objects: ObjectRow[]; can?: MemberCan }>(detail: D): D {
  const objects = withClosed(withReads(detail.objects, readsFor(detail.access, detail.can)), detail.can);
  return objects === detail.objects ? detail : { ...detail, objects: objects as ObjectRow[] };
}

/**
 * The words on the SCREEN that name a record: a heading, an option of a select, a dialog. SHARE-2c-2: a record with
 * a sensitive title reads as its object and the last marks of its id (`idName`). Each other record reads `recordTitle`.
 */
export function recordName(
  fields: readonly FieldSpec[], row: Record<string, unknown>, names?: RelationNames,
): string {
  const field = titleFieldOf(fields);
  return isSensitive(field) || (field && isWithheld(field, row[field.key])) ? idName(field, row.id) : recordTitle(fields, row, names);
}

/**
 * The title of a record as DATA, the twin of `record_title` of the gateway (`studio_title_rule.json` holds the two
 * equal). A screen draws `recordName`. A title never holds a sensitive value. A relation title reads the names of the
 * linked records (REL-R2, `relationText`). A record with no title text is named by its id.
 */
export function recordTitle(
  fields: readonly FieldSpec[], row: Record<string, unknown>, names?: RelationNames,
): string {
  const field = titleFieldOf(fields);
  const v = field && !isSensitive(field) ? row[field.key] : undefined;
  const words = field?.type === "relation" ? displayValue(field, v, names) : typeof v === "string" ? v.trim() : "";
  return words || String(row.id ?? "");
}

/** The picks for the package, the object and the record, from the query. */
export function pickObject(objects: readonly ObjectRow[], wanted: string | null): ObjectRow | undefined {
  return objects.find((o) => o.name === wanted) ?? objects[0];
}

export function previewHref(pkg: string, object?: string): string {
  const q = new URLSearchParams({ pkg });
  if (object) q.set("object", object);
  return `/studio/package-preview?${q.toString()}`;
}
