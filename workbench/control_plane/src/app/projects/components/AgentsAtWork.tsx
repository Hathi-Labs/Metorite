"use client";

/**
 * Projects · Agents at work (WS-AGA AGA-8, `agents_view.md` §6).
 *
 * Reading this as: a lens of the project board, not a canvas. It takes the
 * place of the board while it is on, under the same project header. One row
 * for each agent the member may see: its name, its state, its last run and
 * when it ran. Its neighbour is the board it replaces, and it reads like the
 * Needs attention list beside it.
 *
 * ⚠️ **Read only.** No control acts on an agent. The gateway decides which
 * agents a member sees (D12), and this file draws the rows it gets.
 *
 * ⚠️ **Dark means absent.** While the read answers 404, 401 or 403, the
 * toggle and the section draw nothing at all.
 *
 * ⚠️ **Withdrawn from the surface** (AMR-21, task 4379). The page mounts no
 * part of the lens. The Agents tab is the one door. `useAgentMap` and
 * `usePhone` here still serve that tab.
 *
 * It extends the Agents panel of SW-8 and SW-51 when they land. Until then it
 * is a minimal section of Projects. The chips come from `statusAccent.ts`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { relativeTime } from "@/lib/taskCard";

import Icon from "@/components/Icon";
import { ModeSwitch, type ModeOption } from "@/components/ModeSwitch";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";

import { type AgentMapQuery, type MapDetail, agentMapApi, agentRecentRunsApi, agentsOverviewApi, mapReadQuery } from "../lib/api";
import { type AgentMap, type AgentMapRead, LIST_LABEL, MAP_LABEL, MAP_RESPONSE_MARK, SWITCH_LABEL } from "../lib/agentMap";
import { AgentMapView } from "./AgentMapView";
import {
  type AgentAtWork,
  type AgentRunsRead,
  type AgentsAtWorkRead,
  RUNS_EMPTY_COPY,
  RUNS_ERROR_COPY,
  RUNS_TITLE,
  RUNS_TRUNCATED_COPY,
  RUNS_UNAVAILABLE_COPY,
  runTimeWord,
  EMPTY_COPY,
  ERROR_COPY,
  SECTION_TITLE,
  TRUNCATED_COPY,
  lastRunLine,
  outcomeWord,
  outcomeChip,
  outcomeIcon,
  runsWord,
  stateChip,
  stateIcon,
  stateWord,
} from "../lib/agentsAtWork";

/** One read of the overview, when the page opens. */
export function useAgentsAtWork(): AgentsAtWorkRead {
  const [read, setRead] = useState<AgentsAtWorkRead>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    agentsOverviewApi
      .read()
      .then((overview) => {
        if (live) setRead(overview ? { kind: "ready", overview } : { kind: "dark" });
      })
      .catch(() => {
        if (live) setRead({ kind: "error" });
      });
    return () => {
      live = false;
    };
  }, []);
  return read;
}

/** The Map re-reads every 30 s while the page is visible, and on focus. */
export const MAP_REFRESH_MS = 30_000;

/**
 * One refresh of the map read: exactly ONE call (AMR-7). Active reads the
 * summary and All reads the tree, never both. `read` is the seam, so a test
 * counts the calls.
 */
export function refreshMap(
  detail: MapDetail,
  opts: { showQuiet?: boolean; projectId?: string },
  read: MapReader = agentMapApi.read,
): Promise<AgentMap | null> {
  return read(mapReadQuery(detail, opts));
}

/** The answer of one refresh: the read, and whether the tree failed and the summary stands in. */
export interface MapRefresh {
  read: Extract<AgentMapRead, { kind: "ready" | "dark" | "error" }>;
  treeFailed: boolean;
}

/**
 * One refresh of the map read (AMR-7). The pure decision of the effect of
 * `useAgentMap`, so a test runs it with a mock `read` and counts the calls.
 *
 * - One call for each refresh: the summary under Active, the tree under All.
 * - A tree read that fails (an error, never a dark answer) on a FRESH load makes
 *   ONE summary read, which stands in for it (`treeFailed`).
 * - A tick whose tree read fails while a good tree is on screen does not fall
 *   back: it answers an error, so the hook keeps the good tree, and the next
 *   tick reads the tree again.
 * - While the tree failed, a tick reads the summary only. A load that is not a
 *   tick (`fresh`: the first read, a new choice, or "Read again") tries the
 *   tree again.
 */
