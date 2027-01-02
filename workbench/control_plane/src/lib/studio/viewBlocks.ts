/**
 * The mapper from a manifest view to the block that draws it (STU-AF1, `ai_studio.md` §5.5).
 * Pure: no React, no context, no I/O.
 *
 * It composes the builders that exist. A table uses `tableBlock`, a board uses
 * `objectBoardBlock`, and a chart or a stat uses `chartViewBlock` and `statViewBlock` of D4c.
 * A form, a detail and a calendar are components, so the mapper gives the fields and the action, and the
 * app frame draws them. A view of another kind gives `null`, and `StudioPage` then shows the
 * "not built yet" card (D11b). The mapper adds no block and no node type.
 *
 * Each read goes through the door. A view whose `source.action` is not a declared action gets
 * `NOT_DECLARED_SENTENCE`, as the door guard answers.
 */
import type { FieldSpec } from "./fieldCheck";
import { TITLE_IS_ID, cardSlots, isSensitive, titleSlot } from "./fieldLevel";
import { tableBlock } from "./blocks";
import type { StudioSource } from "./dataDoor";
import { chartViewBlock, statViewBlock } from "./aggregateModel";
import { galleryBlock } from "./galleryModel";
import { logicFormSpec, type LogicFormSpec } from "./formModel";
import { computedKeys } from "./inlineEdit";
import type { ViewDef } from "./manifest";
import { type Rights, hiddenWords, hidesRecords, maySet, mayWrite, readOnlyWords } from "./memberCan";
import {
  boardNext, detailFields, fieldSpecs, formFields, noBoardReason, objectBoardBlock, tableFields,
} from "./packagePreview";
import { coreColumnsOf, coreListOf, type CoreColumn } from "./coreColumns";
import { isCoreRead } from "./doorVet";
import { viewObjectName } from "./pageModel";
import { hierarchyField, MAX_TREE_NODES } from "./treeModel";
import { RECORD_PDF_FIELD_SENTENCE } from "./recordPdfModel";
import { hasMe, resolveMe } from "./meToken";
import { rowActionsFor } from "./rowAction";
import { bulkActionsFor } from "./bulkAction";
import {
  NOT_DECLARED_SENTENCE, READ_ONLY_SENTENCE, verbMap, type DeclaredAction, type ObjectRow,
} from "./realDoor";

/** The most records that a list view reads. The store gives at most 100. */
export const VIEW_LIMIT = 100;

export interface ViewMapContext extends Rights {
  /** The actions that the door of the page holds. A viewer holds the reads only. */
  actions: readonly DeclaredAction[];
  objects: readonly Pick<ObjectRow, "name" | "label" | "fields" | "rules">[];
  /** The list bar's choices for one view. Absent when the bar is off. */
  lens?: ViewLens | null;
  /** The bulk bar of a table workspace (STU-LY-2b): its main table and the action ids of the page. */
  bulk?: { view: string; ids: readonly string[]; page?: string } | null;
  /** The email of the signed-in member. It replaces the `me` token of a view filter (STU-AF3b). */
  email?: string | null;
  /** The start of the record link for rows of an object (STU-AF5), or null. Absent when the frame has no record page. */
  recordBase?: ((object: string) => string | null) | null;
}

/**
 * What the list bar (STU-AF4) does to one view: it reads with a filter and a sort, it draws as
 * a table or a board, and a board takes the lanes of `group`. The args are the `list` input of
 * the door (`studio_query.list_input_schema`). Only the view named by `view` changes.
 */
export interface ViewLens {
  view: string;
  layout?: "table" | "board" | null;
  args?: { filter?: unknown[]; sort?: { field: string; dir: "asc" | "desc" } };
  group?: string | null;
}

export interface ViewNode {
  kind: "node";
  /** A genUI node that `GenerativeUINode` draws inside `StudioDataContext`. */
  node: { type: "template"; props: Record<string, unknown> };
}

export interface ViewForm {
  kind: "form";
  fields: FieldSpec[];
  /**
   * The action of the submit. It is the declared `submit` id when the view names one, a create
   * action or a logic action. Else it is the typed verb `object:<name>.create`.
   */
  action: string;
  /** Task 6781. The object that a create form writes. A declared submit id does not name it. Absent for a logic action. */
  object?: string;
  /** STU-E3-2a. The id of the form view. The submit sends it, and the gateway checks it. */
  view: string;
  title: string;
  /**
   * STU task 4848. Set for a form whose `submit` is a logic action: its own inputs, its lines
   * group and their conditions. The form sends its own body with a client key. Absent for a
   * record form, which behaves as before.
   */
  logic?: LogicFormSpec;
}

