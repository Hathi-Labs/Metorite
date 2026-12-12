// ── The Funnel screen: its types, its choices and its wording (CRX 4d, task 6059) ──
//
// The route is `GET /crm/reports/funnel/v2` (4c, `routes/crm/funnel.py`). Its
// module docstring owns the rules of each number.
//
// ⚠️ **No figure is worked out here.** Each count, each percent and each median
// comes from the route and is drawn as it is. The one fold below joins the
// "Entered" row to the first stage when the two say the same thing, and it
// moves no number. The two small sums (Lost and Still open) add the `drop`
// of each step and are tested.
//
// Pure, so the rules have tests without a browser.

import type { DealPipeline } from "./types";

export type FunnelPipeline = { id: string | null; name: string; kind: "lead" | "deal" };

export type FunnelReason = { label: string; records: number; attributed: boolean };

export type FunnelDrop = {
  records: number;
  lost: number;
  open: number;
  idle: number;
  estimated: number;
  reasons: FunnelReason[];
};

export type FunnelStep = {
  key: string;
  kind: "entry" | "stage" | "deal_created" | "won";
  label: string;
  half: "lead" | "deal";
  stage_id: string | null;
  reached: number;
  estimated: number;
  percent_of_previous: number | null;
  percent_of_start: number | null;
  median_days: number | null;
  median_samples: number;
  drop: FunnelDrop | null;
};

export type FunnelReportV2 = {
  pipeline: FunnelPipeline;
  feeds: FunnelPipeline | null;
  date_from: string | null;
  date_to: string | null;
  zone: string;
  source_values: string[] | null;
  recorded_only: boolean;
  entered: number;
  won: number;
  estimated: number;
  estimates_left_out: number;
  undated: number;
  deals_elsewhere: number;
  unmatched: { records: number; stages: { name: string; records: number }[] };
  idle_after_days: number;
  steps: FunnelStep[];
  /** CRX 7b: a Mirror CRM only. The day of its first move, `YYYY-MM-DD` in `zone`. */
  moves_from?: string;
};

export type FunnelRecord = {
  id: string;
  kind: "lead" | "deal";
  name: string;
  owner_email: string | null;
  stage: string;
  state: "open" | "lost";
  lost_reason: string | null;
  idle_days: number | null;
  idle: boolean;
  estimated: boolean;
  entered_at: string | null;
  deal_id: string | null;
  deal_name: string | null;
};

export type FunnelDropped = {
  step: string;
  label: string;
  total: number;
  page: number;
  page_size: number;
  rows: FunnelRecord[];
};

/** The inputs of both reads. Empty strings mean "not set". */
export type FunnelQuery = {
  /** A pipeline id, or `leads`. */
  pipeline: string;
  chain: boolean;
  from: string;
  to: string;
  source: string;
  /** An email address, `me` or empty. */
  owner: string;
  recordedOnly: boolean;
};

export const FUNNEL_PAGE_SIZE = 50;

/** The query string of a read. Only a set input goes in. */
export function funnelParams(q: FunnelQuery, extra: Record<string, string | number> = {}): string {
  const p = new URLSearchParams();
  p.set("pipeline", q.pipeline);
  if (q.chain) p.set("chain", "true");
  if (q.from) p.set("from", q.from);
  if (q.to) p.set("to", q.to);
  if (q.source.trim()) p.set("source", q.source.trim());
  if (q.owner) p.set("owner", q.owner);
  if (q.recordedOnly) p.set("recorded_only", "true");
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v));
  return p.toString();
}

// ── The pipeline picker ────────────────────────────────────────────────────

/** The id that the route reads as the default list of leads. */
export const DEFAULT_LEADS = "leads";

export type FunnelChoice = { value: string; label: string; group: string; pipeline: string; chain: boolean;
  /** The deal pipeline that the funnel ends in. Null for leads alone. */
  deal: string | null };

const CHAIN = "chain:";

/** The default deal pipeline: the first one with `is_default`, else the first. */
function defaultDeal(deals: readonly DealPipeline[]): DealPipeline | undefined {
  return deals.find((p) => p.is_default) ?? deals[0];
}

/**
 * The choices of the pipeline picker: each deal pipeline, each lead pipeline,
 * and each lead pipeline chained into the deal pipeline that it feeds. The
 * default list of leads is a lead pipeline too. A choice with no deal pipeline
 * to feed has no chain.
 */
