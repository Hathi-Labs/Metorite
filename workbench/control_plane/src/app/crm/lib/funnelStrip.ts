// ── The conversion strip above a board (CRX 4e, task 6059) ─────────────────
//
// One call of `GET /crm/reports/funnel/v2` (4c). The Leads board reads the lead
// pipeline on show (else the default list) as a chain into the deal pipeline, and the Deals board reads
// the deal pipeline on show. The strip draws the steps and the share that moved
// on between two of them. ⚠️ It computes nothing: each number is the route's.
//
// Pure, so the rules have tests without a browser.

import { DEFAULT_LEAD_LIST } from "./pipelines";
import { funnelRows, medianLine, percentText, DEFAULT_LEADS, type FunnelQuery, type FunnelReportV2, type FunnelStep } from "./funnel";

export type StripEntity = "leads" | "deals";

/** The window of the strip, in days. The strip says so in its note. */
export const STRIP_DAYS = 90;

export type StripCell = {
  key: string;
  label: string;
  reached: number;
  /** The median, in words, or null when the route sent none. */
  median: string | null;
  /** The share that moved on from the cell before, or null on the first cell. */
  gap: { percent: string; words: string } | null;
};

/** The lead pipeline that the Leads strip reads, or null for the default list. */
function ownLeadPipeline(id: string | null | undefined): string | null {
  return id && id !== DEFAULT_LEAD_LIST ? id : null;
}

/** The query of the strip, or null when the board has no pipeline to read. */
export function stripQuery(
  entity: StripEntity,
  dealPipelineId: string | null,
  days: { from: string; to: string },
  owner = "",
  leadPipelineId: string | null = null,
): FunnelQuery | null {
  if (entity === "deals" && !dealPipelineId) return null;
  return {
    pipeline: entity === "leads" ? (ownLeadPipeline(leadPipelineId) ?? DEFAULT_LEADS) : dealPipelineId!,
    chain: entity === "leads",
    from: days.from,
    to: days.to,
    source: "",
    owner,
    recordedOnly: false,
  };
}

/** The key of the cache. The one board and the one window share a read. */
export function stripCacheKey(query: FunnelQuery): string {
  return `crm:funnel-strip:${JSON.stringify(query)}`;
}

function words(step: FunnelStep): string {
  if (step.kind === "deal_created") return "became deals";
  if (step.kind === "won") return "won";
  return "moved on";
}

/**
 * The cells of the strip. A Leads strip ends at "Converted", the step where a
 * lead became a deal. A Deals strip ends at Won.
 */
export function stripCells(report: FunnelReportV2, entity: StripEntity): StripCell[] {
  let rows = funnelRows(report.steps);
  if (entity === "leads") {
    const end = rows.findIndex((s) => s.kind === "deal_created");
    if (end >= 0) rows = rows.slice(0, end + 1);
  }
  return rows.map((s, i) => {
    const pct = i === 0 ? null : percentText(s.percent_of_previous);
    return {
      key: s.key,
      label: s.kind === "deal_created" ? "Converted" : s.label,
      reached: s.reached,
      median: medianLine(s)?.replace("before this step", "to get here") ?? null,
      gap: pct ? { percent: pct, words: words(s) } : null,
    };
  });
}

/**
 * The deal pipeline that the Deals strip reads: the one on screen, else the default,
 * else the first. An org with one pipeline has no id on screen, and still has a strip.
 */
export function stripDealPipeline(
  onScreen: string | null,
  pipelines: readonly { id: string; is_default?: boolean }[] | null | undefined,
): string | null {
  if (onScreen) return onScreen;
  const list = pipelines ?? [];
  return (list.find((p) => p.is_default) ?? list[0])?.id ?? null;
}

/** What the strip counts, in words. The board under it may show more. */
export function stripScope(
  entity: StripEntity,
  owner: string,
  zone: string,
  leadPipelineId: string | null = null,
): string {
  const leads = ownLeadPipeline(leadPipelineId) ? "Leads of this pipeline" : "Leads of the default list";
  const what = entity === "leads" ? leads : "Deals of this pipeline";
  const who = owner ? (owner === "me" ? "owner: me" : `owner: ${owner}`) : "all owners";
  return `${what}, ${who}, last ${STRIP_DAYS} days, a day in ${zone}.`;
}

/** True when the strip has nothing to say: no record entered in the window. */
export function stripEmpty(report: FunnelReportV2): boolean {
  return report.entered === 0;
}