export interface ViewDetail {
  kind: "detail";
  fields: FieldSpec[];
  /** The list that gives the record to show. */
  source: { action: string; args: Record<string, unknown> };
}

export interface ViewCalendar {
  kind: "calendar";
  object: string;
  /** The date or datetime field that places a record. */
  start: string;
  startType: "date" | "datetime";
  /** The field that ends a record, or null. */
  end: string | null;
  /** The field that names a record: `card.title`, else the first text field, else `id`. */
  titleField: string;
  /** REL-R2. The title field when it is a relation: its words come from the names of the read. */
  titleRelation?: FieldSpec;
  /** SHARE-2c-2. The sensitive title field. Each event reads the words of `idNameCut`. */
  titleWithheld?: FieldSpec;
  /** The `list` of the object. The block adds the date window to its `filter`. */
  source: { action: string; args: Record<string, unknown> };
  /** The start of the record link, or null when the app declares no get. */
  openBase: string | null;
  title: string;
}

/** The page waits for the session email, so it does not read yet. It shows a loading state, not an error. */
export interface ViewLoading {
  kind: "loading";
}

export interface ViewProblem {
  kind: "problem";
  /** One plain sentence for the member. */
  reason: string;
}

/**
 * The Tree block (D18-2b). It reads the `tree` door op of one object with a hierarchy rule, and
 * draws the nodes as an expandable tree. A drag to a new parent calls the update action.
 */
export interface ViewTree {
  kind: "tree";
  title: string;
  object: string;
  /** The parent field of the first `hierarchy` rule of the object. */
  field: string;
  /** The text field that gives the label of a node, or null (the label is then the id). */
  labelField: string | null;
  /** SHARE-2c-2. The sensitive label field. Each row reads the words of `idName`. */
  labelWithheld?: FieldSpec;
  /** Up to two more fields, drawn as muted words after the label. */
  metaFields: FieldSpec[];
  /** The tree read: `object:<name>.tree` with the cap of one read. */
  source: { action: string; args: Record<string, unknown> };
  /** True when the app declares the update and the member may write. A viewer sees no drag. */
  canMove: boolean;
  /** The update action of a move, or null when `canMove` is false. */
  update: string | null;
}

/**
 * The recordPdf block (STU-D13d). One button makes the PDF of the picked record into one file field,
 * and one link opens it. The block reads the picked record through `get`, and never the first record.
 */
export interface ViewRecordPdf {
  kind: "recordPdf";
  title: string;
  object: string;
  /** The one file field of the view. It holds one file. */
  field: string;
  /** The read of one record: `object:<name>.get`. The block adds the id. */
  get: string;
  /** The render verb, `object:<name>.render`, when the app declares it and the member owns the app. Else null. */
  render: string | null;
  /** The member owns the app. A viewer gets the link only. */
  owner: boolean;
}

/**
 * The code block (L1b D1). The view names its screen, the file `screens/<Name>.tsx` (L1b-2 D9) of the files of the
 * version. `CodeScreenCell` reads the files and draws them through `CustomScreen`. It reads no object.
 */
export interface ViewCode {
  kind: "code";
  title: string;
  screen: string;
}

/**
 * BRAIN-8b-2. A read-only table of a core list: CRM records or project tasks. It reads no object of the app, so it is a kind
 * of its own. No path of an object table (edit, bulk, filter bar, layout switch) reaches it.
 */
export interface ViewCoreTable {
  kind: "core";
  title: string;
  /** The core list, for example `crm.list_deals`. The door finds the declared action that uses it. */
  action: string;
  columns: CoreColumn[];
}

/** What a view of a core read says when it is no table, or when it names no known column. */
export const CORE_VIEW_SENTENCE = "This view cannot show these records. Ask Mira to name the columns of the table.";

export type ViewModel =
  | ViewCoreTable | ViewNode | ViewForm | ViewDetail | ViewCalendar | ViewProblem | ViewLoading | ViewTree | ViewRecordPdf | ViewCode;

