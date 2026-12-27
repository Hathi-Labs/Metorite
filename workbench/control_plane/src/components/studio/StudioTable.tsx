"use client";

/**
 * The Table block with inline edit (`ai_studio.md` §14 D2b-1, slice STU-D2b).
 *
 * A Table whose node says `data.editable` draws here. It is the one `dataGrid`
 * template, with a `GridEdit` supplied (`genui/DataGrid.tsx`). A click on a
 * cell of a scalar field opens its editor. A text-like cell commits on Enter
 * or on blur, and Escape cancels. A tick commits at once. A select opens its
 * list and commits on a pick. The store is `lib/studio/inlineEdit.ts`: the
 * cell shows the new value, one update follows, and a refusal puts the old
 * value back and says why in the line above the grid.
 *
 * ⚠️ This file never calls `door.run`. Only the edit store writes, and the
 * Table reads only through `door.read` in `GenerativeUINode`.
 *
 * STU-L4c-2 (task 5076): in the frame of a custom screen this Table only shows rows. The kit
 * build swaps `gridWrites.ts`, so `BLOCK_WRITES` is false there: no edit, no row action and no
 * bulk bar, whatever the props say.
 *
 * STU task 4849: a node with `data.rowActions` draws a button on each row
 * (`StudioRowAction.tsx`). The button takes its args from the row as the door
 * read it, never from a value that the member set and the door has not saved.
 * OPM-1e-4: the question names the row by the `subject` field of the action, if it has one.
 *
 * STU-LY-2b: a node with `data.bulk` draws a checkbox on each row and the bulk
 * bar (`StudioBulkBar.tsx`). The store `lib/studio/bulkAction.ts` runs the
 * actions, one record at a time. A new read drops each selected id that its rows
 * do not hold. `data.bulkScope` names the page and the view, so each has its own
 * store and no selection moves to another page.
 */
import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";

