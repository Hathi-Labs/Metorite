"use client";

/**
 * The field studio of a Native CRM (WS-53 CRM-C4c).
 *
 * Spec: project-docs/specs/crm_platform.md section 20.7, "CRM-C4c: the studio
 * UI". The owner asked for "a good system for creating and setting up the
 * fields like it is there on ZOHO CRM".
 *
 * `FieldsCard` draws this in the `fields` settings section when the layout
 * says `studio_admin`: the flag `CRM_FIELD_STUDIO_ORGS` allows the org, the
 * caller is an admin, and the mode is Native. In each other case the admin
 * sees the read-only card of today.
 *
 * - One tab for each record type: leads, contacts, companies and deals.
 * - The fields in no section come first, then each section in order, then the
 *   retired fields. A field or a section moves by HTML5 drag, as in the stage
 *   grid (`PipelineSettings.tsx`). A drop sends the whole order in one
 *   `PUT /crm/field-layout/{entity}`. "Move up" and "Move down" on each
 *   field, section and option send the same order, for a keyboard and a
 *   phone (review P2).
 * - Each write goes through `lib/fieldStudio.ts`, and then the studio calls
 *   `refresh` of `useFieldLayout`. A write re-reads what is on screen, also
 *   after a refusal (`workbench/AGENTS.md`, CRM rule 2).
 * - A retire and a section delete ask first, in a `ConfirmDialog`.
 * - An order, a Restore, a retire and a section delete run through
 *   `useAction` and show a `SaveMark` at the foot of the card (CRM-U17b-2c).
 *   The order and Restore offer Undo. A change of tab clears the entries.
 */

import { useCallback, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import type { SaveMarkProps } from "@/components/ui/SaveMark";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useUndo } from "@/components/UndoProvider";
import { invalidate } from "@/lib/dataCache";
import { IDLE_ACTION, useAction, type ActionSpec } from "@/lib/useAction";
import type { FieldDef } from "../lib/fields";
import type { FieldLayout, FieldSection } from "../lib/fieldLayout";
import {
  RETIRE_BODY,
  createField,
  createSection,
  deleteSection,
  layoutBody,
  moveField,
  moveSection,
  patchField,
  putFieldLayout,
  readFieldOptions,
  renameSection,
  restoreField,
  retireField,
  sectionDeleteBody,
  sectionFieldCount,
  stepField,
  stepSection,
  studioLayout,
  typeLabel,
  type FieldDraft,
  type StudioLayout,
} from "../lib/fieldStudio";
import type { EntitySlug } from "../lib/types";
import { readFieldLayout, useFieldLayout } from "../lib/useCrmMode";
import { restoredLayout, retiredLayout } from "../lib/cardSaves";
import { writeBusy } from "../lib/pipelineSaves";
import { fieldOrderSpec, fieldRestoreSpec, type CardWrite } from "../lib/saveUndo";
import MarkLine from "./MarkLine";
import FieldStudioFieldDialog, { type FieldForm } from "./FieldStudioFieldDialog";
import FieldStudioSectionDialog, { type SectionForm } from "./FieldStudioSectionDialog";

export const STUDIO_TITLE = "Fields";
export const STUDIO_NOTE =
  "Add, rename, hide and order the fields of each record type. Drag a field or a section, or use its arrows, to move it.";
export const NO_SECTION_LABEL = "No section";
export const RETIRED_LABEL = "Retired fields";
export const EMPTY_GROUP = "Drag a field here.";

export type StudioEntity = { slug: EntitySlug; label: string };

/** What the view asks the studio to do. */
export type StudioHandlers = {
  onEntity: (entity: EntitySlug) => void;
  onNewField: (section: string | null) => void;
  onEdit: (def: FieldDef) => void;
  onRestore: (def: FieldDef) => void;
  onNewSection: () => void;
  onRenameSection: (section: FieldSection) => void;
  onDeleteSection: (section: FieldSection, count: number) => void;
  /** A drop gave a new order. The studio sends it. */
  onMove: (next: StudioLayout) => void;
  onRetry: () => void;
};

type Drag = { kind: "field"; key: string } | { kind: "section"; id: string } | null;

