"use client";

/**
 * `?tab=reports` — forecast & funnel (WS-26g, §5.1 system 2).
 *
 * Four blocks over `/crm/reports/*`: the forecast by stage, the funnel, the
 * trailing-90d win/loss picture, and the owner leaderboard.
 *
 * ⚠️ **This file computes nothing.** Every figure is server-side in
 * `routes/crm/reports.py` — the visited-set union, the conversion-forward
 * share, the medians, the win rate, the weighted ₹ — and is rendered verbatim.
 * The bar widths and the wording come from `../lib/reports.ts`, which is pure
 * and unit-tested. A number derived here would be a second answer to a
 * question that already has one, and the two would disagree the first time
 * somebody changed a definition.
 *
 * Two pieces of honesty the surface owes, both of which look like clutter
 * until the day they are the whole story:
 *   · **Median dwell carries its sample size.** `dwell_seconds` is stamped
 *     only when a deal LEAVES a stage, so the median is over departures and
 *     can legitimately be one measurement.
 *   · **Orphaned stage names are shown.** Renaming a lane orphans its history
 *     from the funnel, and a total that silently shrank when somebody fixed a
 *     typo is worse than a total with a footnote.
 *
 * **The weekly digest** (WS-53 CRM-Q28 item 13). `DigestCard` reads the
 * newest digest of the org and shows its week, its text, its numbers as a
 * table and a line that says AI wrote the text from them. The server checked
 * each number of the text against that table, and this file draws both
 * verbatim. An org with no digest sees no card.
 */

