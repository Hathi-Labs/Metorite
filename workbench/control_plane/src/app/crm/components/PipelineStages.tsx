"use client";

/**
 * The Deal stages card of a Native CRM with two or more pipelines (CRM-M3c,
 * task 2042), for an admin of an org on `CRM_STAGE_EDIT_ORGS`. Each other case
 * keeps `StageList` or the read-only `PipelineSections`.
 *
 * The picker chooses the pipeline. The rows are its columns, in the order of
 * `orderLanes` with the pipeline's own places, so the list is its board. An
 * add, a removal, a move, a win chance and a warning change this pipeline
 * only. The name, the type and the colour of a stage belong to the whole CRM,
 * so this card does not edit them.
 *
 * A move and a removal save through `useAction`, and the `SaveMark` under the
 * list shows a refusal in words. The gateway refuses the removal of a stage
 * that holds deals, with the count, so no deal ever moves from here.
 */

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";
import { useAction } from "@/lib/useAction";
import { useId, useState } from "react";
import * as api from "../lib/api";
import { TRY_AGAIN } from "../lib/api";
import { orderedPipelines } from "../lib/pipelines";
import { settingsWrite, writeBusy } from "../lib/pipelineSaves";
import type { SettingsWrite } from "../lib/saveUndo";
import {
  canTryAgain,
  NEW_STAGE_OPTION,
  pipelineOrderSpec,
  pipelineRows,
  stageAddBody,
  stageChoices,
  stageRemovalSpec,
  stageValuesError,
  stageValuesPatch,
  type StageDraft,
} from "../lib/pipelineStages";
import { CLAMPED_PROBABILITY, orderAfterDrop } from "../lib/settings";
import type { DealPipeline, Status, StatusType } from "../lib/types";
import MarkLine from "./MarkLine";
import { DwellField, Field, FormError, pinnedReason, StageRow, TYPE_HELP, typeOptions } from "./PipelineSettings";
import { STATE_ROW } from "./SettingsCards";

export default function PipelineStages({
  pipelines,
  pipelineId = null,
  statuses,
  saving,
  action,
}: {
  pipelines: DealPipeline[];
  /** The pipeline of the Deals board. The card opens on it. */
  pipelineId?: string | null;
  statuses: Status[];
  saving: boolean;
  /** "New pipeline", at the right end of the header. */
  action?: React.ReactNode;
}) {
  const [picked, setPicked] = useState<string | null>(pipelineId);
  const pipeline =
    pipelines.find((p) => p.id === picked) ??
    pipelines.find((p) => p.is_default) ??
    orderedPipelines(pipelines)[0];
  return (
    <section className="rounded-xl border border-border bg-card/40" aria-label="Deal stages">
      <header className="space-y-3 border-b border-border px-4 py-3">
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h2 className="text-sm font-semibold text-foreground">Deal stages</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              These are the columns of the {pipeline.name} board, left to right. A change here
              changes this pipeline only.
            </p>
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </div>
        <SelectButton
          label="Pipeline"
          prefix="Pipeline:"
          value={pipeline.id}
          options={orderedPipelines(pipelines).map((p) => ({ value: p.id, label: p.name }))}
          defaultValue={pipeline.id}
          onChange={setPicked}
          widthClass="w-64 max-w-full"
        />
      </header>
      {/* A key: another pipeline starts with no open dialog and no mark. */}
      <StagesOf key={pipeline.id} pipeline={pipeline} statuses={statuses} saving={saving} />
    </section>
  );
}