/** The studio, drawn from a layout that the caller holds. */
export function FieldStudioView({
  entities,
  entity,
  layout,
  loading,
  readError,
  busy,
  notice,
  marks = [],
  handlers,
}: {
  entities: readonly StudioEntity[];
  entity: EntitySlug;
  /** null: no layout to show yet. */
  layout: StudioLayout | null;
  loading: boolean;
  readError: string | null;
  busy: boolean;
  /** A refusal that came after its dialog closed, at the top of the card. */
  notice: string | null;
  /** The saves of the list: order, Restore, and retire or delete. Each has a mark at the foot. */
  marks?: SaveMarkProps["action"][];
  handlers: StudioHandlers;
}) {
  const [drag, setDrag] = useState<Drag>(null);

  const dropField = (section: string | null, index: number) => {
    if (drag?.kind !== "field" || !layout) return;
    const next = moveField(layout, drag.key, { section, index });
    setDrag(null);
    if (next !== layout) handlers.onMove(next);
  };
  const dropSection = (index: number) => {
    if (drag?.kind !== "section" || !layout) return;
    const next = moveSection(layout, drag.id, index);
    setDrag(null);
    if (next !== layout) handlers.onMove(next);
  };

  const sectioned = (layout?.groups.length ?? 0) > 1;

  return (
    <section className="rounded-xl border border-border bg-card/40" aria-label={STUDIO_TITLE}>
      <header className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
        <div className="min-w-0 flex-1 basis-64">
          <h2 className="text-sm font-semibold text-foreground">{STUDIO_TITLE}</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">{STUDIO_NOTE}</p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          icon="FolderPlus"
          disabled={busy || !layout}
          onClick={handlers.onNewSection}
        >
          New section
        </Button>
        <Button
          variant="secondary"
          size="sm"
          icon="Plus"
          disabled={busy || !layout}
          onClick={() => handlers.onNewField(null)}
        >
          New field
        </Button>
      </header>

      {/* A write that runs belongs to the tab on screen, so the tabs wait
          for it (review P2). The fieldset disables each tab button. */}
      <fieldset
        disabled={busy}
        aria-busy={busy || undefined}
        className="m-0 min-w-0 border-0 border-b border-border px-4 py-2"
      >
        <Tabs
          chrome="inline"
          tabs={entities.map((e) => ({ id: e.slug, label: e.label }))}
          activeTab={entity}
          onTabChange={(id) => handlers.onEntity(id as EntitySlug)}
        />
      </fieldset>

      {notice ? (
        <p role="alert" className="border-b border-border px-4 py-2 text-xs text-destructive">
          {notice}
        </p>
      ) : null}

      {!layout ? (
        loading ? (
          <SkeletonRows count={5} className="p-4" />
        ) : (
          <div className="flex flex-wrap items-center gap-2 px-4 py-4 text-xs text-muted-foreground">
            <span>The fields could not be read{readError ? `: ${readError}` : "."}</span>
            <Button variant="secondary" size="sm" icon="RefreshCw" onClick={handlers.onRetry}>
              Try again
            </Button>
          </div>
        )
      ) : (
        <div className="divide-y divide-border/60">
          {layout.groups.map((group, groupIndex) => {
            const section = group.section;
            const sectionId = section?.id ?? null;
            const sectionIndex = groupIndex - 1;
            return (
              <div key={sectionId ?? "none"} aria-label={section?.label ?? NO_SECTION_LABEL}>
                {section || sectioned ? (
                  <div
                    onDragOver={(e) => {
                      if (drag?.kind === "field" || (drag?.kind === "section" && section)) {
                        e.preventDefault();
                      }
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      if (drag?.kind === "section" && section) dropSection(sectionIndex);
                      else dropField(sectionId, 0);
                    }}
                    className="flex flex-wrap items-center gap-2 bg-muted/30 px-4 py-2"
                  >
                    {section ? (
                      <span
                        draggable={!busy}
                        onDragStart={(e) => {
                          e.dataTransfer.setData("text/plain", section.id);
                          e.dataTransfer.effectAllowed = "move";
                          setDrag({ kind: "section", id: section.id });
                        }}
                        onDragEnd={() => setDrag(null)}
                        className="cursor-grab text-muted-foreground hover:text-foreground"
                        title="Drag to move the section"
                      >
                        <Icon name="GripVertical" className="h-4 w-4" />
                      </span>
                    ) : null}
                    <h3 className="min-w-0 flex-1 truncate text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      {section?.label ?? NO_SECTION_LABEL}
                    </h3>
                    <span className="text-[10px] text-muted-foreground">{group.fields.length}</span>
                    {section ? (
                      <>
                        <MoveButtons
                          label={section.label}
                          busy={busy}
                          up={stepSection(layout, section.id, -1)}
                          down={stepSection(layout, section.id, 1)}
                          now={layout}
                          onMove={handlers.onMove}
                        />
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          icon="Plus"
                          aria-label={`Add a field to ${section.label}`}
                          disabled={busy}
                          onClick={() => handlers.onNewField(section.id)}
                        />
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          icon="Pencil"
                          aria-label={`Rename ${section.label}`}
                          disabled={busy}
                          onClick={() => handlers.onRenameSection(section)}
                        />
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          icon="Trash2"
                          aria-label={`Delete ${section.label}`}
                          disabled={busy}
                          onClick={() =>
                            handlers.onDeleteSection(section, sectionFieldCount(layout, section.id))
                          }
                        />
                      </>
                    ) : null}
                  </div>
                ) : null}
                <ul
                  onDragOver={(e) => {
                    if (drag?.kind === "field") e.preventDefault();
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    dropField(sectionId, group.fields.length);
                  }}
                >
                  {group.fields.map((def, index) => (
                    <FieldRow
                      key={def.key}
                      def={def}
                      busy={busy}
                      onDragStart={() => setDrag({ kind: "field", key: def.key })}
                      onDragEnd={() => setDrag(null)}
                      canDrop={drag?.kind === "field"}
                      onDrop={() => dropField(sectionId, index)}
                      onEdit={() => handlers.onEdit(def)}
                      moves={
                        <MoveButtons
                          label={def.label}
                          busy={busy}
                          up={stepField(layout, def.key, -1)}
                          down={stepField(layout, def.key, 1)}
                          now={layout}
                          onMove={handlers.onMove}
                        />
                      }
                    />
                  ))}
                  {group.fields.length === 0 ? (
                    <li className="px-4 py-3 text-[11px] text-muted-foreground">{EMPTY_GROUP}</li>
                  ) : null}
                </ul>
              </div>
            );
          })}
          {layout.retired.length > 0 ? (
            <div aria-label={RETIRED_LABEL}>
              <div className="bg-muted/30 px-4 py-2">
                <h3 className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                  {RETIRED_LABEL}
                </h3>
              </div>
              <ul>
                {layout.retired.map((def) => (
                  <li key={def.key} className="flex flex-wrap items-center gap-2 px-4 py-2">
                    <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground line-through">
                      {def.label}
                    </span>
                    <Badge size="xs">{typeLabel(def.type)}</Badge>
                    <Badge size="xs" icon="Archive">
                      Retired
                    </Badge>
                    <Button
                      variant="secondary"
                      size="sm"
                      icon="RotateCcw"
                      aria-label={`Restore ${def.label}`}
                      disabled={busy}
                      onClick={() => handlers.onRestore(def)}
                    >
                      Restore
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
      {marks.map((action, i) => (
        <MarkLine key={i} action={action} at="list" />
      ))}
    </section>
  );
}

/**
 * "Move up" and "Move down" of a field or a section (review P2). Each one
 * sends the same full order that a drag sends. At an end, its button is off.
 */
function MoveButtons({
  label,
  busy,
  up,
  down,
  now,
  onMove,
}: {
  label: string;
  busy: boolean;
  /** The layout after the move, or `now` when the move does nothing. */
  up: StudioLayout;
  down: StudioLayout;
  now: StudioLayout;
  onMove: (next: StudioLayout) => void;
}) {
  return (
    <>
      <Button
        size="icon-sm"
        variant="ghost"
        icon="ChevronUp"
        aria-label={`Move ${label} up`}
        disabled={busy || up === now}
        onClick={() => onMove(up)}
      />
      <Button
        size="icon-sm"
        variant="ghost"
        icon="ChevronDown"
        aria-label={`Move ${label} down`}
        disabled={busy || down === now}
        onClick={() => onMove(down)}
      />
    </>
  );
}

/** One field of the list: its handle, label, type, flags, moves and the Edit button. */
function FieldRow({
  def,
  busy,
  canDrop,
  onDragStart,
  onDragEnd,
  onDrop,
  onEdit,
  moves,
}: {
  def: FieldDef;
  busy: boolean;
  /** The "Move up" and "Move down" buttons. */
  moves: React.ReactNode;
  canDrop: boolean;
  onDragStart: () => void;
  onDragEnd: () => void;
  onDrop: () => void;
  onEdit: () => void;
}) {
  return (
    <li
      onDragOver={(e) => {
        if (canDrop) e.preventDefault();
      }}
      onDrop={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onDrop();
      }}
      className="flex flex-wrap items-center gap-2 px-4 py-2"
    >
      <span
        draggable={!busy}
        onDragStart={(e) => {
          e.dataTransfer.setData("text/plain", def.key);
          e.dataTransfer.effectAllowed = "move";
          onDragStart();
        }}
        onDragEnd={onDragEnd}
        className="cursor-grab text-muted-foreground hover:text-foreground"
        title="Drag to move the field"
      >
        <Icon name="GripVertical" className="h-4 w-4" />
      </span>
      <span
        className={`min-w-0 flex-1 truncate text-xs font-medium ${
          def.visible ? "text-foreground" : "text-muted-foreground"
        }`}
      >
        {def.label}
      </span>
      <Badge size="xs">{typeLabel(def.type)}</Badge>
      {def.is_system ? (
        <Badge size="xs" icon="Lock" title="A fixed part of each record">
          System
        </Badge>
      ) : null}
      {def.required ? (
        <Badge size="xs" tone="primary">
          Required
        </Badge>
      ) : null}
      {!def.visible ? (
        <Badge size="xs" tone="warning" icon="EyeOff">
          Hidden
        </Badge>
      ) : null}
      {moves}
      <Button
        size="icon-sm"
        variant="ghost"
        icon="Pencil"
        aria-label={`Edit ${def.label}`}
        disabled={busy}
        onClick={onEdit}
      />
    </li>
  );
}

type Confirm =
  // `back` is the field dialog that closed to make room (CRM-U17a).
  | { kind: "retire"; def: FieldDef; back: FieldForm | null; draft: FieldDraft | null }
  | { kind: "delete-section"; section: FieldSection; count: number }
  | null;

type MarkKind = "order" | "restore" | "remove";

export const REMOVE_FIELD_FAILED = "That was not removed. Try again.";

/** The studio with its read and its writes. */
export default function FieldStudio({ entities }: { entities: readonly StudioEntity[] }) {
  const [entity, setEntity] = useState<EntitySlug>(entities[0]?.slug ?? "leads");
  const { layout, error, loading, refresh } = useFieldLayout(entity);

  // The server's answer is the truth. The local order exists only between a
  // drop and the re-read that it starts, as in the stage grid. Set during
  // render, so no frame shows the old order after a new read.
  const [served, setServed] = useState<FieldLayout | null>(layout);
  const [shown, setShown] = useState<StudioLayout | null>(layout ? studioLayout(layout) : null);
  if (served !== layout) {
    setServed(layout);
    setShown(layout ? studioLayout(layout) : null);
  }

  const [fieldForm, setFieldForm] = useState<FieldForm | null>(null);
  // The edits of the open field dialog (CRM-U17a). A retire confirm closes the
  // dialog, and a Cancel opens it again on this draft.
  const draftRef = useRef<FieldDraft | null>(null);
  const [restored, setRestored] = useState<FieldDraft | null>(null);
  const keepDraft = useCallback((draft: FieldDraft) => {
    draftRef.current = draft;
  }, []);
  /** A dialog that opens fresh starts from the stored field. */
  function openForm(next: FieldForm) {
    draftRef.current = null;
    setRestored(null);
    setFieldForm(next);
  }
  const [sectionForm, setSectionForm] = useState<SectionForm | null>(null);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [writes, setWrites] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const undoStack = useUndo();
  const orderSave = useAction();
  const restoreSave = useAction();
  const removeSave = useAction();
  // Off while a write runs (its Undo and Ctrl+Z too), and while a mark holds "Saving…".
  const busy = [orderSave, restoreSave, removeSave].some((a) => writeBusy(writes > 0, a.phase));
  // The tab of the last act of each mark. A mark of one tab never shows on another.
  const [markAt, setMarkAt] = useState<Partial<Record<MarkKind, EntitySlug>>>({});

  /** After each write: the layout, and the field definitions that the records read. */
  const reread = () => {
    refresh();
    invalidate(`crm:fields:${entity}`);
  };

  /** A write from the list, its Undo or its redo. The controls are off while it runs. */
  const listWrite: CardWrite = async (work) => {
    setWrites((n) => n + 1);
    try {
      await work();
    } finally {
      setWrites((n) => n - 1);
      reread();
    }
  };

  /** Run one act of the list, with its mark on this tab. */
  function save(kind: MarkKind, spec: ActionSpec<void>): void {
    const action = { order: orderSave, restore: restoreSave, remove: removeSave }[kind];
    setNotice(null);
    setMarkAt((was) => ({ ...was, [kind]: entity }));
    void action.run(spec);
  }

  /** A retire or a section delete: no Undo, and the mark shows the result. */
  const remove = (act: () => Promise<unknown>) =>
    save("remove", { write: () => listWrite(act), failure: REMOVE_FIELD_FAILED });

  /** A write from a dialog. A refusal goes back to the dialog, beside its control. */
  async function write(act: () => Promise<unknown>): Promise<void> {
    setNotice(null);
    try {
      await act();
    } finally {
      reread();
    }
  }

  const handlers: StudioHandlers = {
    onEntity: (next) => {
      if (busy) return;
      setNotice(null);
      // Undo never rewrites the fields of a tab that is off the screen.
      if (next !== entity) undoStack.clear();
      setEntity(next);
    },
    onNewField: (section) => openForm({ mode: "create", section }),
    onEdit: (def) => openForm({ mode: "edit", def }),
    onRestore: (def) => {
      if (busy) return;
      const change = (to: typeof restoredLayout) => setShown((was) => (was ? to(was, def.key) : was));
      save(
        "restore",
        fieldRestoreSpec({
          api: { restore: () => restoreField(entity, def.key), retire: () => retireField(entity, def.key) },
          write: listWrite,
          def,
          onRestored: () => change(restoredLayout),
          onRetired: () => change(retiredLayout),
        }),
      );
    },
    onNewSection: () => setSectionForm({ mode: "create" }),
    onRenameSection: (section) => setSectionForm({ mode: "rename", section }),
    onDeleteSection: (section, count) => setConfirm({ kind: "delete-section", section, count }),
    onMove: (next) => {
      if (busy || !shown) return;
      const before = shown;
      save(
        "order",
        fieldOrderSpec({
          api: { read: () => readFieldLayout(entity), put: (body) => putFieldLayout(entity, body) },
          write: listWrite,
          before: layoutBody(before),
          after: layoutBody(next),
          current: (read) => layoutBody(studioLayout(read)),
          // The answer of the write is the stored order, so a failed re-read
          // leaves no old order for the next Undo.
          onLayout: (stored) => setShown(studioLayout(stored)),
          optimistic: { apply: () => setShown(next), rollback: () => setShown(before) },
        }),
      );
    },
    onRetry: refresh,
  };

  return (
    <>
      <FieldStudioView
        entities={entities}
        entity={entity}
        layout={shown}
        loading={loading}
        readError={error}
        busy={busy}
        notice={notice}
        marks={(["order", "restore", "remove"] as const).map((kind) =>
          markAt[kind] === entity
            ? { order: orderSave, restore: restoreSave, remove: removeSave }[kind]
            : IDLE_ACTION,
        )}
        handlers={handlers}
      />
      <FieldStudioFieldDialog
        form={fieldForm}
        sections={layout?.sections ?? []}
        onClose={() => setFieldForm(null)}
        onSave={(form, body) =>
          write(() =>
            form.mode === "create"
              ? createField(entity, body)
              : patchField(entity, form.def.key, body),
          )
        }
        startDraft={restored}
        onDraft={keepDraft}
        onRetire={(def) => {
          // The field dialog closes first. No dialog opens over another one.
          // Its unsaved edits wait in the confirm, for a Cancel.
          setConfirm({ kind: "retire", def, back: fieldForm, draft: draftRef.current });
          setFieldForm(null);
        }}
        readOptions={(key) => readFieldOptions(entity, key)}
        onLateError={setNotice}
      />
      <FieldStudioSectionDialog
        form={sectionForm}
        onClose={() => setSectionForm(null)}
        onSave={(form, label) =>
          write(() =>
            form.mode === "create"
              ? createSection(entity, label)
              : renameSection(entity, form.section.id, label),
          )
        }
      />
      <ConfirmDialog
        open={confirm?.kind === "retire"}
        title="Retire this field?"
        subject={confirm?.kind === "retire" ? confirm.def.label : null}
        body={RETIRE_BODY}
        confirmLabel="Retire"
        icon="Archive"
        busy={busy}
        onCancel={() => {
          // Back to the field dialog, with the edits that were typed.
          if (confirm?.kind === "retire") {
            setRestored(confirm.draft);
            setFieldForm(confirm.back);
          }
          setConfirm(null);
        }}
        onConfirm={() => {
          if (confirm?.kind !== "retire") return;
          const def = confirm.def;
          setConfirm(null);
          setFieldForm(null);
          remove(() => retireField(entity, def.key));
        }}
      />
      <ConfirmDialog
        open={confirm?.kind === "delete-section"}
        title="Delete this section?"
        subject={confirm?.kind === "delete-section" ? confirm.section.label : null}
        body={sectionDeleteBody(confirm?.kind === "delete-section" ? confirm.count : 0)}
        confirmLabel="Delete section"
        busy={busy}
        onCancel={() => setConfirm(null)}
        onConfirm={() => {
          if (confirm?.kind !== "delete-section") return;
          const section = confirm.section;
          setConfirm(null);
          remove(() => deleteSection(entity, section.id));
        }}
      />
    </>
  );
}