export async function runMapRefresh(
  want: MapDetail,
  opts: { showQuiet?: boolean; projectId?: string },
  read: MapReader,
  { fresh, treeFailed }: { fresh: boolean; treeFailed: boolean },
): Promise<MapRefresh> {
  const first: MapDetail = want === "tree" && !fresh && treeFailed ? "summary" : want;
  try {
    const map = await refreshMap(first, opts, read);
    return { read: map ? { kind: "ready", map } : { kind: "dark" }, treeFailed: first !== want };
  } catch {
    // Only a fresh load falls back. A failed tick keeps the tree on screen.
    if (first !== "tree" || !fresh) return { read: { kind: "error" }, treeFailed: false };
  }
  try {
    const map = await refreshMap("summary", opts, read);
    return { read: map ? { kind: "ready", map } : { kind: "dark" }, treeFailed: map !== null };
  } catch {
    return { read: { kind: "error" }, treeFailed: false };
  }
}

/** One read of the map seam. A test gives a mock. */
export type MapReader = (query: AgentMapQuery) => Promise<AgentMap | null>;

/**
 * True when a tick of the poll reads: the page shows, the read is not dark or
 * failed, and no fresh load of the current choice is still in flight. A stale
 * map reads "ready", so without `freshPending` a slow fresh load would get a
 * second request from a tick.
 */
export function tickReads(kind: AgentMapRead["kind"], visible: boolean, freshPending = false): boolean {
  return visible && !freshPending && kind !== "dark" && kind !== "error";
}

/**
 * The read that the hook returns for the state it holds. A read of another
 * project is loading, so a project never shows under the map of the last one.
 * AMR-7: a read of the same project for another choice of Active or All keeps
 * the last settled map, marked `stale`, until the new answer lands.
 */
export function shownRead(
  state: { project: string; detail: MapDetail; read: AgentMapRead; treeFailed: boolean },
  want: { enabled: boolean; project: string; detail: MapDetail },
): AgentMapRead {
  if (!want.enabled || state.project !== want.project) return { kind: "loading" };
  if (state.detail !== want.detail) {
    return state.read.kind === "ready" ? { kind: "ready", map: state.read.map, stale: true } : { kind: "loading" };
  }
  if (state.read.kind === "ready" && state.treeFailed) return { ...state.read, treeFailed: true };
  return state.read;
}

/**
 * The map read (WS-MCP SW-103). It reads once when `enabled` turns on, so the
 * switch knows if the map is dark. It re-reads each 30 s and on focus only
 * while `live` is on and the document is visible. No event stream.
 */
export function useAgentMap(
  enabled: boolean,
  live: boolean,
  showQuiet: boolean,
  projectId?: string,
  retry = 0,
  /**
   * AMR-4: the lenses read the summary, so a large fleet stays small on the wire.
   * AMR-7: under All they read the tree instead (`"tree"`), and never both.
   */
  summary: boolean | MapDetail = false,
  /** AMR-7: a mock of the seam, for a test. */
  reader: MapReader = agentMapApi.read,
): AgentMapRead {
  const detail: MapDetail = summary === true ? "summary" : summary === false ? "plain" : summary;
  const project = projectId ?? "";
  const [state, setState] = useState<{ project: string; detail: MapDetail; read: AgentMapRead; treeFailed: boolean }>({
    project,
    detail,
    read: { kind: "loading" },
    treeFailed: false,
  });
  const read = shownRead(state, { enabled, project, detail });
  // Polls stop once the read is dark or failed: nothing is drawn, so nothing refreshes.
  const kindRef = useRef<AgentMapRead["kind"]>("loading");
  kindRef.current = read.kind;
  // Whether the tree of this read failed, so a tick reads the summary in its place.
  const failedRef = useRef(false);
  const failedNow = state.project === project && state.detail === detail && state.treeFailed;
  useEffect(() => {
    failedRef.current = failedNow;
  }, [failedNow]);
  const load = useCallback(
    (alive: () => boolean, fresh: boolean): Promise<void> =>
      runMapRefresh(detail, { showQuiet, projectId }, reader, { fresh, treeFailed: failedRef.current }).then((got) => {
        // The mark of the AMR-4 timing: from the answer to the first drawn overview.
        if (detail !== "plain" && got.read.kind === "ready") {
          performance.clearMarks(MAP_RESPONSE_MARK);
          performance.mark(MAP_RESPONSE_MARK);
        }
        if (!alive()) return;
        setState((old) =>
          // A failed refresh keeps the map of this read on screen.
          got.read.kind === "error" && old.project === project && old.detail === detail && old.read.kind === "ready"
            ? old
            : { project, detail, read: got.read, treeFailed: got.treeFailed },
        );
      }),
    [showQuiet, projectId, project, detail, reader],
  );
  useEffect(() => {
    if (!enabled) return;
    let on = true;
    const alive = () => on;
    // The fresh load of this choice. Until it settles, no tick reads.
    let freshPending = true;
    void load(alive, true).finally(() => {
      freshPending = false;
    });
    if (!live) {
      return () => {
        on = false;
      };
    }
    const refresh = () => {
      if (tickReads(kindRef.current, document.visibilityState === "visible", freshPending)) void load(alive, false);
    };
    const timer = window.setInterval(refresh, MAP_REFRESH_MS);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      on = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [enabled, live, load, retry]);
  return read;
}

/** True below 640 px, the width where the outline takes the place of the canvas. */
export function usePhone(): boolean {
  const [phone, setPhone] = useState(false);
  useEffect(() => {
    const mql = window.matchMedia("(max-width: 639px)");
    const sync = () => setPhone(mql.matches);
    sync();
    mql.addEventListener("change", sync);
    return () => mql.removeEventListener("change", sync);
  }, []);
  return phone;
}

type AgentsMode = "list" | "map";
const MODES: readonly ModeOption<AgentsMode>[] = [
  { id: "list", icon: "List", label: LIST_LABEL },
  { id: "map", icon: "Network", label: MAP_LABEL },
];

/** One read of the last runs of one agent, when its list opens. */
export function useAgentRuns(agentKey: string): AgentRunsRead {
  const [read, setRead] = useState<AgentRunsRead>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    agentRecentRunsApi
      .read(agentKey)
      .then((runs) => {
        if (live) setRead(runs ? { kind: "ready", runs } : { kind: "unavailable" });
      })
      .catch(() => {
        if (live) setRead({ kind: "error" });
      });
    return () => {
      live = false;
    };
  }, [agentKey]);
  return read;
}

