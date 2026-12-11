"use client";

/**
 * The flow chart and the cumulative flow, under the funnel of the Reports tab
 * (CRX 5c, task 6113). For an org on `CRM_FLOW_ORGS` (`GET /crm/mode` says `flow`).
 *
 * The question is the one of the funnel above: its pipeline, dates, source and
 * owner. ⚠️ **This file computes nothing.** Each count comes from the route, and
 * `../lib/flow.ts` holds the specs and the wording.
 *
 * Interaction: a member presses a band of the flow, or a count of a stage, and
 * reads the records behind it. Each press of a chart has a button that does the
 * same, in the table or in the list beside it, because a chart has no Tab stop.
 */

import { Fragment, useCallback, useEffect, useRef, useState } from "react";

import LiveChart from "@/components/LiveChart";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { theme } from "@/lib/charts/theme.mjs";
import { useMode } from "@/lib/theme/surfaces";
import { CrmError, getCumulative, getFlow, getFlowRecords } from "../lib/api";
import {
  cellPick,
  CHART_SCALE,
  chartStages,
  cumulativeLines,
  cumulativeSpec,
  flowError,
  flowLines,
  flowRows,
  flowSpec,
  flowTables,
  pointLabel,
  pointWords,
  samePick,
  stageLabel,
  type CumulativeReport,
  type FlowPick,
  type FlowRecord,
  type FlowRecords,
  type FlowReport,
  type FlowTable,
} from "../lib/flow";
import { dateLine, noSourceNotice, recordHref, type FunnelQuery, type FunnelReportV2 } from "../lib/funnel";
import { pushOnPlainClick } from "../lib/history";

export default function FlowScreen({ query, queryKey }: { query: FunnelQuery; queryKey: string }) {
  return (
    <div className="grid items-start gap-6 2xl:grid-cols-2" data-crm-flow="">
      <Card
        title="How records flow"
        blurb="Where records came from, and how they ended."
        method="The records are the ones of the funnel above. A lead that has a deal became a deal. A deal that reached Won counts as won, also when it was opened again. The 6 largest sources show, and Other sources holds the rest."
        query={query}
        queryKey={queryKey}
        load={getFlow}
      >
        {(report, asked, key) => <FlowBody report={report} query={asked} readKey={key} />}
      </Card>
      <Card
        title="Records in each stage"
        blurb="How many records were in each stage, over time. An open stage that grows is a queue."
        method="Each point counts the records that were in a stage at the end of that day. A record that moved to another pipeline counts in its pipeline of now only. A deleted record does not count."
        query={query}
        queryKey={queryKey}
        load={getCumulative}
      >
        {(report, asked, key) => <CumulativeBody report={report} query={asked} readKey={key} />}
      </Card>
    </div>
  );
}

// ── One card, with its read ────────────────────────────────────────────────

type Read<T> = { report: T | null; query: FunnelQuery; key: string; failed: string | null };

function Card<T extends FlowReport | CumulativeReport>({
  title,
  blurb,
  method,
  query,
  queryKey,
  load,
  children,
}: {
  title: string;
  blurb: string;
  method: string;
  query: FunnelQuery;
  queryKey: string;
  load: (query: FunnelQuery, signal?: AbortSignal) => Promise<T>;
  children: (report: T, query: FunnelQuery, readKey: string) => React.ReactNode;
}) {
  const [read, setRead] = useState<Read<T> | null>(null);
  const [attempt, setAttempt] = useState(0);
  // A heavy read, so it waits until the card is on screen for this question.
  const box = useRef<HTMLElement | null>(null);
  const [inView, setInView] = useState(false);
  const [wanted, setWanted] = useState<string | null>(null);
  if (inView && wanted !== queryKey) setWanted(queryKey);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver((entries) => setInView(entries[entries.length - 1].isIntersecting));
    io.observe(el);
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    if (wanted !== queryKey) return;
    const ctl = new AbortController();
    load(query, ctl.signal)
      .then((report) => setRead({ report, query, key: queryKey, failed: null }))
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return;
        const err = e instanceof CrmError ? e : null;
        const failed = flowError(err?.status, err?.message ?? "");
        // The same question again keeps its numbers, with a line that says so.
        setRead((r) => ({
          report: r && JSON.stringify(r.query) === JSON.stringify(query) ? r.report : null,
          query, key: queryKey, failed,
        }));
      });
    return () => ctl.abort();
    // `queryKey` stands for `query`, and `attempt` is the retry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryKey, wanted, attempt, load]);
  const busy = read !== null && read.key !== queryKey;
  return (
    <section ref={box} className="min-w-0 rounded-xl border border-border bg-card p-4 sm:p-5" aria-label={title}>
      <h2 className="text-sm font-semibold text-foreground">{title}</h2>
      <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
        {blurb}
        <InfoTip label={`How ${title.toLowerCase()} is worked out`}>{method}</InfoTip>
      </p>
      <div className="mt-4 space-y-4">
        {read?.failed && !busy ? (
          <div role="alert" className="flex flex-wrap items-center gap-3 text-xs text-foreground">
            <p className="min-w-0 flex-1">
              {read.failed}
              {read.report ? " These are the numbers from before." : ""}
            </p>
            <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
              Try again
            </Button>
          </div>
        ) : null}
        {read?.report ? (
          <div className={`space-y-4 ${busy ? "pointer-events-none opacity-60" : ""}`} aria-busy={busy || undefined}>
            <p className="text-xs text-muted-foreground">{dateLine(read.report)}</p>
            {noSourceNotice(read.report as unknown as FunnelReportV2) ? (
              <Empty>{noSourceNotice(read.report as unknown as FunnelReportV2)}</Empty>
            ) : (
              // A new question closes the open list, so it never takes the focus of a member who types.
              <Fragment key={JSON.stringify(read.query)}>{children(read.report, read.query, read.key)}</Fragment>
            )}
          </div>
        ) : !read || busy ? (
          <SkeletonRows count={6} label={`Reading: ${title.toLowerCase()}`} />
        ) : null}
      </div>
    </section>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-6 text-center text-xs text-muted-foreground">{children}</p>;
}

