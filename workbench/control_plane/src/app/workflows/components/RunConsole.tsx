"use client";

/**
 * The run console — streaming per-node events during a test run (RFC §5.1),
 * plus the run-history list. Events arrive over the SSE relay
 * (/api/workflows/runs/[runId]/stream). Clicking a history row drills into
 * that run (spec F9): its recorded node_results replace the console feed and
 * are painted onto the canvas via onPaintRun.
 */

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { useEffect, useRef, useState } from "react";
import { getRun, listRuns } from "../lib/api";
import type { NodeResult, RunDetail, RunEvent, RunSummary } from "../lib/types";

const STATUS_ICON = (status?: string) => {
  if (status === "running")
    return <Icon name="Loader2" className="w-3.5 h-3.5 text-primary animate-spin" />;
  if (status === "ok" || status === "succeeded")
    return <Icon name="CheckCircle2" className="w-3.5 h-3.5 text-success" />;
  if (status === "error" || status === "failed")
    return <Icon name="XCircle" className="w-3.5 h-3.5 text-destructive" />;
  if (status === "waiting" || status === "paused")
    return <Icon name="PauseCircle" className="w-3.5 h-3.5 text-warning" />;
  return <Icon name="Circle" className="w-3 h-3 text-muted-foreground" />;
};

/**
 * The words of a run error. The idle end of a WhatsApp conversation is a code
 * (`TIMED_OUT` in `conversation.py`, WB-46b), and each other error is text.
 */
export function runErrorText(error: string | null | undefined): string {
  return error === "timed_out" ? "Timed out" : (error ?? "");
}

/** True for a step that a safe test did not run (`test_stub`, engine/safe.py). */
export function didNotRun(output: unknown): boolean {
  return !!output && typeof output === "object" && (output as Record<string, unknown>).test_stub === true;
}

/**
 * How a safe test treated a step: it ran, it gave its sample data (FO-61b), or
 * it gave no data. The mark of the sample data is beside the output, so it comes
 * first, and no data of the member can look like a mark.
 */
export function safeStep(
  step: { output?: unknown; sample_data?: boolean } | undefined,
  safe: boolean,
): "ran" | "sample" | "no data" {
  if (!safe || !step) return "ran";
  if (step.sample_data === true) return "sample";
  return didNotRun(step.output) ? "no data" : "ran";
}

/** The status to show: a step that a safe test did not run is "skipped", never "ok". */
export function shownStatus(
  step: { status?: string; output?: unknown; sample_data?: boolean } | undefined,
  safe: boolean,
): string | undefined {
  return safeStep(step, safe) === "ran" ? step?.status : "skipped";
}

/** What the console says of a step. */
const SAFE_STEP_WORDS = {
  sample: "did not run in this safe test, and gave its sample data",
  "no data": "did not run in this safe test",
};

/** The live events of a safe test, with the "no data" marks that only the run detail holds. */
export function withNoData(events: RunEvent[], detail: RunDetail): RunEvent[] {
  return events.map((ev) => {
    const marks = ev.node_id ? detail.node_results[ev.node_id]?.no_data_from : undefined;
    return marks ? { ...ev, no_data_from: marks } : ev;
  });
}

/** What a safe test says at its end. */
export function safeTestWords(status: string | undefined): string {
  if (status === "succeeded") return "Safe test done. Nothing was sent.";
  if (status === "failed") return "Safe test stopped. Nothing was sent.";
  return `safe test ${status ?? ""}`.trim();
}

/** A recorded run's node_results, replayed in console-event shape. */
function eventsFromDetail(detail: RunDetail): RunEvent[] {
  return [
    ...Object.entries(detail.node_results).map(([nodeId, r]) => ({
      event: "node" as const,
      node_id: nodeId,
      status: r.status,
      output: r.output,
      error: r.error,
      duration_ms: r.duration_ms,
      no_data_from: r.no_data_from,
      sample_data: r.sample_data,
    })),
    {
      event: "run" as const,
      status: detail.status,
      error: detail.error ?? undefined,
    },
  ];
}

