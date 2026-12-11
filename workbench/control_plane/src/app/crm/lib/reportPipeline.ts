// ── One pipeline on the Reports tab (CRM-M3f, task 2046) ───────────────────
//
// The forecast, the funnel and win/loss can read one deal pipeline. The member
// picks it at the top of the tab. "All pipelines" is the first choice and the
// default. The choice lives in the link (`?pipeline=`), so a reload or a shared
// link keeps it. The server does every sum, and this file draws no number.
//
// Pure, so the rules have tests without a browser.

import type { DealPipeline, LeadPipelineReport, LeadPipelineRow } from "./types";
import { orderedPipelines, showPicker } from "./pipelines";

/** The value of "All pipelines" in the picker. */
export const ALL_PIPELINES = "";

/** The words of the first choice. */
export const ALL_PIPELINES_LABEL = "All pipelines";

/**
 * The pipeline the three reports read, or null for every pipeline.
 *
 * Null with fewer than two pipelines, and for an id that no pipeline holds: a
 * stale link must not send a request that the server answers with a 404 and
 * blanks the tab.
 */
export function reportPipelineId(
  pipelines: readonly DealPipeline[] | null | undefined,
  urlId: string | null | undefined,
): string | null {
  if (!showPicker(pipelines) || !pipelines || !urlId) return null;
  return pipelines.some((p) => p.id === urlId) ? urlId : null;
}

/** The choices of the picker: "All pipelines", then each pipeline in order. */
export function reportPipelineOptions(
  pipelines: readonly DealPipeline[],
): { value: string; label: string }[] {
  return [
    { value: ALL_PIPELINES, label: ALL_PIPELINES_LABEL },
    ...orderedPipelines(pipelines).map((p) => ({ value: p.id, label: p.name })),
  ];
}

/** What the owner leaderboard and the digest read, said once a pipeline is chosen. */
export const OWNERS_NOTE = "The weekly digest and the owner list read every pipeline.";

/**
 * The lead pipelines to list: only when the org has at least one real lead
 * pipeline. An org with none sees nothing, as before.
 */
export function leadPipelineRows(report: LeadPipelineReport | null | undefined): LeadPipelineRow[] {
  const rows = report?.pipelines ?? [];
  return rows.some((r) => r.id !== null) ? rows : [];
}

/** "12 leads · 3 converted (25%)". */
export function leadPipelineLine(row: LeadPipelineRow): string {
  const pct = Number.isInteger(row.percent) ? String(row.percent) : row.percent.toFixed(1);
  return `${row.leads} ${row.leads === 1 ? "lead" : "leads"} · ${row.converted} converted (${pct}%)`;
}