/** What a code view says when it names no screen (L1b D1). The server refuses such a manifest. */
export const CODE_SCREEN_SENTENCE = "This code view names no screen.";

/** What a tree view says when its object has no hierarchy rule. */
export const TREE_RULE_SENTENCE = "This tree needs an object with a hierarchy rule.";

type ListFields = readonly { key: string; type: string }[];

/**
 * The filter and the sort that a table or board view declares in `source.args` (STU-AF3b). The
 * `me` token of a person field becomes the email. No other key passes, because the list takes only
 * filter, sort, limit and offset. The count of the rail reads the same filter.
 */
export function ownListArgs(
  view: Pick<ViewDef, "source">, fields: ListFields | undefined, email: string | null | undefined,
): { filter?: unknown[]; sort?: { field: string; dir: "asc" | "desc" } } {
  const raw = view.source?.args;
  const out: { filter?: unknown[]; sort?: { field: string; dir: "asc" | "desc" } } = {};
  if (!raw) return out;
  if (Array.isArray(raw.filter) && raw.filter.length > 0) {
    const isPerson = (k: string) => fields?.find((f) => f.key === k)?.type === "person";
    const source = { action: "", args: { filter: raw.filter } };
    // With no email the token stays, and it matches no record.
    const resolved = resolveMe(source, email, isPerson) ?? source;
    out.filter = resolved.args?.filter as unknown[];
  }
  const sort = raw.sort as { field?: unknown; dir?: unknown } | undefined;
  if (sort && typeof sort.field === "string" && (sort.dir === "asc" || sort.dir === "desc")) {
    out.sort = { field: sort.field, dir: sort.dir };
  }
  return out;
}

/**
 * True when the view filter holds `me` on a person field and the email is not known yet. The door
 * refuses a literal `me`, so the page does not read until the email arrives.
 */
export function waitsForEmail(
  view: Pick<ViewDef, "source">, fields: ListFields | undefined, email: string | null | undefined,
): boolean {
  const filter = view.source?.args?.filter;
  if (!Array.isArray(filter) || filter.length === 0) return false;
  const isPerson = (k: string) => fields?.find((f) => f.key === k)?.type === "person";
  return resolveMe({ action: "", args: { filter } }, email, isPerson) === null;
}

/** The most conditions that the door takes in one filter (`MAX_FILTERS` of `studio_query.py`). */
export const MAX_FILTERS = 8;

const problem = (reason: string): ViewProblem => ({ kind: "problem", reason });
/** The sentence for a calendar with no usable start field. */
export const CALENDAR_START_SENTENCE = "This calendar needs a start field that is a date or datetime.";
const WRITE_CREATE = /^object:[a-z][a-z0-9_]{0,47}\.create$/;
/** STU task 4848. The `uses` of an action that runs a logic module. */
const LOGIC_USES = /^logic:[a-z][a-z0-9_]{0,47}$/;

/** A card of a card list shows this many fields under its title (`studio_layouts.md` §11.4). */
export const CARD_LIST_FIELDS = 2;

/**
 * STU-LOOK-2c. The Gallery node of a table view with `emphasis: "card"`. The title is `card.title`, else
 * the first text field of the view. The card shows the next two fields of the view. A file is never a
 * card field. The cover comes from `cover` only: a card list with no `cover` draws no image box. A
 * member who hides a column hides it on the cards too (`hideNode`), and a hidden cover drops the box.
 */
export function cardListBlock(
  view: Pick<ViewDef, "card" | "cover">,
  specs: readonly FieldSpec[],
  shown: readonly FieldSpec[],
  source: { action: string; args?: Record<string, unknown> },
  title: string,
  openBase: string | undefined,
): ViewNode["node"] {
  const titleSpec = specs.find((f) => f.key === view.card?.title) ?? shown.find((f) => f.type === "text" && !f.many);
  const titleKey = titleSlot(titleSpec);
  const listed = tableFields(shown).filter((f) => f.key !== titleKey && f.type !== "file");
  const cardFields = listed
    .slice(0, cardSlots(CARD_LIST_FIELDS, titleSpec, listed))
    .map((f) => f.key);
  const cover = view.cover ? specs.find((f) => f.key === view.cover && f.type === "file")?.key : undefined;
  // The fields of the view, and the title and the cover when the view does not name them.
  const fields = [...shown];
  for (const key of [titleSpec?.key, cover]) {
    const f = key ? specs.find((x) => x.key === key) : undefined;
    if (f && !fields.includes(f)) fields.push(f);
  }
  return galleryBlock({
    fields, cardFields, title, cardList: true,
    ...(titleKey ? { titleField: titleKey } : {}),
    ...(cover ? { coverField: cover } : {}),
    ...(openBase ? { openBase } : {}),
  }, source);
}