export function funnelChoices(
  deals: readonly DealPipeline[] | null | undefined,
  leads: readonly DealPipeline[] | null | undefined,
): FunnelChoice[] {
  const dealList = deals ?? [];
  const leadList: { id: string; name: string; feeds: string | null | undefined }[] = [
    { id: DEFAULT_LEADS, name: "Leads", feeds: null },
    ...(leads ?? []).map((p) => ({ id: p.id, name: p.name, feeds: p.feeds_pipeline_id })),
  ];
  const out: FunnelChoice[] = [];
  for (const l of leadList) {
    const feed = dealList.find((d) => d.id === l.feeds) ?? defaultDeal(dealList);
    if (feed) {
      out.push({
        value: `${CHAIN}${l.id}`, label: `${l.name} → ${feed.name}`,
        group: "Lead to deal", pipeline: l.id, chain: true, deal: feed.id,
      });
    }
  }
  for (const l of leadList) {
    out.push({ value: l.id, label: l.name, group: "Leads", pipeline: l.id, chain: false, deal: null });
  }
  for (const d of dealList) {
    out.push({ value: d.id, label: d.name, group: "Deals", pipeline: d.id, chain: false, deal: d.id });
  }
  return out;
}

/** The first choice: the chain of the default list when there is one, else the first. */
export function firstChoice(choices: readonly FunnelChoice[]): FunnelChoice | null {
  return choices[0] ?? null;
}

/** A pick in the funnel, and the pipeline of the report that it was made under. */
export type FunnelPick = { value: string; under: string | null };

/**
 * The funnel on show. The pipeline at the top of the Reports tab moves it: to
 * the leads that lead into that pipeline, or to its deals alone when no list of
 * leads does, or when the member looked at deals alone. A pick in the funnel
 * holds until the next pick at the top.
 */
export function shownChoice(
  choices: readonly FunnelChoice[],
  picked: FunnelPick | null,
  pipelineId: string | null,
): FunnelChoice | null {
  const last = choices.find((c) => c.value === picked?.value);
  if (last && picked?.under === pipelineId) return last;
  if (!pipelineId) return firstChoice(choices);
  const into = choices.filter((c) => c.deal === pipelineId);
  const dealsAlone = last !== undefined && last.deal !== null && !last.chain;
  return into.find((c) => c.chain === !dealsAlone) ?? into[0] ?? firstChoice(choices);
}

// ── The date range ─────────────────────────────────────────────────────────

export type RangeKey = "all" | "7" | "30" | "90" | "365";

export const RANGE_OPTIONS: ReadonlyArray<{ value: RangeKey; label: string }> = [
  { value: "all", label: "All time" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last 90 days" },
  { value: "365", label: "Last 12 months" },
];

/**
 * CRX 7b: the range that the screen opens at. A Mirror CRM opens at "All time": the
 * mirror writes no entry row, so each of its records is undated (rule 1 of the route),
 * and a window leaves each one out. The picker stays, and its footnote says why.
 */
export function firstRange(mirror: boolean): RangeKey {
  return mirror ? "all" : "90";
}

/** The day of `at` on the clock of `zone` (a browser zone with none), as YYYY-MM-DD. */
function isoDay(at: Date, zone?: string): string {
  try {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: zone || undefined, year: "numeric", month: "2-digit", day: "2-digit",
    }).format(at);
  } catch {
    return isoDay(at);
  }
}

/**
 * The two days of a range, inclusive, or empty strings for all time. The days are
 * of `zone`, the zone that the route answered with (contract of 4c), so a member
 * west of it does not miss the records of today. Before the first answer, the browser's.
 */
export function rangeDays(key: RangeKey, now: Date = new Date(), zone?: string): { from: string; to: string } {
  if (key === "all") return { from: "", to: "" };
  const start = new Date(now.getTime() - (Number(key) - 1) * 86_400_000);
  return { from: isoDay(start, zone), to: isoDay(now, zone) };
}

/** "2026-09-12" as "12 Sep 2026". */
export function dayText(d: string): string {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, day)).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** "12 Sep 2026 to 10 Dec 2026, Asia/Kolkata", or "All dates, ...". */
export function dateLine(report: Pick<FunnelReportV2, "date_from" | "date_to" | "zone">): string {
  const span = report.date_from && report.date_to ? `${dayText(report.date_from)} to ${dayText(report.date_to)}` : "All dates";
  return `${span} · ${report.zone}`;
}

/**
 * CRX 7b: the line of a Mirror CRM that says from which day its moves count. Null
 * for a Native CRM, which has no `moves_from`.
 */
export function movesFromLine(report: Pick<FunnelReportV2, "moves_from">): string | null {
  if (!report.moves_from) return null;
  return `Zoho stage moves count from ${dayText(report.moves_from)}. Before that day, a step is an estimate.`;
}

// ── The owner ──────────────────────────────────────────────────────────────

export const ANYONE = "";

// ── The steps ──────────────────────────────────────────────────────────────

/**
 * The rows to draw. "Entered" and the first stage fold into one row when they
 * say the same thing: the same count, and no record stopped at "Entered". The
 * row then takes the label, the drop and the key of the stage. A pipeline in
 * which the two differ keeps both rows.
 */
