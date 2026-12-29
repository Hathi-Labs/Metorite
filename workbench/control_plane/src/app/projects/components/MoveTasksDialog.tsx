"use client";

/**
 * Projects · "Move to project…" — WS-27bl §9.13.4.
 *
 * The card `remap_task_statuses` has referred to since it was written and
 * nobody had built: *"the answer a human gave in the mapping card"*.
 *
 * ## The order on screen IS the argument
 *
 * Destination, then what changes, then what is LOST, then the button. The
 * losses sit above the button and never in a toast afterwards (D-PM-29) —
 * a member who learns what a move cost after agreeing to it was not asked.
 *
 * ## Why every number comes from the server
 *
 * A move crosses two vocabularies, and only the server sees both at once.
 * `previewMove` resolves the status map, the field map, the drops, the tag
 * gaps and the type gap; this component renders that answer and posts back an
 * override. It computes none of it, so what you were shown and what happens
 * are one computation rather than two that drift.
 *
 * ## Two silences
 *
 * A mapping row whose source and destination agree needs no attention, so the
 * card leads with what CHANGES. And a destination that shares the task's
 * status set and root produces no mapping at all — the card then says the move
 * is clean rather than drawing three empty tables.
 */

import { useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { IncludeSubtasksBox } from "@/components/SubtaskCascade";
import { CASCADE_DEFAULTS } from "@/lib/subtaskCascade";

import type { FieldDef } from "../lib/customFields";
import { destinations, nameOf } from "../lib/destinations";
import { readPlan } from "../lib/movePlan";
import { type PickerNode, pathLabel, pickerNodes } from "../lib/pickerTree";
import type { ProjectNode } from "../lib/tree";
import {
  MoveLosses,
  MoveMapping,
  PROMOTE_HINT,
  type PromoteAnswers,
  PromoteFields,
  type PromoteFieldsState,
  useMovePreview,
} from "./PromoteFields";
import { NodeIcon, ProjectPicker } from "./ProjectPicker";

/**
 * S6c — what the promote door answers on top of the destination. The type
 * lives with `PromoteFields` since S6g, which both promote doors draw.
 */
export type { PromoteAnswers };

interface Props {
  /** The tasks to move. Empty or null closes the card. */
  taskIds: readonly string[] | null;
  /** Every node the member can see, for the destination picker. */
  roots: readonly ProjectNode[];
  /** A sentence shown when the selection has no destination (a mixed personal and team pick). */
  unavailable?: string | null;
  onClose: () => void;
  /** Confirmed. The page owns the call, the toast and the refetch. */
  onConfirm: (
    destinationId: string,
    statusMap: Record<string, string>,
    acceptedDrops: string[] | null,
    promote?: PromoteAnswers,
    /**
     * D-PM-38 decision 4 (S5) — take the subtasks along. True when the
     * selection has subtasks and the pre-ticked box is still ticked.
     */
    includeSubtasks?: boolean
  ) => void;
  busy?: boolean;
  /** The server's refusal, rendered IN the card — see H-120's sibling note. */
  error?: string | null;
  /**
   * S6g — the destination the card opens on. The capture door sets it when a
   * `#Project` capture needs its required fields answered first.
   */
  initialDestination?: string | null;
  /**
   * S6c — the promote door. Set by My Tasks, absent on the Projects board.
   * The single-task route picks the lane itself (`remap_one_status`), so the
   * status rows read as a plain mapping here, with no override.
   */
  promote?: {
    /** Who owns the task now, pre-filled so a move never silently unassigns. */
    initialAssignees: string[];
    /** The task's due date, to sharpen the picker's availability warning. */
    due?: string | null;
    /** False for a capture line (PF-3), which already names the person. */
    showAssignees?: boolean;
    /**
     * The definitions a 422 named (`ProjectsApiError.detail.fields`). Drawn
     * as inputs beside the ones the preview asked for, so the member answers
     * the exact field the refusal named rather than reading its name.
     */
    refusedFields?: FieldDef[];
  };
}

export function MoveTasksDialog({
  taskIds,
  roots,
  unavailable = null,
  onClose,
  onConfirm,
  busy,
  error,
  initialDestination,
  promote,
}: Props) {
  const [destination, setDestination] = useState<string | null>(initialDestination ?? null);
  // The list is open until a pick, and again on "Change".
  const [picking, setPicking] = useState(!initialDestination);
  const searchRef = useRef<HTMLInputElement>(null);
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  // S6g — the promote door's answers come up from `PromoteFields`, the one
  // component Clarify draws too.
  const [answers, setAnswers] = useState<PromoteFieldsState | null>(null);
  // D-PM-38 decision 4 — the bulk path's "Include N subtasks", TICKED. The
  // preview reads the plan WITH the subtasks while it is ticked, so their
  // drops and required fields are on the card before the member agrees.
  const [withSubtasks, setWithSubtasks] = useState<boolean>(CASCADE_DEFAULTS.move);

  const ids = taskIds ?? [];
  const promoting = Boolean(promote);
  // The bulk path's preview. The promote path reads its own inside
  // `PromoteFields`, so this one stays idle there (no destination).
  const bulk = useMovePreview(ids, promoting ? null : destination, false, withSubtasks);

  if (!taskIds || ids.length === 0) return null;

  const destRows = destinations(roots);
  // ⚠️ Every array the card reads off the preview is guarded ONCE, in
  // `readPlan`, and `movePlan.test.ts` feeds it the bulk e2e stub.
  const plan = bulk.plan;
  const reading = readPlan(plan);
  const drops = reading?.drops ?? [];
  const requiredMissing = reading?.requiredMissing ?? [];
  const sourceName = nameOf(destRows, plan?.source_project_id ?? null);
  // ⚠️ From the PICKED node first, not the plan's id (owner, 2026-09-19).
  const destName =
    nameOf(destRows, destination) || nameOf(destRows, plan?.destination_project_id ?? null);

  const promoteDrops = answers?.drops ?? null;
  const subtasks = reading?.subtasks ?? { count: 0, hidden: 0, refused: [] };
  const carrying = withSubtasks && subtasks.count + subtasks.hidden > 0;
  // A ticked box over a hidden subtask is a move the gateway refuses (409),
  // and so is one over a subtask D62 refuses (422). The box says why.
  const splitRefused = carrying && (subtasks.hidden > 0 || subtasks.refused.length > 0);
  const canMove = promoting
    ? !!destination && !!answers?.ready && !!answers.destinationProjectId
    : !!plan && !bulk.planning && !splitRefused;
  const loud = promoting ? (promoteDrops?.length ?? 0) > 0 : drops.length > 0;

  return (
    <Modal
      open
      onClose={onClose}
      title={
        promote ? "Move to project" : ids.length === 1 ? "Move task" : `Move ${ids.length} tasks`
      }
      icon="FolderInput"
      size="md"
      initialFocus={picking ? searchRef : undefined}
      description={
        unavailable
          ? unavailable
          : promote
          ? `${PROMOTE_HINT} Statuses and fields are mapped into the project's own vocabulary.`
          : "Statuses and custom fields are mapped into the destination's own vocabulary."
      }
    >
      <div className="space-y-3 p-3 text-xs">
        <div className="space-y-1">
          <span className="text-muted-foreground">Move to</span>
          {/* ⚠️ `ProjectPicker`, inline (owner, 2026-10-10). It replaced a
              `SelectButton` that opened every node of every space as one list.
              It is drawn IN the dialog, not hung from a trigger: a portalled
              list sits outside the Modal's focus trap, and its search box
              then loses the caret. After a pick it folds to the breadcrumb,
              so the mapping below it has the room. */}
          {picking || !destination ? (
            <>
              <ProjectPicker
                roots={roots}
                value={destination}
                inputRef={searchRef}
                // "Change" mounts the list again, and the caret goes with it.
                autoFocus
                label="Move to"
                onPick={(next) => {
                  setPicking(false);
                  // ⚠️ Picking the project already chosen only folds the
                  // list. Resetting the answers here would leave the button
                  // dead: `PromoteFields` is keyed on the destination, so it
                  // does not remount and never reports again.
                  if (next === destination) return;
                  setDestination(next);
                  setOverrides({});
                  setAnswers(null);
                }}
              />
              {destination ? (
                <Button variant="ghost" size="sm" onClick={() => setPicking(false)}>
                  Keep {destName || "the current pick"}
                </Button>
              ) : null}
            </>
          ) : (
            <PickedProject
              picked={pickerNodes(roots).find((n) => n.id === destination) ?? null}
              disabled={busy}
              onChange={() => setPicking(true)}
            />
          )}
        </div>

        {promote ? (
          /* S6g — the one set of promote questions, shared with Clarify. */
          <PromoteFields
            key={destination ?? ""}
            taskIds={ids}
            destinationId={destination}
            roots={roots}
            initialAssignees={promote.initialAssignees}
            due={promote.due ?? null}
            showAssignees={promote.showAssignees ?? true}
            refusedFields={promote.refusedFields}
            busy={busy}
            onChange={setAnswers}
          />
        ) : bulk.planning ? (
          <p className="text-muted-foreground">Working out what would change…</p>
        ) : bulk.planError ? (
          <p className="rounded border border-destructive/40 bg-destructive/10 p-2 text-destructive">
            {bulk.planError}
          </p>
        ) : reading ? (
          <>
            <MoveMapping
              reading={reading}
              sourceName={sourceName}
              destName={destName}
              busy={busy}
              overrides={overrides}
              onOverride={(from, to) => setOverrides((prev) => ({ ...prev, [from]: to }))}
            />
            {/* Migration 192. On the bulk path there is nowhere to type an
                answer, so the card SAYS which fields block the move rather
                than letting the apply teach it by 422. */}
            {requiredMissing.length > 0 ? (
              <p className="rounded border border-destructive/40 bg-destructive/10 p-2 text-destructive">
                {destName || "The destination"} requires {requiredMissing.join(", ")}, which{" "}
                {ids.length === 1 ? "this task does" : "these tasks do"} not carry. Fill
                them in first.
              </p>
            ) : null}
            <MoveLosses reading={reading} />
            <IncludeSubtasksBox
              count={subtasks.count}
              hidden={subtasks.hidden}
              refused={subtasks.refused.map((r) => r.reason)}
              checked={withSubtasks}
              onChange={setWithSubtasks}
              disabled={busy}
            />
          </>
        ) : null}

        {error ? (
          <p
            role="alert"
            className="rounded border border-destructive/40 bg-destructive/10 p-2 text-destructive"
          >
            {error}
          </p>
        ) : null}
      </div>

      <div className="mt-1 flex justify-end gap-2 px-3 pb-3">
        <Button variant="secondary" size="sm" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button
          size="sm"
          icon="FolderInput"
          loading={busy}
          /* A plan is required, not merely a destination: agreeing before the
             card knows what the move costs is agreeing to nothing. On the
             promote door a blank required field holds the button too, and
             `title` says which one. */
          disabled={!canMove}
          title={
            (promoting
              ? answers?.blocked
              : splitRefused
                ? (subtasks.refused[0]?.reason ?? "Some subtasks are hidden from you.")
                : null) || undefined
          }
          variant={loud ? "destructive" : "primary"}
          onClick={() => {
            if (promoting) {
              if (!answers?.ready || !answers.destinationProjectId) return;
              onConfirm(
                answers.destinationProjectId,
                {},
                promoteDrops,
                answers.answers,
                answers.includeSubtasks,
              );
              return;
            }
            if (!plan) return;
            onConfirm(
              plan.destination_project_id,
              overrides,
              drops.length > 0 ? drops.map(([key]) => key) : null,
              undefined,
              carrying,
            );
          }}
        >
          {loud ? "Move and drop" : "Move"}
        </Button>
      </div>
    </Modal>
  );
}

/** The picked destination, folded to its breadcrumb, with a way back to the list. */
function PickedProject({
  picked,
  disabled,
  onChange,
}: {
  picked: PickerNode | null;
  disabled?: boolean;
  onChange: () => void;
}) {
  return (
    <div className="flex items-center gap-2 rounded-md border border-border bg-background/40 px-2.5 py-1.5">
      {picked ? <NodeIcon node={picked} /> : null}
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate font-medium text-foreground">{picked?.name ?? "A project"}</span>
        {picked && picked.path.length > 0 ? (
          <span className="truncate text-[10px] text-muted-foreground">{pathLabel(picked.path)}</span>
        ) : null}
      </span>
      <Button variant="ghost" size="sm" onClick={onChange} disabled={disabled}>
        Change
      </Button>
    </div>
  );
}

export default MoveTasksDialog;