/** The rows of one pipeline, "Add stage", and the dialogs. */
function StagesOf({
  pipeline,
  statuses,
  saving,
}: {
  pipeline: DealPipeline;
  statuses: Status[];
  saving: boolean;
}) {
  const [served, setServed] = useState(pipeline);
  // The order that the list wrote, until the re-read brings the server's.
  const [moved, setMoved] = useState<string[] | null>(null);
  const [dragging, setDragging] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  if (served !== pipeline) {
    setServed(pipeline);
    setMoved(null);
  }
  const save = useAction();
  // False after a refusal that a second try meets again, such as a held stage.
  const [again, setAgain] = useState(true);
  const write: SettingsWrite = async (work) => {
    try {
      await settingsWrite(work);
    } catch (err) {
      setAgain(canTryAgain(err));
      throw err;
    }
  };
  const busy = writeBusy(saving, save.phase);
  const rows = pipelineRows(pipeline, statuses, moved);
  const edited = rows.find((row) => row.id === editing) ?? null;
  const doomed = rows.find((row) => row.id === removing) ?? null;

  function move(from: number, to: number) {
    if (busy) return;
    const ids = orderAfterDrop(rows, from, to);
    if (!ids) return;
    void save.run(
      pipelineOrderSpec({
        api,
        write,
        pipeline,
        after: ids,
        optimistic: { apply: () => setMoved(ids), rollback: () => setMoved(null) },
      }),
    );
  }

  return (
    <>
      <ul data-guide="crm.stage-list">
        {rows.map((row, index) => (
          <li
            key={row.id}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              const from = dragging;
              setDragging(null);
              if (from !== null) move(from, index);
            }}
            // The move with the keyboard (M6): Alt and an arrow, from a button
            // of the row. The arrow buttons of the row do the same.
            aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown"
            onKeyDown={(e) => {
              if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
              e.preventDefault();
              const to = index + (e.key === "ArrowUp" ? -1 : 1);
              if (to >= 0 && to < rows.length) move(index, to);
            }}
            className="border-b border-border/60 last:border-b-0"
          >
            <StageRow
              mode="native"
              status={row}
              index={index}
              count={rows.length}
              saving={busy}
              notInPipeline={false}
              onMove={(to) => move(index, to)}
              onDragStart={(e) => {
                e.dataTransfer.setData("text/plain", row.id);
                e.dataTransfer.effectAllowed = "move";
                setDragging(index);
              }}
              onDragEnd={() => setDragging(null)}
              onEdit={() => setEditing(row.id)}
            />
          </li>
        ))}
        {rows.length === 0 && <li className={STATE_ROW}>No stages yet. Add the first one.</li>}
      </ul>
      <div className="border-t border-border px-4 py-3">
        <Button
          variant="secondary"
          size="sm"
          icon="Plus"
          data-guide="crm.add-stage"
          disabled={busy}
          onClick={() => setAdding(true)}
        >
          Add stage
        </Button>
      </div>
      <MarkLine action={again ? save : { ...save, retry: null }} at="list" />
      <Modal
        open={adding}
        onClose={saving ? () => undefined : () => setAdding(false)}
        title={`Add a stage to ${pipeline.name}`}
        size="md"
        className="max-h-[85vh]"
      >
        {adding && (
          <StageForm
            pipeline={pipeline}
            statuses={statuses}
            stage={null}
            saving={saving}
            onSave={(draft) => api.addPipelineStage(pipeline.id, stageAddBody(draft, statuses))}
            onClose={() => setAdding(false)}
          />
        )}
      </Modal>
      <Modal
        open={edited !== null}
        onClose={saving ? () => undefined : () => setEditing(null)}
        title={edited?.name}
        size="md"
        className="max-h-[85vh]"
      >
        {edited && (
          <StageForm
            key={edited.id}
            pipeline={pipeline}
            statuses={statuses}
            stage={edited}
            saving={saving}
            onSave={(draft) => {
              const patch = stageValuesPatch(edited, draft);
              return Object.keys(patch).length === 0
                ? null
                : api.setPipelineStageValues(pipeline.id, edited.id, patch);
            }}
            onRemove={() => {
              setEditing(null);
              setRemoving(edited.id);
            }}
            onClose={() => setEditing(null)}
          />
        )}
      </Modal>
      <ConfirmDialog
        open={doomed !== null}
        title={`Remove “${doomed?.name ?? ""}” from ${pipeline.name}?`}
        body="The stage leaves this pipeline. It stays in the CRM and in each other pipeline. You can undo this."
        confirmLabel="Remove"
        busy={busy}
        onCancel={() => {
          setEditing(removing);
          setRemoving(null);
        }}
        onConfirm={() => {
          const id = removing;
          setRemoving(null);
          if (!id) return;
          void save.run(stageRemovalSpec({ api, write, pipeline, stageId: id }));
        }}
      />
    </>
  );
}

