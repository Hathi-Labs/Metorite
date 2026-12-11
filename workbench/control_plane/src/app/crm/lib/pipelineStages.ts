// ── The stages of one pipeline in CRM settings (CRM-M3c, task 2042) ───────
//
// Pure, so a test with no browser drives each rule. `PipelineStages.tsx` is
// the card. The gateway holds every refusal.

import type { ActionSpec } from "@/lib/useAction";
import { CrmError, TRY_AGAIN } from "./api";
import { orderLanes } from "./board";
import { placesOf, stagesOf } from "./pipelines";
import { ORDER_FAILED, putBack, type SettingsWrite } from "./saveUndo";
import { CLAMPED_PROBABILITY, validateStatusDraft } from "./settings";
import type { DealPipeline, Status, StatusType } from "./types";
import { keepInScope } from "./undoScope";

/** The choice of "Add stage" that makes a new stage. */
export const NEW_STAGE_OPTION = "new";

export type StageDraft = {
  /** The id of a stage of the CRM, or `NEW_STAGE_OPTION`. */
  pick: string;
  name: string;
  type: StatusType;
  probability: number;
  max_dwell_days: number | null;
};

/**
 * The stages of one pipeline in the order of its board, each with the values
 * of THIS pipeline. `moved` is an order that the list wrote a moment ago.
 */
export function pipelineRows(
  pipeline: DealPipeline,
  statuses: readonly Status[],
  moved: readonly string[] | null,
): Status[] {
  const byId = new Map(statuses.map((s) => [s.id, s]));
  const rows = pipeline.stages.map((stage): Status => ({
    // A stage that was made a moment ago is not in `statuses` yet.
    ...(byId.get(stage.id) ?? { color: "", is_default: false, required_fields: [], hidden: false }),
    id: stage.id,
    name: stage.name,
    type: stage.type,
    position: stage.position,
    probability: stage.probability ?? 0,
    max_dwell_days: stage.max_dwell_days ?? null,
  }));
  const ordered = orderLanes(
    rows.map((status) => ({ status, pipeline_position: null })),
    "native",
    placesOf([pipeline], pipeline.id, true),
  ).map((lane) => lane.status);
  if (!moved) return ordered;
  const at = new Map(moved.map((id, index) => [id, index]));
  return ordered.sort((a, b) => (at.get(a.id) ?? moved.length) - (at.get(b.id) ?? moved.length));
}

/** The stages that "Add stage" offers: of the CRM, not hidden, not in the pipeline. */
export function stageChoices(
  pipeline: DealPipeline,
  statuses: readonly Status[],
): { value: string; label: string }[] {
  const inside = new Set(pipeline.stages.map((s) => s.id));
  return statuses
    .filter((s) => !inside.has(s.id) && !s.hidden && !s.source_gone_at)
    .map((s) => ({ value: s.id, label: s.name }));
}

/** The refusal of the draft before any request, or null. */
export function stageValuesError(draft: StageDraft, fresh: boolean): string | null {
  return validateStatusDraft(
    {
      // Only a new stage needs a name here.
      name: fresh ? draft.name : "x",
      type: draft.type,
      probability: CLAMPED_PROBABILITY[draft.type] ?? draft.probability,
      color: "",
      required_fields: [],
      max_dwell_days: draft.max_dwell_days,
    },
    "deal",
  );
}

/**
 * The body of "Add stage". The values of a stage of the CRM go along only
 * when they differ, and a fixed win chance of a won or a lost stage never.
 */
export function stageAddBody(draft: StageDraft, statuses: readonly Status[]): Record<string, unknown> {
  const fresh = draft.pick === NEW_STAGE_OPTION;
  const known = statuses.find((s) => s.id === draft.pick);
  return {
    ...(fresh ? { name: draft.name.trim(), type: draft.type } : { status_id: draft.pick }),
    ...stageValuesPatch(
      { type: draft.type, probability: known?.probability ?? 0, max_dwell_days: known?.max_dwell_days ?? null },
      draft,
    ),
  };
}

/** What changed in the values of a stage of one pipeline. */
export function stageValuesPatch(
  stage: Pick<Status, "type" | "probability" | "max_dwell_days">,
  draft: StageDraft,
): Record<string, number | null> {
  const patch: Record<string, number | null> = {};
  if (CLAMPED_PROBABILITY[stage.type] === undefined && draft.probability !== (stage.probability ?? 0)) {
    patch.probability = draft.probability;
  }
  if (draft.max_dwell_days !== (stage.max_dwell_days ?? null)) patch.max_dwell_days = draft.max_dwell_days;
  return patch;
}

export type PipelineOrderApi = {
  orderPipelineStages: (pipelineId: string, ids: string[], seen?: string[]) => Promise<unknown>;
};

/**
 * A move of a column in one pipeline. The write sends the order that the
 * admin saw, so a change of another admin is refused and not overwritten.
 */
export function pipelineOrderSpec(opts: {
  api: PipelineOrderApi;
  write: SettingsWrite;
  pipeline: DealPipeline;
  after: string[];
  optimistic?: ActionSpec["optimistic"];
}): ActionSpec<void> {
  const { api, write, pipeline, after, optimistic } = opts;
  const seen = stagesOf(pipeline).map((s) => s.id);
  // The Undo sends the order that the move wrote, and the redo the order of
  // before. So neither overwrites the later move of another admin.
  const put = (ids: string[]) =>
    write(() => api.orderPipelineStages(pipeline.id, ids, ids === seen ? after : seen));
  return keepInScope({
    write: () => write(() => api.orderPipelineStages(pipeline.id, after, seen)),
    optimistic,
    undo: putBack(put, seen, after, `moved a stage of ${pipeline.name}`),
    failure: ORDER_FAILED,
  });
}

export type PipelineStageApi = {
  addPipelineStage: (pipelineId: string, body: Record<string, unknown>) => Promise<unknown>;
  removePipelineStage: (pipelineId: string, stageId: string) => Promise<unknown>;
};

/** A removal of a stage. The Undo puts it back at its place, with its values. */
export function stageRemovalSpec(opts: {
  api: PipelineStageApi;
  write: SettingsWrite;
  pipeline: DealPipeline;
  stageId: string;
}): ActionSpec<void> {
  const { api, write, pipeline, stageId } = opts;
  const stage = pipeline.stages.find((s) => s.id === stageId);
  const remove = () => write(() => api.removePipelineStage(pipeline.id, stageId));
  return keepInScope({
    write: remove,
    undo: stage && {
      label: `removed ${stage.name} from ${pipeline.name}`,
      undo: () =>
        write(() =>
          api.addPipelineStage(pipeline.id, {
            status_id: stageId,
            position: stage.position,
            ...(CLAMPED_PROBABILITY[stage.type] === undefined && stage.probability != null
              ? { probability: stage.probability }
              : {}),
            ...(stage.max_dwell_days ? { max_dwell_days: stage.max_dwell_days } : {}),
          }),
        ),
      redo: remove,
    },
    failure: TRY_AGAIN,
  });
}

/**
 * Whether "Try again" can help after this failure. The gateway refuses a 409
 * the same way each time, but for a lock that another write held (`try_again`).
 */
export function canTryAgain(err: unknown): boolean {
  return !(err instanceof CrmError && err.status === 409 && err.code !== "try_again");
}