export function funnelRows(steps: readonly FunnelStep[]): FunnelStep[] {
  const [entry, first, ...rest] = steps;
  if (!entry || entry.kind !== "entry" || !first || first.kind !== "stage") return [...steps];
  const entryStops = entry.drop?.records ?? 0;
  if (entryStops !== 0 || entry.reached !== first.reached) return [...steps];
  return [
    {
      ...first,
      percent_of_previous: null,
      percent_of_start: entry.percent_of_start,
      estimated: entry.estimated,
      // The step before is hidden, so "before this step" would name nothing.
      median_days: null,
      median_samples: 0,
    },
    ...rest,
  ];
}

/** The widest bar is the first row. A bar never draws past its row. */
export function barPercent(step: FunnelStep, rows: readonly FunnelStep[]): number {
  const top = rows[0]?.reached ?? 0;
  if (top <= 0) return 0;
  return Math.max(step.reached > 0 ? 1.5 : 0, Math.min(100, (step.reached / top) * 100));
}

/** The words of "Won, Lost and still open" under the steps. */
export function funnelTotals(report: FunnelReportV2): { won: number; lost: number; open: number } {
  let lost = 0;
  let open = 0;
  for (const s of report.steps) {
    lost += s.drop?.lost ?? 0;
    open += s.drop?.open ?? 0;
  }
  return { won: report.won, lost, open };
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** "54 dropped · 38 lost (no budget 21) · 16 idle over 14 d". Null when nothing dropped. */
export function dropLine(step: FunnelStep, idleAfterDays: number): string | null {
  const d = step.drop;
  if (!d || d.records === 0) return null;
  const parts = [`${d.records} dropped`];
  if (d.lost > 0) {
    const top = d.reasons.find((r) => r.attributed);
    parts.push(top ? `${d.lost} lost (${top.label.toLowerCase()} ${top.records})` : `${d.lost} lost`);
  }
  // `idle` is a part of `open`, so it stands inside the open count.
  if (d.open > 0) {
    parts.push(d.idle > 0 ? `${d.open} still open (${d.idle} idle over ${idleAfterDays} d)` : `${d.open} still open`);
  }
  return parts.join(" · ");
}

/** The words of a median. Nothing when the route sent none (fewer than 5 samples). */
export function medianLine(step: FunnelStep): string | null {
  if (step.median_days === null) return null;
  const days = Number.isInteger(step.median_days) ? String(step.median_days) : step.median_days.toFixed(1);
  return `median ${days} d before this step`;
}

/** The percent, as the route sent it. */
export function percentText(value: number | null): string | null {
  if (value === null) return null;
  return `${Number.isInteger(value) ? value : value.toFixed(1)}%`;
}

export type FunnelBasis = "previous" | "start";

/** The line under the picker that says what a no-source answer means. Null when the source counted. */
export function noSourceNotice(report: FunnelReportV2): string | null {
  return report.source_values !== null && report.source_values.length === 0
    ? "No record has this source."
    : null;
}

/** The lines of the footnote. Each line is there only when it has something to say. */
export function footnoteLines(report: FunnelReportV2): string[] {
  const out: string[] = [];
  if (report.estimated > 0) {
    const one = report.estimated === 1;
    out.push(`${plural(report.estimated, "record is", "records are")} estimated, because no move was recorded for ${one ? "it" : "them"}.`);
  }
  if (report.estimates_left_out > 0) {
    out.push(`${plural(report.estimates_left_out, "estimated record is", "estimated records are")} left out.`);
  }
  if (report.undated > 0) {
    out.push(`${plural(report.undated, "record has", "records have")} no entry date${report.date_from || report.date_to ? `, so the dates leave ${report.undated === 1 ? "it" : "them"} out` : ""}.`);
  }
  if (report.deals_elsewhere > 0) {
    out.push(`${plural(report.deals_elsewhere, "lead has", "leads have")} a deal in another pipeline. It counts as Deal created only.`);
  }
  if (report.unmatched.records > 0) {
    out.push(
      `Stage names that no stage holds now: ${report.unmatched.stages.map((s) => `${s.name} (${s.records})`).join(", ")}.`,
    );
  }
  out.push(`A day is a day in ${report.zone}.`);
  return out;
}

/** The words of an idle record. "unknown" when no date gives it. */
export function idleText(r: FunnelRecord): string {
  return r.idle_days === null ? "idle unknown" : `${r.idle_days} d since last sign of life`;
}

/** The link of a record of a drop. A chain gives the lead. */
export function recordHref(r: Pick<FunnelRecord, "id" | "kind">): string {
  return `/crm?${r.kind}=${encodeURIComponent(r.id)}`;
}

/** The words of an error of the funnel read. */
export function funnelError(status: number | undefined, code: string | undefined, message: string): string {
  if (status === 409 || code === "mirror_mode_funnel") {
    return "The funnel needs a Native CRM. A Mirror CRM keeps no history of moves here.";
  }
  if (status === 404) return "That pipeline or step is not available. Pick another one.";
  return message || "The funnel did not load. Try again.";
}