/** The dialog of "Add stage" (no `stage`), and of Edit. */
function StageForm({
  pipeline,
  statuses,
  stage,
  saving,
  onSave,
  onRemove,
  onClose,
}: {
  pipeline: DealPipeline;
  statuses: Status[];
  stage: Status | null;
  saving: boolean;
  /** The request, or null when nothing changed. */
  onSave: (draft: StageDraft) => Promise<unknown> | null;
  onRemove?: () => void;
  onClose: () => void;
}) {
  const id = useId();
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<StageDraft>({
    pick: stage ? stage.id : NEW_STAGE_OPTION,
    name: "",
    type: stage?.type ?? "open",
    probability: stage?.probability ?? 0,
    max_dwell_days: stage?.max_dwell_days ?? null,
  });
  const choices = stageChoices(pipeline, statuses);
  const fresh = !stage && draft.pick === NEW_STAGE_OPTION;
  const pinned = CLAMPED_PROBABILITY[draft.type];

  async function submit() {
    const wrong = stageValuesError(draft, fresh);
    setError(wrong);
    if (wrong) return;
    const request = onSave(draft);
    if (!request) return onClose();
    try {
      await settingsWrite(() => request);
      onClose();
    } catch (err) {
      setError(failureWords(err, TRY_AGAIN));
    }
  }

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {stage && (
          <p className="text-xs text-muted-foreground">
            These values are for {pipeline.name} only. The name, the type and the colour of a stage
            are the same in each pipeline.
          </p>
        )}
        {!stage && choices.length > 0 && (
          <Field label="Stage" htmlFor={`${id}-pick`}>
            <SelectButton
              id={`${id}-pick`}
              label="Stage"
              value={draft.pick}
              options={[{ value: NEW_STAGE_OPTION, label: "A new stage" }, ...choices]}
              defaultValue={NEW_STAGE_OPTION}
              onChange={(pick) => {
                // A stage of the CRM brings its own type and values.
                const known = statuses.find((s) => s.id === pick);
                setDraft({
                  ...draft,
                  pick,
                  type: known?.type ?? "open",
                  probability: known?.probability ?? 0,
                  max_dwell_days: known?.max_dwell_days ?? null,
                });
              }}
              widthClass="w-full sm:w-72"
            />
          </Field>
        )}
        {fresh && (
          <>
            <Field label="Name" htmlFor={`${id}-name`}>
              <Input
                id={`${id}-name`}
                inputSize="sm"
                autoFocus
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              />
            </Field>
            <Field label="Type" htmlFor={`${id}-type`} help={TYPE_HELP.deal[draft.type]}>
              <SelectButton
                id={`${id}-type`}
                label="Type"
                value={draft.type}
                options={typeOptions("deal", draft.type)}
                defaultValue={draft.type}
                onChange={(type) =>
                  setDraft({
                    ...draft,
                    type: type as StatusType,
                    probability: CLAMPED_PROBABILITY[type as StatusType] ?? draft.probability,
                  })
                }
                widthClass="w-full sm:w-56"
              />
            </Field>
          </>
        )}
        <Field label="Win chance" htmlFor={`${id}-chance`} help={pinnedReason(draft.type)}>
          <span data-guide="crm.win-chance" className="flex items-center gap-1 text-xs text-muted-foreground">
            <Input
              id={`${id}-chance`}
              inputSize="sm"
              type="number"
              min={0}
              max={100}
              value={pinned ?? draft.probability}
              disabled={pinned !== undefined}
              onChange={(e) => setDraft({ ...draft, probability: Number(e.target.value) })}
              className="w-20"
            />
            %
          </span>
        </Field>
        <DwellField
          id={`${id}-dwell`}
          days={draft.max_dwell_days}
          onChange={(days) => setDraft({ ...draft, max_dwell_days: days })}
        />
      </div>
      <FormError text={error} />
      <div className="flex flex-wrap items-center gap-2 border-t border-border px-4 py-3">
        {onRemove && (
          <Button type="button" variant="ghost" size="sm" icon="Trash2" disabled={saving} onClick={onRemove}>
            Remove from this pipeline
          </Button>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Button type="button" variant="secondary" size="sm" disabled={saving} onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" loading={saving}>
            {stage ? "Save" : "Add stage"}
          </Button>
        </div>
      </div>
    </form>
  );
}
