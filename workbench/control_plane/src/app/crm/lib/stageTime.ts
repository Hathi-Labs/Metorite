// ── The time in a stage (CRX 5b, task 6112) ───────────────────────────────
//
// `GET /crm/aggregate/stage-dwell` with `entity`, behind `CRM_STAGE_TIME_ORGS`.
// ⚠️ The route owns each number. This file holds the choices and the words.

import { dwellLabel } from "./format";
import type { DealPipeline } from "./types";

export type StageTimeStage = {
  status_id: string;
  name: string;
  type: string;
  max_dwell_days: number | null;
  samples: number;
  /** Null under 5 recorded visits. */
  median_days: number | null;
};

export type StageTimeBody = { stages: StageTimeStage[]; reason: string | null };

export type StageTimeQuery = { entity: "deals" | "leads"; pipeline: string | null };

/** "9 days" from a number of days. */
export function medianLabel(days: number): string {
  return dwellLabel(days * 86_400) ?? "";
}

/** The one wording of a time that is past the warning days. */
export function longerThanLimit(days: number): string {
  return `Longer than the ${days}-day limit`;
}

const DEALS = "deals";
const LEADS = "leads";
const IN = "lead:";

/** The choices of the card. One lead list needs no choice of pipeline. */
export function stageTimeOptions(leadPipelines: DealPipeline[] | null): { value: string; label: string }[] {
  const some = leadPipelines ?? [];
  return [
    { value: DEALS, label: "Deals" },
    { value: LEADS, label: some.length ? "All leads" : "Leads" },
    ...some.map((p) => ({ value: `${IN}${p.id}`, label: `Leads: ${p.name}` })),
    ...(some.length ? [{ value: `${IN}none`, label: "Leads: no pipeline" }] : []),
  ];
}

/** What to read. The deals follow the pipeline at the top of the Reports tab. */
export function stageTimeQuery(choice: string, dealPipeline: string | null): StageTimeQuery {
  if (choice === DEALS) return { entity: "deals", pipeline: dealPipeline };
  return { entity: "leads", pipeline: choice.startsWith(IN) ? choice.slice(IN.length) : null };
}

/** The stages to draw. A closing stage is no wait, so it shows only with a median. */
export function stagesShown(stages: StageTimeStage[]): StageTimeStage[] {
  return stages.filter((s) => s.median_days !== null || (s.type !== "won" && s.type !== "lost"));
}

/** The words of one stage. A median never shows without the visits that it is over. */
export function stageTimeLine(stage: StageTimeStage): string {
  if (stage.median_days === null) return "Not enough recorded visits yet";
  return `${medianLabel(stage.median_days)} · ${stage.samples} visits`;
}

/** The warning days of a stage in words, or "" for a stage with none. */
export function stageLimit(stage: StageTimeStage): string {
  if (!stage.max_dwell_days) return "";
  return pastLimit(stage) ? longerThanLimit(stage.max_dwell_days) : `Limit ${medianLabel(stage.max_dwell_days)}`;
}

/** True when the median of a stage is past its own warning days. */
export function pastLimit(stage: StageTimeStage): boolean {
  return stage.median_days !== null && Boolean(stage.max_dwell_days) && stage.median_days > stage.max_dwell_days!;
}

/** The width of the bar of each stage, from the longest one. 0 for no median. */
export function stageTimeWidths(stages: StageTimeStage[]): number[] {
  const most = Math.max(0, ...stages.map((s) => s.median_days ?? 0));
  return stages.map((s) => (s.median_days && most ? Math.max(2, Math.round((s.median_days / most) * 100)) : 0));
}