import { useEffect, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import SelectButton from "@/components/ui/SelectButton";
import { Skeleton } from "@/components/ui/Skeleton";
import { listDigests } from "../lib/api";
import { stageAccent } from "../lib/board";
import { useCrmModeValue } from "../lib/modeContext";
import { money, shortDate } from "../lib/format";
import { useCompactMoney } from "../lib/useCompactMoney";
import {
  byWeight,
  DIGEST_AI_LINE,
  digestMissing,
  digestTableRows,
  digestValue,
  digestWeekLabel,
  dwellSummary,
  funnelWidths,
  hasFunnel,
  hasOwners,
  hasPipeline,
  hasWinLoss,
  newestDigest,
  barClass,
  ownerLabel,
  percentLabel,
  plusLabel,
  pipelineWidths,
  shareOfForecast,
  undatedNotice,
  windowLabel,
} from "../lib/reports";
import {
  leadPipelineLine,
  leadPipelineRows,
  OWNERS_NOTE,
  reportPipelineOptions,
  WEIGHTED_NOTE,
} from "../lib/reportPipeline";
import { showPicker } from "../lib/pipelines";
import { TARGETS_FAILED, ownerTargetCell, type MonthTargets } from "../lib/targets";
import type { CrmDigest, CrmReports, DealPipeline } from "../lib/types";

export default function Reports({
  reports,
  loading,
  pipelines = null,
  pipelineId = null,
  onPipeline,
  notice = null,
  funnelScreen = null,
  stageTime = null,
  leadReports = null,
  targets = null,
  me = null,
  exploreEntry = null,
}: {
  reports: CrmReports | null;
  loading: boolean;
  /** The deal pipelines. The picker shows for two or more (CRM-M3f). */
  pipelines?: DealPipeline[] | null;
  /** The pipeline that the three reports read, or null for all of them. */
  pipelineId?: string | null;
  onPipeline?: (id: string | null) => void;
  /** A plain line above the blocks, for a fall back to all pipelines. */
  notice?: string | null;
  /** CRX 4d: the new Funnel screen, for an org on `CRM_FUNNEL_ORGS`. Null draws the old funnel. */
  funnelScreen?: React.ReactNode;
  /** CRX 5b: the time-in-stage card, for an org on `CRM_STAGE_TIME_ORGS`. */
  stageTime?: React.ReactNode;
  /** CRX 5d: "Leads by month" and "Which source pays", under the new Funnel. */
  leadReports?: React.ReactNode;
  /** CRX 9c: the read of the targets of this month, for a column of "By owner". Null: no column. */
  targets?: MonthTargets | null;
  /** The address of the caller, for the target of their own row. */
  me?: string | null;
  /** CRX 9a: the way into Explore, for an org on `CRM_EXPLORE_ORGS`. It sits in the head row, so every branch draws it. */
  exploreEntry?: React.ReactNode;
}) {
  // The picker stays while a read fails or loads, so the member can go back.
  const pipelineRow =
    onPipeline && pipelines && showPicker(pipelines) ? (
      <>
        <SelectButton
          label="Pipeline"
          value={pipelineId ?? ""}
          options={reportPipelineOptions(pipelines)}
          defaultValue=""
          onChange={(id) => onPipeline(id || null)}
          widthClass="w-48"
        />
        {notice && <p className="text-xs text-muted-foreground">{notice}</p>}
      </>
    ) : null;
  const picker =
    pipelineRow || exploreEntry ? (
      <div className="flex flex-wrap items-center gap-3">
        {pipelineRow}
        {exploreEntry}
      </div>
    ) : null;
  if (funnelScreen) {
    // CRX 4d: the Funnel reads its own route. So it keeps one place in the tree: a
    // report that loads or fails never takes it away, and never fades it.
    const fade = { className: `space-y-6 ${loading ? "opacity-60" : ""}`, "aria-busy": loading || undefined };
    return (
      <div className="pb-askbar flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
        {picker}
        {reports ? (
          <div {...fade}>
            <DigestCard />
            <Forecast reports={reports} />
          </div>
        ) : (
          <p className="py-8 text-center text-sm text-muted-foreground">
            {loading ? "Reading the pipeline…" : "The other reports are not here yet. Press Refresh."}
          </p>
        )}
        {funnelScreen}
        {stageTime}
        {leadReports}
        {reports && (
          <div {...fade}>
            <ReportsTail reports={reports} pipelineChosen={Boolean(pipelineId)} targets={targets} me={me} />
          </div>
        )}
      </div>
    );
  }
  if (!reports) {
    return (
      <div className="flex flex-1 flex-col gap-6 p-4 sm:p-6">
        {picker}
        <p className="py-8 text-center text-sm text-muted-foreground">
          {loading ? "Reading the pipeline…" : "No report yet — hit Refresh."}
        </p>
      </div>
    );
  }
  return (
    <div className="pb-askbar flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      {picker}
      {/* While a new choice loads, the old numbers stay but fade, so a
          pipeline's figures are never read under another pipeline's name. */}
      <div
        className={`space-y-6 ${loading ? "opacity-60" : ""}`}
        aria-busy={loading || undefined}
      >
        <DigestCard />
        <Forecast reports={reports} />
        <Funnel reports={reports} />
        {stageTime}
        <ReportsTail reports={reports} pipelineChosen={Boolean(pipelineId)} targets={targets} me={me} />
      </div>
    </div>
  );
}

/** The blocks under the funnel, for both funnels. */
function ReportsTail({
  reports,
  pipelineChosen,
  targets,
  me,
}: {
  reports: CrmReports;
  pipelineChosen: boolean;
  targets: MonthTargets | null;
  me: string | null;
}) {
  return (
    <>
      <div className="grid gap-6 lg:grid-cols-2">
        <WinLoss reports={reports} />
        <Leaderboard reports={reports} pipelineChosen={pipelineChosen} targets={targets} me={me} />
      </div>
      <LeadPipelines reports={reports} />
    </>
  );
}

/** One report block: a titled card with a one-line reading instruction. */
export function Block({
  title,
  blurb,
  method,
  note,
  children,
}: {
  title: string;
  /** A short line under the title (CRM-M3f). */
  note?: string;
  /** One short line (CRM-U15). */
  blurb: string;
  /** How the figures are worked out. It sits behind an info icon. */
  method?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-xl border border-border bg-card p-4 sm:p-5">
      <h2 className="text-sm font-semibold text-foreground">{title}</h2>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
      <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
        {blurb}
        {method && <InfoTip label={`How ${title.toLowerCase()} is worked out`}>{method}</InfoTip>}
      </p>
      <div className="mt-4">{children}</div>
    </section>
  );
}

/** A figure and, when the report holds another currency, "plus ..." after it. */
function withPlus(figure: string, plus: string): string {
  return plus ? `${figure} · ${plus}` : figure;
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-6 text-center text-xs text-muted-foreground">{children}</p>;
}

/** A labelled figure. The label carries the unit so the number need not. */
function Figure({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-0.5 text-lg font-semibold text-foreground">{value}</p>
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

// ── Leads for each lead pipeline (CRM-M3f) ────────────────────────────────

/** One small list. It shows only for an org that has a lead pipeline. */
function LeadPipelines({ reports }: { reports: CrmReports }) {
  const rows = leadPipelineRows(reports.leadPipelines);
  if (rows.length === 0) return null;
  return (
    <Block
      title="Leads by lead pipeline"
      blurb="How many leads each lead pipeline holds, and how many became deals."
    >
      <ul className="divide-y divide-border">
        {rows.map((row) => (
          <li key={row.id ?? "default"} className="flex items-center justify-between gap-3 py-2">
            <span className="min-w-0 truncate text-xs text-foreground">{row.name}</span>
            <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
              {leadPipelineLine(row)}
            </span>
          </li>
        ))}
      </ul>
    </Block>
  );
}

// ── 1 · the forecast ──────────────────────────────────────────────────────

function Forecast({ reports }: { reports: CrmReports }) {
  const mode = useCrmModeValue();
  const compact = useCompactMoney();
  const { pipeline } = reports;
  const widths = pipelineWidths(pipeline);
  const ordered = pipeline.stages;
  return (
    <Block
      title="Forecast by stage"
      blurb="Open deals in each stage, with the weighted amount."
      method={`Open and ongoing lanes only. Weighted amount is each deal's amount at its own probability, falling back to its stage's default. Won is booked revenue, lost is nothing, and a parked deal is nobody's forecast. ${WEIGHTED_NOTE}`}
    >
      <div className="mb-4 grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Figure label="Open deals" value={String(pipeline.count)} />
        <Figure
          label="In the pipeline"
          value={money(pipeline.amount, pipeline.currency)}
          hint={plusLabel(pipeline.others, (o) => o.amount) || undefined}
        />
        <Figure
          label="Weighted"
          value={money(pipeline.weighted, pipeline.currency)}
          hint={plusLabel(pipeline.others, (o) => o.weighted) || undefined}
        />
      </div>
      {!hasPipeline(pipeline) ? (
        // `hasPipeline` tests whether any open/ongoing STAGE exists, not
        // whether one holds a deal — an empty lane still renders a row, the
        // same courtesy the board gives its empty columns.
        <Empty>
          No open or ongoing stages are configured — the forecast reads those
          lanes only.
        </Empty>
      ) : (
        <ul className="space-y-2">
          {ordered.map((stage, index) => (
            <li key={stage.status.id} className="flex items-center gap-3">
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${stageAccent(stage.status, mode).dot}`}
                aria-hidden
              />
              <span className="w-24 shrink-0 truncate text-xs text-foreground sm:w-36">
                {stage.status.name}
              </span>
              <span className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-secondary">
                <span
                  className={`block h-full rounded-full ${barClass(index)}`}
                  style={{ width: `${widths[index]}%` }}
                />
              </span>
              <span className="w-14 shrink-0 text-right text-xs tabular-nums text-muted-foreground sm:w-20">
                {stage.count} deals
              </span>
              <span className="w-16 shrink-0 text-right text-xs tabular-nums text-foreground sm:w-24">
                {compact(stage.weighted, stage.currency)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {ordered.some((stage) => (stage.others?.length ?? 0) > 0) && (
        <p className="mt-3 text-[11px] text-muted-foreground">
          Weighted in another currency:{" "}
          {ordered
            .filter((stage) => (stage.others?.length ?? 0) > 0)
            .map(
              (stage) =>
                `${stage.status.name} ${plusLabel(stage.others, (o) => o.weighted)}`
            )
            .join(" · ")}
        </p>
      )}
      {hasPipeline(pipeline) && (
        <p className="mt-3 text-[11px] text-muted-foreground">
          Biggest first:{" "}
          {byWeight(pipeline)
            .slice(0, 3)
            .map(
              (stage) =>
                `${stage.status.name} ${shareOfForecast(stage, pipeline)}%`
            )
            .join(" · ")}
        </p>
      )}
    </Block>
  );
}

// ── 2 · the funnel ────────────────────────────────────────────────────────

function Funnel({ reports }: { reports: CrmReports }) {
  const mode = useCrmModeValue();
  const { funnel } = reports;
  const widths = funnelWidths(funnel);
  return (
    <Block
      title="Funnel"
      blurb="How many deals reached each stage."
      method="A deal counts in every stage it has visited, its current one included. An imported deal has only its current one. Conversion is “ever got past this stage”, not “went to the next one”."
    >
      {!hasFunnel(funnel) ? (
        <Empty>No deals yet, so no funnel.</Empty>
      ) : (
        <>
          <ul className="space-y-3">
            {funnel.stages.map((stage, index) => (
              <li key={stage.status.id}>
                <div className="flex items-center gap-3">
                  <span
                    className={`h-2 w-2 shrink-0 rounded-full ${stageAccent(stage.status, mode).dot}`}
                    aria-hidden
                  />
                  <span className="w-24 shrink-0 truncate text-xs text-foreground sm:w-36">
                    {stage.status.name}
                  </span>
                  <span className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-secondary">
                    <span
                      className={`block h-full rounded-full ${barClass(index)}`}
                      style={{ width: `${widths[index]}%` }}
                    />
                  </span>
                  <span className="w-20 shrink-0 text-right text-xs tabular-nums text-foreground sm:w-24">
                    {stage.entered} entered
                  </span>
                  <span className="w-14 shrink-0 text-right text-xs tabular-nums text-muted-foreground sm:w-24">
                    {percentLabel(stage.conversion_forward)} on
                  </span>
                </div>
                <p className="ml-5 mt-0.5 sm:ml-[3.75rem] text-[11px] text-muted-foreground">
                  {/* Median-over-DEPARTURES, with its sample size, because a
                      deal still sitting in a stage contributes nothing to it. */}
                  Median time in stage: {dwellSummary(stage)}
                </p>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[11px] text-muted-foreground">
            {funnel.deals} deals · {funnel.transitions} recorded moves. A deal
            that has never moved is counted through the stage it is in.
          </p>
          {funnel.unmatched.length > 0 && (
            <div className="mt-3 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-2.5">
              <Icon name="AlertTriangle" className="mt-0.5 h-3.5 w-3.5 text-warning" />
              <p className="text-[11px] text-foreground">
                History under stage names that no longer exist — renamed or
                deleted lanes. Counted here rather than dropped:{" "}
                {funnel.unmatched
                  .map((orphan) => `${orphan.name} (${orphan.deals} deals)`)
                  .join(", ")}
                .
              </p>
            </div>
          )}
        </>
      )}
    </Block>
  );
}

// ── 3 · win / loss ────────────────────────────────────────────────────────

function WinLoss({ reports }: { reports: CrmReports }) {
  const { winLoss } = reports;
  const compact = useCompactMoney();
  const notice = undatedNotice(winLoss);
  return (
    <Block
      title="Win / loss"
      blurb={`Closed deals ${windowLabel(winLoss.window_days)} — since ${shortDate(winLoss.since)}.`}
    >
      {!hasWinLoss(winLoss) ? (
        <Empty>Nothing has closed in the window.</Empty>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Figure label="Win rate" value={percentLabel(winLoss.win_rate)} />
            <Figure
              label="Won"
              value={String(winLoss.won)}
              hint={withPlus(
                compact(winLoss.won_amount, winLoss.currency),
                plusLabel(winLoss.others, (o) => o.won_amount)
              )}
            />
            <Figure
              label="Lost"
              value={String(winLoss.lost)}
              hint={withPlus(
                compact(winLoss.lost_amount, winLoss.currency),
                plusLabel(winLoss.others, (o) => o.lost_amount)
              )}
            />
            <Figure
              label="Average cycle"
              value={
                winLoss.average_cycle_days === null
                  ? "—"
                  : `${winLoss.average_cycle_days} days`
              }
              hint="created to closed"
            />
          </div>
          {winLoss.lost_reasons.length > 0 && (
            <ul className="mt-4 space-y-1.5">
              {winLoss.lost_reasons.map((reason) => (
                <li
                  key={reason.label}
                  className="flex items-center justify-between gap-3 text-xs"
                >
                  <span
                    className={
                      reason.attributed
                        ? "truncate text-foreground"
                        : "truncate italic text-muted-foreground"
                    }
                  >
                    {reason.label}
                  </span>
                  <span className="shrink-0 tabular-nums text-muted-foreground">
                    {reason.deals} ·{" "}
                    {withPlus(
                      compact(reason.amount, reason.currency),
                      plusLabel(reason.others, (o) => o.amount)
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {notice && (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-border bg-secondary p-2.5">
          <Icon name="Info" className="mt-0.5 h-3.5 w-3.5 text-muted-foreground" />
          <p className="text-[11px] text-muted-foreground">{notice}</p>
        </div>
      )}
    </Block>
  );
}

// ── 4 · owner leaderboard ─────────────────────────────────────────────────

function Leaderboard({
  reports,
  pipelineChosen = false,
  targets = null,
  me = null,
}: {
  reports: CrmReports;
  pipelineChosen?: boolean;
  /** CRX 9c: the read of this month. Null: no Target column, as before. */
  targets?: MonthTargets | null;
  me?: string | null;
}) {
  const { owners } = reports;
  const compact = useCompactMoney();
  // CRX 9c: with the Target column, the number columns keep a gap at 390 px.
  // Off the flag, the table is the one of before.
  const gap = targets ? " pl-2" : "";
  return (
    <Block
      title="By owner"
      note={pipelineChosen ? OWNERS_NOTE : undefined}
      blurb={`Open and won deals for each owner. Won is ${windowLabel(owners.window_days)}.${
        targets ? " Target is this month: the share of it won this month, for all pipelines." : ""
      }`}
    >
      {!hasOwners(owners) ? (
        <Empty>No deals are assigned yet.</Empty>
      ) : (
        <table className="w-full text-xs">
          <thead>
            <tr className="text-muted-foreground">
              <th className="pb-2 text-left font-normal">Owner</th>
              <th className={`pb-2${gap} text-right font-normal`}>Open</th>
              <th className={`pb-2${gap} text-right font-normal`}>Weighted</th>
              <th className={`pb-2${gap} text-right font-normal`}>Won</th>
              {targets && <th className={`${TARGET_WIDTH} pb-2 pl-3 text-right font-normal`}>Target</th>}
            </tr>
          </thead>
          <tbody>
            {owners.owners.map((row) => (
              <tr key={row.owner_email ?? "__unassigned__"} className="border-t border-border">
                <td className="max-w-[10rem] truncate py-1.5 text-foreground" title={row.owner_email ?? undefined}>
                  {ownerLabel(row.owner_email)}
                </td>
                <td className={`py-1.5${gap} text-right tabular-nums text-muted-foreground`}>
                  {row.open_deals}
                </td>
                <td className={`py-1.5${gap} text-right tabular-nums text-foreground`}>
                  {compact(row.weighted, row.currency)}
                  {(row.others?.length ?? 0) > 0 && (
                    <span className="block text-[11px] text-muted-foreground">
                      {plusLabel(row.others, (o) => o.weighted)}
                    </span>
                  )}
                </td>
                <td className={`py-1.5${gap} text-right tabular-nums text-muted-foreground`}>
                  {compact(row.won_amount, row.currency)}
                  {(row.others?.length ?? 0) > 0 && (
                    <span className="block text-[11px]">
                      {plusLabel(row.others, (o) => o.won_amount)}
                    </span>
                  )}
                </td>
                {targets && <TargetCell targets={targets} row={row} me={me} money={compact} />}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {targets?.error && !targets.body && (
        <p role="alert" className="mt-3 flex flex-wrap items-center gap-2 text-xs text-destructive">
          {TARGETS_FAILED} {targets.error}
          <Button size="sm" variant="secondary" onClick={targets.retry}>
            Try again
          </Button>
        </p>
      )}
      {owners.omitted > 0 && (
        <p className="mt-3 text-[11px] text-muted-foreground">
          {owners.omitted} more owner(s) not shown — the leaderboard is capped,
          and says so rather than looking complete.
        </p>
      )}
    </Block>
  );
}

/**
 * The width of the Target column (CRX 9c). It is fixed, so the placeholder, a
 * loaded cell and a failed read take the same room, and the columns of before
 * never move when the read lands. The text inside wraps at the width less the
 * padding of the cell (`pl-3`, 0.75rem).
 */
const TARGET_WIDTH = "w-28 sm:w-36";
const TARGET_TEXT_WIDTH = "max-w-[6.25rem] sm:max-w-[8.25rem]";

/**
 * One cell of the Target column (CRX 9c). The words come from `lib/targets.ts`.
 * While the read runs, the cell of an owner holds a placeholder, so the column
 * never jumps in. A failed read leaves the cell empty, and the words under the
 * table say why. The unassigned row has no target, so it holds none.
 */
function TargetCell({
  targets,
  row,
  me,
  money,
}: {
  targets: MonthTargets;
  row: CrmReports["owners"]["owners"][number];
  me: string | null;
  money: ReturnType<typeof useCompactMoney>;
}) {
  if (!targets.body && targets.loading && row.owner_email) {
    return (
      <td className="py-1.5 pl-3 text-right">
        <Skeleton className="ml-auto h-3 w-12" />
      </td>
    );
  }
  const cell = ownerTargetCell(targets.body, row.owner_email, row.currency, me, money);
  return (
    <td className="py-1.5 pl-3 text-right tabular-nums text-muted-foreground" title={cell?.title}>
      {/* A long cell wraps, so the four columns of before keep their room. */}
      <span className={`inline-block ${TARGET_TEXT_WIDTH}`}>
        {cell?.text ?? ""}
        {cell?.note && <span className="block">{cell.note}</span>}
      </span>
    </td>
  );
}

// ── 5 · the weekly digest (WS-53 CRM-Q28) ─────────────────────────────────

/**
 * Loads the newest digest. A failed read and an empty list draw nothing:
 * the digest is extra, and the four blocks below must not wait for it.
 */
function DigestCard() {
  const [digest, setDigest] = useState<CrmDigest | null>(null);
  useEffect(() => {
    let live = true;
    listDigests(4)
      .then((digests) => {
        if (live) setDigest(newestDigest(digests));
      })
      .catch(() => {
        if (live) setDigest(null);
      });
    return () => {
      live = false;
    };
  }, []);
  return digest ? <DigestCardView digest={digest} /> : null;
}

/** The newest digest: its week, its text, its numbers and the AI line. */
export function DigestCardView({ digest }: { digest: CrmDigest }) {
  const rows = digestTableRows(digest.numbers);
  const missing = digestMissing(digest.numbers);
  return (
    <Block title="Weekly digest" blurb={digestWeekLabel(digest)}>
      <p className="whitespace-pre-line text-sm text-foreground">{digest.text}</p>
      <div className="mt-3 flex items-start gap-2 rounded-lg border border-border bg-secondary p-2.5">
        <Icon name="Sparkles" className="mt-0.5 h-3.5 w-3.5 text-muted-foreground" />
        <p className="text-[11px] text-muted-foreground" data-digest-ai-line>
          {DIGEST_AI_LINE}
        </p>
      </div>
      {rows.length > 0 && (
        <table className="mt-4 w-full text-xs">
          <thead>
            <tr className="text-muted-foreground">
              <th className="pb-2 text-left font-normal">Part</th>
              <th className="pb-2 text-left font-normal">Group</th>
              <th className="pb-2 text-right font-normal">Number</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={`${row.part}-${row.label}-${index}`} className="border-t border-border">
                <td className="max-w-[14rem] truncate py-1.5 text-muted-foreground">{row.part}</td>
                <td className="max-w-[12rem] truncate py-1.5 text-foreground">{row.label}</td>
                <td className="py-1.5 text-right tabular-nums text-foreground">
                  {digestValue(row)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {missing.length > 0 && (
        <p className="mt-3 text-[11px] text-muted-foreground">
          Not counted this week: {missing.join(", ")}.
        </p>
      )}
    </Block>
  );
}