function Lines({ lines }: { lines: readonly string[] }) {
  if (lines.length === 0) return null;
  return (
    <ul className="space-y-1 text-xs text-muted-foreground" data-flow-lines="">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

/** A count that opens its records. */
function Count({ n, pick, picked, onPick }: { n: number; pick: FlowPick; picked: FlowPick | null; onPick: (pick: FlowPick) => void }) {
  if (n === 0) return <span className="px-1 tabular-nums text-muted-foreground">0</span>;
  return (
    <Button
      variant="text"
      size="none"
      aria-expanded={samePick(picked, pick)}
      aria-label={`${n}. Open the records: ${pick.label}`}
      onClick={() => onPick(pick)}
      className="justify-end px-1 py-0.5 pointer-coarse:min-h-10 pointer-coarse:min-w-10"
    >
      <span className="text-xs font-medium tabular-nums text-primary">{n}</span>
    </Button>
  );
}

/**
 * The list that a press opened. Only a press moves the focus to it: a new read
 * of the same question fills it again and leaves the focus where it is. A new
 * question mounts the body again (`Card`), so the list closes.
 */
function usePick(query: FunnelQuery, readKey: string) {
  const [picked, setPicked] = useState<FlowPick | null>(null);
  const pressed = useRef(false);
  const opener = useRef<HTMLElement | null>(null);
  const show = (next: FlowPick) => {
    // The same pick again mounts no list, so nothing would take the press.
    if (!samePick(picked, next)) pressed.current = true;
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setPicked(next);
  };
  const pick = (next: FlowPick) => (samePick(picked, next) ? setPicked(null) : show(next));
  // True once for each press.
  const takePress = useCallback(() => {
    const was = pressed.current;
    pressed.current = false;
    return was;
  }, []);
  // Close gives the focus back to the count that opened the list.
  const close = () => {
    setPicked(null);
    opener.current?.focus();
  };
  const records = picked ? (
    <Records key={`${JSON.stringify(picked)} ${readKey}`} pick={picked} query={query} takePress={takePress} onClose={close} />
  ) : null;
  return { picked, pick, show, records };
}

// ── The flow ───────────────────────────────────────────────────────────────

export function FlowBody({ report, query, readKey = "" }: { report: FlowReport; query: FunnelQuery; readKey?: string }) {
  const { picked, pick, show, records } = usePick(query, readKey);
  if (report.entered === 0) {
    return (
      <>
        <Empty>No record entered this pipeline in these dates.</Empty>
        <Lines lines={flowLines(report)} />
      </>
    );
  }
  const rows = flowRows(report);
  return (
    <>
      <div aria-hidden="true" data-flow-chart="">
        <LiveChart bare spec={flowSpec(report)} scale={CHART_SCALE} onPick={(i) => rows[i] && show(rows[i].pick)} />
      </div>
      <p className="text-xs text-muted-foreground">Press a band, or a count in a table, to open its records.</p>
      {flowTables(report).map((t) => (
        <FlowTableView key={t.to} table={t} total={t.from === "Source" ? report.entered : null} picked={picked} onPick={pick} />
      ))}
      {records}
      <Lines lines={flowLines(report)} />
    </>
  );
}

/** One table. `total` is the last row of the source table: it is the number of the funnel. */
function FlowTableView({ table, total, picked, onPick }: { table: FlowTable; total: number | null; picked: FlowPick | null; onPick: (pick: FlowPick) => void }) {
  return (
    <div
      tabIndex={0}
      role="region"
      aria-label={`${table.from} to ${table.to.toLowerCase()}`}
      className="overflow-x-auto rounded-lg border border-border focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
      data-flow-table=""
    >
      <table className="w-full text-xs">
        <caption className="sr-only">{`The records of each band, ${table.from.toLowerCase()} to ${table.to.toLowerCase()}`}</caption>
        <thead>
          <tr className="text-muted-foreground">
            <th scope="col" className="px-2 py-1.5 text-left font-normal">{table.from}</th>
            {table.columns.map((c) => (
              <th key={c.key} scope="col" className="px-2 py-1.5 text-right font-normal">{c.label}</th>
            ))}
            <th scope="col" className="px-2 py-1.5 text-right font-normal">All</th>
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r) => (
            <tr key={r.node.key} className="border-t border-border">
              <th scope="row" className="break-words px-2 py-1 text-left font-normal text-foreground">{r.node.label}</th>
              {r.cells.map((cell, i) => (
                <td key={table.columns[i].key} className="px-1 py-0.5 text-right">
                  {cell ? (
                    <Count n={cell.records} pick={cell.pick} picked={picked} onPick={onPick} />
                  ) : (
                    <span className="px-1 tabular-nums text-muted-foreground">0</span>
                  )}
                </td>
              ))}
              <td className="px-2 py-1 text-right tabular-nums text-foreground">{r.node.records}</td>
            </tr>
          ))}
          {total !== null ? (
            <tr className="border-t border-border font-medium text-foreground">
              <th scope="row" className="px-2 py-1 text-left font-medium">All records</th>
              {table.columns.map((c) => (
                <td key={c.key} className="px-2 py-1 text-right tabular-nums">{c.records}</td>
              ))}
              <td className="px-2 py-1 text-right tabular-nums">{total}</td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}

// ── The cumulative flow ────────────────────────────────────────────────────

export function CumulativeBody({ report, query, readKey = "" }: { report: CumulativeReport; query: FunnelQuery; readKey?: string }) {
  const { picked, pick, records } = usePick(query, readKey);
  const [column, setColumn] = useState<number | null>(null);
  const mode = useMode();
  const palette = theme(mode).series;
  const last = report.points.length - 1;
  const at = column === null ? last : Math.min(column, last);
  const spec = cumulativeSpec(report);
  const bands = chartStages(report);
  const some = report.stages.some((s) => s.no_date > 0 || s.counts.some((n) => n > 0));
  if (!some) {
    return (
      <>
        <Empty>No record was in a stage in these dates.</Empty>
        <Lines lines={cumulativeLines(report)} />
      </>
    );
  }
  return (
    <>
      {spec ? (
        <>
          <div aria-hidden="true" data-flow-chart="">
            <LiveChart bare spec={spec} scale={CHART_SCALE} onPick={setColumn} />
          </div>
          <div data-flow-legend="">
            <p className="text-xs text-muted-foreground" aria-live="polite">
              In each stage {pointWords(report.points[at])}. Press a {report.unit} of the chart to change it, or a count to open its records.
            </p>
            <ul className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
              {bands.map((b) => {
                const stage = report.stages.find((s) => s.key === b.key);
                return (
                  <li key={b.key} className="flex items-center gap-1.5 text-xs text-foreground">
                    <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: palette[b.slot] }} />
                    {b.label}
                    {stage ? (
                      <Count n={b.counts[at]} pick={cellPick(report, stage, at)} picked={picked} onPick={pick} />
                    ) : (
                      <span className="tabular-nums text-muted-foreground">{b.counts[at]}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        </>
      ) : (
        <p className="text-xs text-muted-foreground">These dates have one point only, so there is no chart. The table has the numbers.</p>
      )}
      {records}
      <CumulativeTable report={report} picked={picked} onPick={pick} />
      <Lines lines={cumulativeLines(report)} />
    </>
  );
}

function CumulativeTable({ report, picked, onPick }: { report: CumulativeReport; picked: FlowPick | null; onPick: (pick: FlowPick) => void }) {
  const box = useRef<HTMLDivElement | null>(null);
  // The newest point is at the right, so a table that scrolls starts there.
  useEffect(() => {
    const el = box.current;
    if (el) el.scrollLeft = el.scrollWidth;
  }, [report]);
  const noDate = report.stages.some((s) => s.no_date > 0);
  return (
    <div
      ref={box}
      tabIndex={0}
      role="region"
      aria-label="The records in each stage. Scroll for more dates."
      className="relative overflow-x-auto rounded-lg border border-border focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
      data-flow-table=""
    >
      <table className="min-w-full text-xs">
        <caption className="sr-only">The records in each stage at each point of the chart</caption>
        <thead>
          <tr className="text-muted-foreground">
            <th scope="col" className="sticky left-0 z-10 bg-card px-2 py-1.5 text-left font-normal">Stage</th>
            {report.points.map((p) => (
              <th key={p.day} scope="col" className="whitespace-nowrap px-2 py-1.5 text-right font-normal">{pointLabel(p, report.unit)}</th>
            ))}
            {noDate ? <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right font-normal">No date</th> : null}
          </tr>
        </thead>
        <tbody>
          {report.stages.map((s) => (
            <tr key={s.key} className="border-t border-border">
              <th scope="row" className="sticky left-0 z-10 max-w-36 break-words bg-card px-2 py-1 text-left font-normal text-foreground">
                {stageLabel(s, report.stages)}
              </th>
              {report.points.map((p, i) => (
                <td key={p.day} className="px-1 py-0.5 text-right">
                  <Count n={s.counts[i]} pick={cellPick(report, s, i)} picked={picked} onPick={onPick} />
                </td>
              ))}
              {noDate ? (
                <td className="px-1 py-0.5 text-right">
                  <Count n={s.no_date} pick={cellPick(report, s, null)} picked={picked} onPick={onPick} />
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── The records behind one count ───────────────────────────────────────────

function Records({ pick, query, takePress, onClose }: { pick: FlowPick; query: FunnelQuery; takePress: () => boolean; onClose: () => void }) {
  const [pages, setPages] = useState<FlowRecords[]>([]);
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  // Each press that asks again says "loading" itself.
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [message, setMessage] = useState("");
  const head = useRef<HTMLHeadingElement | null>(null);
  // A press of the chart opens this below it, so the list comes into view and takes the focus.
  useEffect(() => {
    if (!takePress()) return;
    head.current?.focus({ preventScroll: true });
    head.current?.scrollIntoView({ block: "nearest" });
  }, [takePress]);
  useEffect(() => {
    const ctl = new AbortController();
    getFlowRecords(query, pick, page, ctl.signal)
      .then((got) => {
        setPages((all) => [...all.filter((p) => p.page !== got.page), got]);
        setState("ready");
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return;
        const err = e instanceof CrmError ? e : null;
        setMessage(flowError(err?.status, err?.message ?? ""));
        setState("error");
      });
    return () => ctl.abort();
    // The key of this component, and the one of the body, hold `pick` and `query`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, attempt]);
  const rows: FlowRecord[] = pages.flatMap((p) => p.rows);
  const total = pages[0]?.total ?? 0;
  return (
    <div className="rounded-lg border border-border bg-background p-2" data-flow-records="">
      <div className="flex items-start justify-between gap-2 px-2 pb-1">
        <h3 ref={head} tabIndex={-1} className="min-w-0 break-words rounded py-1 text-xs font-medium text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {pick.label}
        </h3>
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </div>
      {state === "error" ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 p-2">
          <p className="min-w-0 flex-1 text-xs text-foreground">{message}</p>
          <Button variant="secondary" size="sm" onClick={() => { setState("loading"); setAttempt((n) => n + 1); }}>
            Try again
          </Button>
        </div>
      ) : state === "loading" && rows.length === 0 ? (
        <SkeletonRows count={3} label="Reading the records" />
      ) : rows.length === 0 ? (
        <Empty>No record is here now.</Empty>
      ) : null}
      {rows.length > 0 ? (
        <>
          <ul className="divide-y divide-border">
            {rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-2 py-1.5 text-xs">
                <a
                  href={recordHref(r)}
                  onClick={(e) => pushOnPlainClick(e, recordHref(r))}
                  className="min-w-0 break-words font-medium text-primary hover:underline"
                >
                  {r.name || "No name"}
                </a>
                <span className="text-muted-foreground">
                  Now in {r.stage}
                  {r.deal_name ? ` · deal ${r.deal_name}` : ""}
                </span>
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between gap-2 px-2 pt-2 text-xs text-muted-foreground">
            <span>
              {rows.length} of {total}
            </span>
            {rows.length < total && state !== "error" ? (
              <Button variant="secondary" size="sm" loading={state === "loading"} onClick={() => { setState("loading"); setPage((n) => n + 1); }}>
                Show more
              </Button>
            ) : null}
          </div>
        </>
      ) : null}
    </div>
  );
}