const CHIP = "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium";

/** The last runs of one agent. Lean rows: no trace, which stays executive-only. */
export function AgentRunsView({ read, nowMs = Date.now() }: { read: AgentRunsRead; nowMs?: number }) {
  return (
    <div data-agent-runs="" aria-label={RUNS_TITLE} className="basis-full pt-1">
      {read.kind === "loading" ? (
        <Skeleton className="h-6 w-full" />
      ) : read.kind === "error" ? (
        <p role="alert" className="text-xs text-foreground">
          {RUNS_ERROR_COPY}
        </p>
      ) : read.kind === "unavailable" ? (
        <p className="text-xs text-muted-foreground">{RUNS_UNAVAILABLE_COPY}</p>
      ) : read.runs.runs.length === 0 ? (
        <p className="text-xs text-muted-foreground">{RUNS_EMPTY_COPY}</p>
      ) : (
        <>
          <ul className="divide-y divide-border">
            {read.runs.runs.map((run) => (
              <li
                key={run.id}
                data-agent-run={run.id}
                className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-1 text-xs"
              >
                <span className={`${CHIP} ${outcomeChip(run.state)}`}>{outcomeWord(run.state)}</span>
                <span className="text-muted-foreground">
                  {run.started_at ? relativeTime(run.started_at, nowMs) : "Not started"}
                </span>
                <span className="tabular-nums text-muted-foreground">{runTimeWord(run.run_seconds)}</span>
                {run.task ? <span className="min-w-0 flex-1 truncate text-foreground">{run.task.title}</span> : null}
                {run.error ? (
                  <span data-agent-run-error="" className="basis-full text-foreground">
                    {run.error.what}
                    {run.error.next_step ? ` ${run.error.next_step}` : ""}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
          {read.runs.truncated ? (
            <p className="pt-1 text-xs text-muted-foreground">{RUNS_TRUNCATED_COPY}</p>
          ) : null}
        </>
      )}
    </div>
  );
}

function AgentRuns({ agentKey, nowMs }: { agentKey: string; nowMs: number }) {
  return <AgentRunsView read={useAgentRuns(agentKey)} nowMs={nowMs} />;
}

function AgentRow({ agent, nowMs }: { agent: AgentAtWork; nowMs: number }) {
  const [open, setOpen] = useState(false);
  const outcome = agent.last_run?.state ?? "";
  const glyph = outcomeIcon(outcome);
  return (
    <li
      data-agent-row={agent.key}
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-3 py-2"
    >
      <div className="min-w-0 flex-1 basis-48">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate text-sm font-medium text-foreground">{agent.name}</span>
          {agent.label ? (
            <span className="text-xs text-muted-foreground">{agent.label}</span>
          ) : null}
        </div>
        {agent.job ? (
          <p className="truncate text-xs text-muted-foreground">{agent.job}</p>
        ) : null}
        {agent.last_error ? (
          <p data-agent-error="" className="mt-1 text-xs text-foreground">
            {agent.last_error.what}
            {agent.last_error.next_step ? ` ${agent.last_error.next_step}` : ""}
          </p>
        ) : null}
      </div>
      <span
        data-agent-state={agent.state}
        className={`${CHIP} w-40 justify-center ${stateChip(agent.state)}`}
      >
        <Icon name={stateIcon(agent.state)} size={12} />
        {stateWord(agent.state)}
      </span>
      <div className="flex w-44 flex-col items-start gap-0.5 text-xs text-muted-foreground">
        {agent.last_run && outcome.trim().toLowerCase() === "failed" ? (
          <span data-agent-last-run="" className={`${CHIP} ${outcomeChip(outcome)}`}>
            {glyph ? <Icon name={glyph} size={12} /> : null}
            {lastRunLine(agent.last_run, nowMs)}
          </span>
        ) : (
          <span data-agent-last-run="">{lastRunLine(agent.last_run, nowMs)}</span>
        )}
        <span className="tabular-nums">{runsWord(agent.runs)}</span>
        <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? "Hide runs" : RUNS_TITLE}
        </Button>
      </div>
      {open ? <AgentRuns agentKey={agent.key} nowMs={nowMs} /> : null}
    </li>
  );
}

export interface AgentsAtWorkViewProps {
  read: AgentsAtWorkRead;
  onBack?: () => void;
  nowMs?: number;
  /** Opens a task on the board. Without it the Map links to the task page. */
  onOpenTask?: (taskId: string) => void;
  /** A test passes the map read, and the view does not fetch. */
  mapRead?: AgentMapRead;
  /** The mode on first draw. */
  initialMode?: AgentsMode;
}

/** The section. It draws nothing while the feature is dark. */
export function AgentsAtWorkView({
  read,
  onBack,
  nowMs = Date.now(),
  onOpenTask,
  mapRead,
  initialMode = "list",
}: AgentsAtWorkViewProps) {
  const [mode, setMode] = useState<AgentsMode>(initialMode);
  const [showQuiet, setShowQuiet] = useState(false);
  const phone = usePhone();
  const fetched = useAgentMap(!mapRead && read.kind === "ready", mode === "map", showQuiet);
  const map = mapRead ?? fetched;
  if (read.kind === "dark") return null;
  // Dark means absent: no switch until the map read answers, and none when it answers 404, 401 or 403.
  const mapOn = read.kind === "ready" && map.kind === "ready";
  const showMap = mapOn && mode === "map";
  return (
    <section
      aria-label={SECTION_TITLE}
      data-agents-at-work=""
      className="flex min-h-0 flex-1 flex-col overflow-y-auto"
    >
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        <h2 className="text-sm font-semibold text-foreground">{SECTION_TITLE}</h2>
        {mapOn ? (
          <div className="ml-auto">
            <ModeSwitch modes={MODES} mode={mode} onPick={setMode} label={SWITCH_LABEL} />
          </div>
        ) : null}
        {onBack ? (
          <Button className={mapOn ? "" : "ml-auto"} size="sm" variant="ghost" onClick={onBack}>
            Back to the board
          </Button>
        ) : null}
      </div>
      {showMap ? (
        <AgentMapView
          read={map}
          showQuiet={showQuiet}
          onShowQuiet={setShowQuiet}
          phone={phone}
          onOpenTask={onOpenTask}
          nowMs={nowMs}
        />
      ) : read.kind === "loading" ? (
        <div className="space-y-2 p-3">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : read.kind === "error" ? (
        <p role="alert" data-agents-error="" className="p-3 text-sm text-foreground">
          {ERROR_COPY}
        </p>
      ) : read.overview.agents.length === 0 ? (
        <p data-agents-empty="" className="p-3 text-sm text-muted-foreground">
          {EMPTY_COPY}
        </p>
      ) : (
        <>
          <ul>
            {read.overview.agents.map((agent) => (
              <AgentRow key={agent.key} agent={agent} nowMs={nowMs} />
            ))}
          </ul>
          {read.overview.truncated ? (
            <p className="p-3 text-xs text-muted-foreground">{TRUNCATED_COPY}</p>
          ) : null}
        </>
      )}
    </section>
  );
}

export default AgentsAtWorkView;