/**
 * The block of one view, or `null` when its kind is not built. Never throws.
 */
export function mapView(view: ViewDef, ctx: ViewMapContext): ViewModel | null {
  const lens = ctx.lens && ctx.lens.view === view.id && (view.block === "table" || view.block === "board") ? ctx.lens : null;
  // The layout switch moves the same rows between a table and a board.
  const block = lens?.layout ?? view.block;
  const label = view.title?.trim() || view.id;
  const kinds = ["table", "board", "chart", "stat", "form", "detail", "calendar", "tree", "recordPdf", "code"];
  if (!kinds.includes(view.block)) return null;
  // L1b D1: a code view reads no object and declares no source. The screen reads through the door itself.
  if (view.block === "code") {
    return view.screen ? { kind: "code", title: label, screen: view.screen } : problem(CODE_SCREEN_SENTENCE);
  }

  // The door guard: a source that names an undeclared action is refused, and no read is made.
  const sourceAction = view.source?.action;
  if (sourceAction && !ctx.actions.some((a) => a.id === sourceAction)) return problem(NOT_DECLARED_SENTENCE);
  if (view.block === "form" && view.submit && !ctx.actions.some((a) => a.id === view.submit)) {
    // SHARE-1f-2: with `can`, the page dropped each write that the member may not do, so the reason is the role.
    return problem(ctx.can ? readOnlyWords(ctx, viewObjectName(view) ?? undefined) : NOT_DECLARED_SENTENCE);
  }

  // BRAIN-8b-2: a core read. A view that also names an object would show the rows of the app under a CRM title.
  const coreUses = sourceAction ? ctx.actions.find((a) => a.id === sourceAction)?.uses : undefined;
  if (isCoreRead(coreUses)) {
    const list = coreListOf(view, ctx.actions);
    const columns = list && view.block === "table" && !view.object && !view.source?.object ? coreColumnsOf(list, view.columns) : [];
    return list && columns.length ? { kind: "core", title: label, action: list, columns } : problem(CORE_VIEW_SENTENCE);
  }

  // STU task 4848: a form whose submit is a logic action reads no object. It draws its own inputs.
  const submitUses = view.block === "form" && view.submit ? ctx.actions.find((a) => a.id === view.submit)?.uses : undefined;
  if (view.submit && submitUses && LOGIC_USES.test(submitUses)) {
    if (!ctx.owner) return problem(READ_ONLY_SENTENCE);
    const logic = logicFormSpec(view);
    // A2 refuses a logic form with no inputs and no lines. The renderer draws nothing for one.
    if (logic.fields.length === 0 && !logic.lines) return null;
    return { kind: "form", fields: logic.fields, action: view.submit, view: view.id, title: label, logic };
  }

  // SHARE-1g-2: the read of an object that the member does not see is empty, so no block draws a 0 or a "yet" for it.
  const reads = viewObjectName(view, ctx.actions);
  if (view.block !== "form" && hidesRecords(ctx, reads, ctx.objects)) return problem(hiddenWords(ctx, reads));

  if (view.block === "chart" || view.block === "stat") {
    const out = view.block === "chart" ? chartViewBlock(view, { actions: ctx.actions })
      : statViewBlock(view, { actions: ctx.actions });
    if (!out.ok) return problem(out.reason);
    // The aggregate read takes an email, and refuses the literal `me` (task 5149). So a tile resolves the token as
    // a list does, and waits for the session email.
    const source = out.node.props.source as StudioSource;
    if (!hasMe(source)) return { kind: "node", node: out.node };
    const read = ctx.objects.find((o) => o.name === viewObjectName(view, ctx.actions));
    if (waitsForEmail({ source }, read?.fields, ctx.email)) return { kind: "loading" };
    const filter = ownListArgs({ source }, read?.fields, ctx.email).filter;
    const mine = { ...source, args: { ...source.args, filter } };
    return { kind: "node", node: { ...out.node, props: { ...out.node.props, source: mine } } };
  }

  const name = viewObjectName(view, ctx.actions);
  const object = name ? ctx.objects.find((o) => o.name === name) : undefined;
  if (!name || !object) return problem(`“${label}” names no object that this app has.`);
  const specs = fieldSpecs(object as ObjectRow);
  const computed = computedKeys(object.rules);
  // A view lists the fields it names, in its order. With none, it lists every field.
  const named = view.fields?.length ? view.fields.map((k) => specs.find((f) => f.key === k)).filter((f): f is FieldSpec => !!f) : specs;
  const shown = named.length ? named : specs;
  const verbs = verbMap(ctx.actions);
  if (view.block === "tree") {
    // The tree read takes no filter: the door op takes `root_id`, `depth` and `limit` only. So a
    // `filter` of the view (and its `me` token) is ignored here, and the email is never awaited.
    const rule = hierarchyField(object);
    if (!rule) return problem(TREE_RULE_SENTENCE);
    const action = `object:${name}.tree`;
    if (verbs[action] === undefined) return problem(NOT_DECLARED_SENTENCE);
    // The first text field of the view's order is the label. Up to two more fields are meta.
    // SHARE-2c-2: a sensitive one gives no label, and it may still show as meta.
    const first = shown.find((f) => f.type === "text" && !f.many && f.key !== rule.field);
    const labelSpec = isSensitive(first) ? undefined : first;
    const meta = shown
      .filter((f) => f !== labelSpec && f.key !== rule.field && f.type !== "longText" && f.type !== "richText")
      .slice(0, 2);
    const update = `object:${name}.update`;
    const canMove = mayWrite(ctx, name, "update") && maySet(ctx, name, rule.field) && verbs[update] !== undefined;
    return {
      kind: "tree", title: view.title ?? object.label ?? object.name, object: name, field: rule.field, labelField: labelSpec?.key ?? null, ...(first && (!labelSpec || first.reads === false) ? { labelWithheld: first } : {}), metaFields: meta,
      source: { action, args: { limit: MAX_TREE_NODES } }, canMove, update: canMove ? update : null,
    };
  }
  if (view.block === "recordPdf") {
    // The view names exactly one file field that holds one file (`_check_record_pdf` of A2).
    const keys = view.fields ?? [];
    const file = keys.length === 1 ? specs.find((f) => f.key === keys[0]) : undefined;
    if (!file || file.type !== "file" || file.many) return problem(RECORD_PDF_FIELD_SENTENCE);
    const get = `object:${name}.get`;
    if (verbs[get] === undefined) return problem(NOT_DECLARED_SENTENCE);
    // A viewer holds the reads only (J2a), so a viewer never gets the render verb.
    const render = `object:${name}.render`;
    return {
      kind: "recordPdf", title: view.title ?? object.label ?? object.name, object: name, field: file.key, get,
      render: ctx.owner && verbs[render] !== undefined ? render : null, owner: ctx.owner,
    };
  }
  // The view's own filter and sort come first. The list bar adds its filter to it, and its sort wins.
  const listed = view.block === "table" || view.block === "board";
  if (listed && waitsForEmail(view, object.fields, ctx.email)) return { kind: "loading" };
  const own = listed ? ownListArgs(view, object.fields, ctx.email) : {};
  // The join holds at most MAX_FILTERS conditions. The view's own conditions come first and win,
  // because they are the intent of the app author. The bar conditions that do not fit are dropped.
  const filter = [...(own.filter ?? []), ...(lens?.args?.filter ?? [])].slice(0, MAX_FILTERS);
  const sort = lens?.args?.sort ?? own.sort;
  const list = {
    action: `object:${name}.list`,
    args: { limit: VIEW_LIMIT, ...(filter.length ? { filter } : {}), ...(sort ? { sort } : {}) },
  };
  if (verbs[list.action] === undefined && view.block !== "form") {
    return problem(NOT_DECLARED_SENTENCE);
  }

  switch (block) {
    case "table": {
      // STU-LOOK-2c: a card list draws the Gallery block (D19a). A member who picks the table layout in the
      // list bar gets the table. So does the main table of a `bulk` page (task 5156): a card list has no ticks.
      // The test reads `ctx.bulk` and not the eligible actions, so a viewer and a writer see the same table.
      if (view.emphasis === "card" && lens?.layout !== "table" && ctx.bulk?.view !== view.id) {
        return { kind: "node", node: cardListBlock(view, specs, shown, list, view.title ?? object.label ?? object.name, ctx.recordBase?.(name) ?? undefined) };
      }
      const canUpdate = mayWrite(ctx, name, "update") && verbs[`object:${name}.update`] !== undefined;
      // STU task 4849: a button on each row, for a member who may run it.
      const rowActions = rowActionsFor(view, ctx, object.fields.map((f) => f.key), specs);
      // STU-LY-2b: the bulk bar, on the main table of a table workspace only.
      const bulk = ctx.bulk?.view === view.id ? bulkActionsFor(ctx.bulk.ids, ctx, name) : [];
      return {
        kind: "node",
        node: tableBlock(tableFields(shown), list, view.title ?? object.label ?? object.name,
          { editable: canUpdate, computed: [...computed], openBase: ctx.recordBase?.(name) ?? undefined, rowActions, bulk,
            // The page and the view: each pair keeps its own selection.
            bulkScope: ctx.bulk?.page ? `${ctx.bulk.page}:${view.id}` : undefined }),
      };
    }
    case "board": {
      const canUpdate = mayWrite(ctx, name, "update") && verbs[`object:${name}.update`] !== undefined;
      const node = objectBoardBlock(object, specs, computed, list, canUpdate, lens?.group ?? null, ctx.recordBase?.(name) ?? undefined);
      return node ? { kind: "node", node } : problem(`${noBoardReason(specs)} ${boardNext(ctx.owner)}`);
    }
    case "detail":
      return { kind: "detail", fields: detailFields(shown), source: list };
    case "calendar": {
      const startField = specs.find((f) => f.key === view.start);
      if (!startField || (startField.type !== "date" && startField.type !== "datetime") || startField.many) {
        return problem(CALENDAR_START_SENTENCE);
      }
      const endField = specs.find((f) => f.key === view.end);
      const end = endField && (endField.type === "date" || endField.type === "datetime") && !endField.many ? endField.key : null;
      // The title: `card.title` when it names a field, else the first text field, else the id.
      const named = specs.find((f) => f.key === view.card?.title);
      const titleSpec = named ?? specs.find((f) => f.type === "text" && !f.many);
      const titleField = titleSlot(titleSpec) ?? TITLE_IS_ID;
      // A `me` view waits for the session email. The door refuses a literal `me`.
      if (waitsForEmail(view, object.fields, ctx.email)) return { kind: "loading" };
      // The own filter of the view comes first, with `me` resolved. The block adds the window after it.
      // A calendar ignores the sort of the view.
      const own = ownListArgs(view, object.fields, ctx.email).filter ?? [];
      return {
        kind: "calendar", object: name, start: startField.key, startType: startField.type, end, titleField,
        ...(named?.type === "relation" && titleField === named.key ? { titleRelation: named } : {}),
        ...(titleSpec && (isSensitive(titleSpec) || titleSpec.reads === false) ? { titleWithheld: titleSpec } : {}),
        source: { action: list.action, args: { limit: VIEW_LIMIT, ...(own.length ? { filter: own } : {}) } },
        openBase: ctx.recordBase?.(name) ?? null, title: view.title ?? object.label ?? object.name,
      };
    }
    case "form": {
      if (!mayWrite(ctx, name, "create")) return problem(readOnlyWords(ctx, name));
      const uses = view.submit ? ctx.actions.find((a) => a.id === view.submit)?.uses : `object:${name}.create`;
      // A declared submit that is not a create needs a chosen record. It is not built yet, so the
      // member sees the "not built yet" card and no door text.
      if (!uses || !WRITE_CREATE.test(uses)) return null;
      // STU-E3-2a fix: a declared submit sends its own action id. The verb map picks the first
      // plain action of a verb and skips an action with a `set`, so it can name another action.
      // The gateway checks that the action of a form view is its `submit`.
      return {
        kind: "form", fields: formFields(shown, computed), action: view.submit ?? uses, object: name, view: view.id,
        title: view.title ?? `New ${object.label ?? object.name}`,
      };
    }
    default:
      return null;
  }
}