import { DataGrid, type GridEdit, type GridRowEnd, type GridSelect } from "@/components/genui/DataGrid";
import StudioBulkBar from "@/components/studio/StudioBulkBar";
import { BLOCK_WRITES } from "@/components/studio/gridWrites";
import { cellEditor } from "@/components/studio/StudioCellEditors";
import StudioRowAction from "@/components/studio/StudioRowAction";
import { parseFields } from "@/lib/studio/blocks";
import { type BulkStore, type BulkTarget, bulkStoreFor, parseBulkActions } from "@/lib/studio/bulkAction";
import type { Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
import { gridData, rowsMeta } from "@/lib/studio/dataDoor";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { idName, isSensitive, isWithheld, titleFieldOf } from "@/lib/studio/fieldLevel";
import { cellId, computedKeys, createEditor, type EditState } from "@/lib/studio/inlineEdit";
import { parseRowActions, rowActionSubject } from "@/lib/studio/rowAction";

const NO_UNSUBSCRIBE = () => {};
const IDLE: EditState = { editing: null, shown: {}, pending: new Set(), alert: null, live: "" };

/** The update verb that pairs with a list source, or null. */
export function updateOf(source: StudioSource | null): string | null {
  const m = source ? /^(object:[a-z][a-z0-9_]*)\.list$/.exec(source.action) : null;
  return m ? `${m[1]}.update` : null;
}

/**
 * The words that name a row in the question of a row action (STU task 4849): the first text
 * field of the table with a value, else the id of the record. SHARE-2c-2: when the first text field is
 * sensitive, `idName` names the row, because the words go to a toast and a question.
 */
export function rowSubject(fields: readonly FieldSpec[], row: Row): string | null {
  for (const f of fields) {
    if (f.type === "text" && !f.many && (isSensitive(f) || isWithheld(f, row[f.key]))) return row.id == null ? null : idName(f, row.id);
    const v = row[f.key];
    if (f.type === "text" && !f.many && typeof v === "string" && v.trim()) return v.trim();
  }
  if (row.id === undefined || row.id === null) return null;
  const title = titleFieldOf(fields);
  return isSensitive(title) || (title && isWithheld(title, row[title.key])) ? idName(title, row.id) : String(row.id);
}

export interface StudioTableProps {
  /** The `data` of the node: `fields`, `title`, `filterable`, `editable`, `computed`. */
  data: Record<string, unknown>;
  rows: Row[];
  door: StudioDataDoor;
  source: StudioSource;
  /** The bulk store, for a test. The Table makes its own when none is given. */
  bulkStore?: BulkStore;
}

export default function StudioTable({ data, rows, door, source, bulkStore }: StudioTableProps) {
  const fieldsKey = JSON.stringify(data.fields ?? null);
  const computedList = Array.isArray(data.computed) ? data.computed.filter((x): x is string => typeof x === "string") : [];
  const computedKey = computedList.join(",");
  const fields = useMemo(() => parseFields(data.fields), [fieldsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const computed = useMemo(() => computedKeys(computedList.map((target) => ({ kind: "formula", target }))), [computedKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const update = BLOCK_WRITES && data.editable === true ? updateOf(source) : null;
  const editor = useMemo(
    () => (update ? createEditor(door, update, fields, computed) : null),
    [door, update, fields, computed],
  );
  const subscribe = useCallback((fn: () => void) => (editor ? editor.subscribe(fn) : NO_UNSUBSCRIBE), [editor]);
  const st = useSyncExternalStore(subscribe, () => editor?.getState() ?? IDLE, () => editor?.getState() ?? IDLE);
  useEffect(() => editor?.settle(), [editor, rows]);

  // The values that the member set and the door has not confirmed sit over the stored rows.
  const shownRows = useMemo(
    () => rows.map((r) => (typeof r.id === "string" && st.shown[r.id] ? { ...r, ...st.shown[r.id] } : r)),
    [rows, st.shown],
  );
  const byId = useMemo(() => new Map(shownRows.map((r) => [String(r.id), r] as const)), [shownRows]);

  const edit = useMemo<GridEdit | undefined>(() => {
    if (!editor) return undefined;
    const keyAt = (index: number): string | undefined => fields[index]?.key;
    const can = (index: number) => {
      const k = keyAt(index);
      return k !== undefined && editor.canEdit(k);
    };
    return {
      can,
      open: (id, index) => { const k = keyAt(index); if (k) editor.open(id, k); },
      pending: (id, index) => st.pending.has(cellId(id, keyAt(index) ?? "")),
      editor: (id, index) => {
        const f = fields[index];
        if (!f) return null;
        const current = byId.get(id)?.[f.key];
        const busy = st.pending.has(cellId(id, f.key));
        return cellEditor({
          field: f, current, busy,
          editing: st.editing?.id === id && st.editing.key === f.key,
          onCommit: (draft) => { void editor.commit(id, f.key, draft, current); },
          onCancel: () => editor.cancel(),
        });
      },
    };
  }, [editor, fields, st.editing, st.pending, byId]);

  // STU task 4849: the row actions. Each one reads its args from the stored row.
  const rowActionsKey = JSON.stringify(data.rowActions ?? null);
  const rowActions = useMemo(() => (BLOCK_WRITES ? parseRowActions(data.rowActions) : []), [rowActionsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const readById = useMemo(() => new Map(rows.map((r) => [String(r.id), r] as const)), [rows]);
  const names = rowsMeta(rows)?.names;
  const rowEnd = useMemo<GridRowEnd | undefined>(() => {
    if (rowActions.length === 0) return undefined;
    return {
      label: "Actions",
      render: (id) => {
        const row = readById.get(id);
        if (!row) return null;
        const subject = rowSubject(fields, row);
        // OPM-1e-4: an action with a `subject` names the row by that field. A relation shows its title.
        return rowActions.map((a) => (
          <StudioRowAction key={a.action + a.label} door={door} spec={a} row={row}
            subject={rowActionSubject(a, row, names) ?? subject} />
        ));
      },
    };
  }, [rowActions, readById, door, fields, names]);

  // STU-LY-2b: the bulk bar. Each record of a run takes its name from the row as the door read it.
  const bulkKey = JSON.stringify(data.bulk ?? null);
  const bulkActions = useMemo(() => (BLOCK_WRITES ? parseBulkActions(data.bulk) : []), [bulkKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const bulkScope = typeof data.bulkScope === "string" ? data.bulkScope : "";
  const bulk = useMemo(() => bulkStore ?? bulkStoreFor(door, bulkScope), [bulkStore, door, bulkScope, bulkKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const bulkState = useSyncExternalStore(bulk.subscribe, bulk.getState, bulk.getState);
  const targets = useMemo<BulkTarget[]>(() => rows.flatMap((r) => (r.id === undefined || r.id === null ? []
    : [{ id: String(r.id), name: rowSubject(fields, r) ?? String(r.id) }])), [rows, fields]);
  useEffect(() => bulk.keep(new Set(targets.map((t) => t.id))), [bulk, targets]);
  const select: GridSelect | undefined = bulkActions.length > 0 ? {
    selected: (id) => bulkState.selected.has(id),
    toggle: bulk.toggle,
    disabled: bulkState.running,
    label: (id) => `Select ${targets.find((t) => t.id === id)?.name ?? id}`,
    bar: (shown) => <StudioBulkBar store={bulk} actions={bulkActions} rows={targets} shown={shown} />,
  } : undefined;

  // `shownRows` is a new list, so the names of the linked records come from the read rows.
  const grid = useMemo(() => gridData(data, shownRows, rowsMeta(rows)?.names), [data, shownRows, rows]);

  return (
    <div className="space-y-2">
      {/* The slot keeps its height, so a refusal does not push the grid down. */}
      <div data-refusal-slot="" className="min-h-7">
        {st.alert ? (
          <p role="alert" className="rounded-md bg-destructive/10 px-2 py-1 text-xs text-destructive">{st.alert}</p>
        ) : null}
      </div>
      <p className="sr-only" aria-live="polite">{st.live}</p>
      <DataGrid data={grid} edit={edit} rowEnd={rowEnd} select={select} />
    </div>
  );
}