export default function RunConsole({
  workflowId,
  events,
  running,
  collapsed,
  onToggle,
  onPaintRun,
  safe = false,
  onRunAgain,
  canRunAgain = true,
  starting = false,
  note = null,
  stepNames = {},
}: {
  workflowId: string;
  events: RunEvent[];
  running: boolean;
  collapsed: boolean;
  onToggle: () => void;
  onPaintRun?: (results: Record<string, NodeResult> | null, safe?: boolean) => void;
  /** The live run is a safe test. */
  safe?: boolean;
  /** Runs the draft as a safe test, with the stored input of a past run. */
  onRunAgain?: (runId: string) => void;
  /** False while a test starts or runs. */
  canRunAgain?: boolean;
  /** A test was pressed, and its run has not begun. */
  starting?: boolean;
  /** What the page could not read of the live run. */
  note?: string | null;
  /** The name of each step on the canvas, by its id. */
  stepNames?: Record<string, string>;
}) {
  const [tab, setTab] = useState<"console" | "history">("console");
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [inspected, setInspected] = useState<RunDetail | null>(null);
  const [inspectLoading, setInspectLoading] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  /** The number of the newest drill-in. A new test makes each older answer void. */
  const inspectSeq = useRef(0);
  const testing = starting || running;
  const stepName = (stepId?: string) => (stepId && stepNames[stepId]) || stepId;

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events, note]);

  /* eslint-disable react-hooks/set-state-in-effect */
  // A new test takes over the console + canvas from its press — drop the
  // drill-in, and a late answer of one: a past safe test must never cover a
  // real run with "Nothing was sent".
  useEffect(() => {
    if (!testing) return;
    inspectSeq.current += 1;
    setInspected(null);
    setInspectLoading(null);
  }, [testing]);

  useEffect(() => {
    if (tab !== "history" || collapsed) return;
    let cancelled = false;
    setHistoryLoading(true);
    listRuns(workflowId)
      .then((rows) => {
        if (!cancelled) setHistory(rows);
      })
      .catch(() => {
        if (!cancelled) setHistory([]);
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tab, collapsed, workflowId, running]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const inspectRun = (run: RunSummary) => {
    if (!canRunAgain || testing || inspectLoading) return;
    const seq = ++inspectSeq.current;
    setInspectLoading(run.id);
    getRun(run.id)
      .then((detail) => {
        if (inspectSeq.current !== seq) return;
        setInspected(detail);
        setTab("console");
        onPaintRun?.(detail.node_results, detail.run_mode === "safe");
      })
      .catch(() => {
        /* row stays as-is; the run may have been pruned */
      })
      .finally(() => {
        if (inspectSeq.current === seq) setInspectLoading(null);
      });
  };

  const clearInspection = () => {
    setInspected(null);
    onPaintRun?.(null);
  };

  const shownEvents = inspected ? eventsFromDetail(inspected) : events;
  const shownSafe = inspected ? inspected.run_mode === "safe" : safe;

  return (
    <div
      className={`border-t border-border shrink-0 flex flex-col bg-card/50 ${
        collapsed ? "h-9" : "h-48"
      } tech-transition`}
    >
      <div className="flex items-center gap-1 px-3 h-9 shrink-0">
        <button
          onClick={() => setTab("console")}
          className={`text-[11px] px-2 py-1 rounded-md tech-transition ${
            tab === "console"
              ? "bg-secondary text-foreground font-medium"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          Run console
        </button>
        <button
          onClick={() => setTab("history")}
          className={`text-[11px] px-2 py-1 rounded-md tech-transition flex items-center gap-1 ${
            tab === "history"
              ? "bg-secondary text-foreground font-medium"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Icon name="History" className="w-3 h-3" />
          History
        </button>
        {running && (
          <span className="flex items-center gap-1.5 text-[10px] text-primary ml-2">
            <Icon name="Loader2" className="w-3 h-3 animate-spin" />
            running
          </span>
        )}
        <Button variant="ghost" size="icon-xs" radius="keep" layout="" onClick={onToggle} title={collapsed ? "Expand console" : "Collapse console"} className="ml-auto rounded-md">
          {collapsed ? (
            <Icon name="ChevronUp" className="w-4 h-4" />
          ) : (
            <Icon name="ChevronDown" className="w-4 h-4" />
          )}
        </Button>
      </div>

      {!collapsed && tab === "console" && (
        <div className="flex-1 overflow-y-auto scrollbar-thin px-3 pb-2 font-mono text-[11px] space-y-1">
          {inspected && (
            <div className="flex flex-wrap items-center gap-2 sticky top-0 bg-card/95 py-1 border-b border-border/50 font-sans">
              <Icon name="History" className="w-3 h-3 text-muted-foreground" />
              <span className="text-muted-foreground">
                Recorded run · v{inspected.version} · {inspected.trigger_kind}
                {inspected.started_at
                  ? ` · ${new Date(inspected.started_at).toLocaleString()}`
                  : ""}
              </span>
              {inspected.run_mode === "safe" && <Badge tone="info">Safe test</Badge>}
              {onRunAgain && (
                <Button variant="ghost" size="none" radius="keep" layout="flex items-center" disabled={!canRunAgain} onClick={() => onRunAgain(inspected.id)} title="Runs the draft as a safe test with the input of this run. Nothing is sent." className="ml-auto gap-1 text-[10px] px-1.5 py-0.5 rounded-md">
                  <Icon name="RotateCcw" className="w-3 h-3" />
                  Run again safely
                </Button>
              )}
              <Button variant="ghost" size="none" radius="keep" layout="flex items-center" onClick={clearInspection} className="gap-1 text-[10px] px-1.5 py-0.5 rounded-md">
                <Icon name="X" className="w-3 h-3" />
                back to live
              </Button>
            </div>
          )}
          {shownEvents.length === 0 && (
            <p className="text-muted-foreground">
              Press <span className="text-foreground">Test ▸</span> to run the
              draft for real with sample trigger data — each node streams its status and
              output here. <span className="text-foreground">Safe test</span>{" "}
              sends nothing: it runs only the data steps. Click a run in{" "}
              <span className="text-foreground">History</span> to replay its
              recorded results onto the canvas.
            </p>
          )}
          {shownEvents.map((ev, i) => {
            const how = safeStep(ev, shownSafe);
            return (
            <div key={i} className="flex items-start gap-2">
              <span className="mt-px shrink-0">{STATUS_ICON(shownStatus(ev, shownSafe))}</span>
              {ev.event === "run" ? (
                <span className="text-foreground font-medium">
                  {shownSafe ? safeTestWords(ev.status) : `run ${ev.status}`}
                  {ev.error ? ` — ${runErrorText(ev.error)}` : ""}
                </span>
              ) : (
                <span className="min-w-0">
                  <span className="text-foreground">{stepName(ev.node_id)}</span>{" "}
                  <span className="text-muted-foreground">
                    {how === "ran" ? ev.status : SAFE_STEP_WORDS[how]}
                  </span>
                  {typeof ev.duration_ms === "number" && how === "ran" && (
                    <span className="text-muted-foreground">
                      {" "}
                      · {ev.duration_ms}ms
                    </span>
                  )}
                  {ev.error && (
                    <span className="text-destructive"> — {ev.error}</span>
                  )}
                  {!!ev.no_data_from?.length && (
                    <span className="text-warning">
                      {" "}
                      — no data from {ev.no_data_from.map(stepName).join(", ")}, so this result may differ in a real run
                    </span>
                  )}
                  {ev.output !== undefined && ev.status === "ok" && how !== "no data" && (
                    <span className="text-muted-foreground break-all">
                      {" "}
                      → {JSON.stringify(ev.output).slice(0, 400)}
                    </span>
                  )}
                </span>
              )}
            </div>
            );
          })}
          {note && !inspected && (
            <p role="status" className="font-sans text-warning">
              {note}
            </p>
          )}
          <div ref={endRef} />
        </div>
      )}

      {!collapsed && tab === "history" && (
        <div className="flex-1 overflow-y-auto scrollbar-thin px-3 pb-2">
          {historyLoading && (
            <div className="flex justify-center py-4">
              <Icon name="Loader2" className="w-4 h-4 animate-spin text-muted-foreground" />
            </div>
          )}
          {!historyLoading && history.length === 0 && (
            <p className="text-[11px] text-muted-foreground">No runs yet.</p>
          )}
          {!historyLoading &&
            history.map((run) => (
              <button
                key={run.id}
                onClick={() => inspectRun(run)}
                disabled={!canRunAgain || testing || inspectLoading !== null}
                title="Inspect this run — paints its node results onto the canvas"
                className="w-full flex items-center gap-2 py-1 text-[11px] border-b border-border/50 last:border-0 text-left hover:bg-secondary/50 tech-transition disabled:opacity-60 rounded-sm px-1 -mx-1"
              >
                {inspectLoading === run.id ? (
                  <Icon name="Loader2" className="w-3.5 h-3.5 animate-spin text-muted-foreground" />
                ) : (
                  STATUS_ICON(run.status)
                )}
                <span className="text-foreground">{run.trigger_kind}</span>
                <span className="text-muted-foreground">v{run.version}</span>
                {run.run_mode === "safe" && <Badge tone="info">Safe test</Badge>}
                <span className="text-muted-foreground truncate">
                  {runErrorText(run.error)}
                </span>
                <span className="ml-auto text-muted-foreground shrink-0">
                  {run.started_at
                    ? new Date(run.started_at).toLocaleString()
                    : ""}
                </span>
              </button>
            ))}
        </div>
      )}
    </div>
  );
}
