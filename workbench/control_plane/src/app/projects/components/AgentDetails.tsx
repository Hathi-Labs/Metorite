"use client";

/**
 * The Agents view · the details of a selection (WS-MCP AMR-1).
 *
 * The same body fills the side dock on a desktop and the bottom sheet on a
 * phone. A session shows its facts, its tasks and the run panel of the picked
 * task (`AgentRunPanel`). Every act on one run is a control of that panel:
 * Open session, the answer, the reply and Stop. The one act on the whole
 * session is "Release all runs" (SW-62 item 4, `AgentSessionRelease`).
 *
 * AMR-4 (§3.12.9): the runs and the sub-agents of the open session come from
 * its own read, and the sub-agents list by state with the done ones folded.
 *
 * AMR-6 (task 4205): the jobs of the session list under its sub-agents, each
 * with its kind, its state, its age and its link. So the dock holds the full
 * child tree of the agent.
 *
 * AMR-11 (task 4229): the picked task shows its work path, from Claimed to
 * Live, under the task rows (`workPath`, `AgentWorkPath`).
 *
 * AMR-20 (task 4374): the host chip of a card opens the card of its machine:
 * the host, its kind, its source and the sessions on it. The health of the
 * machine waits for the heartbeat read of SW-77b (task 4289) and the machine
 * card of SW-110 (task 3631), so it reads "Not reported".
 */
import { useContext, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { PersonAvatar } from "@/components/room/Identity";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { relativeTime } from "@/lib/taskCard";

import { type TaskRow, projectsApi } from "../lib/api";
import { ROOT_ID } from "../lib/agentGraph";
import {
  DISPATCHED_BY_LABEL,
  DISPATCHED_LABEL,
  OPEN_TASK_LABEL,
  contextPlace,
  sessionPlace,
} from "../lib/agentMap";
import {
  type LensContext,
  type LensModel,
  type LensPerson,
  type LensSession,
  LENS_STATES,
  STOPPED_WORD,
  sessionWord,
  compareSessions,
  countStates,
  downRows,
  jobRows,
  lensIcon,
  lensRun,
  lensWord,
  lookState,
  personSessions,
  sessionLine,
  subRows,
  waitNow,
} from "../lib/agentLenses";
import { isJobRow, reconcileJobs } from "../lib/agentDownstream";
import { machineOfSession } from "../lib/agentMachines";
import { MODEL_ICON, NOT_REPORTED, hostKindIcon, hostKindWord, hostSourceSentence } from "../lib/agentPlace";
import { isActive } from "../lib/agentScale";
import {
  type MachineRef,
  NO_MACHINE_WORD,
  UNNAMED_TIP_WORDS,
  machineChip,
  machinePlace,
  machineNodeId,
  machineUnnamed,
  noMachineHint,
  namedMachines,
  sessionsOfChip,
  sessionsOfMachine,
  type TeamSpread,
  type WholeTree,
  teamSpread,
} from "../lib/agentTree";
import { elsewhereWords, teamCountWords, topologyChip } from "../lib/agentTeams";
import { waitingText } from "../lib/agentRuns";
import { WINDOW_ABOVE, sessionNodeId } from "../lib/agentScale";
import type { SessionRead } from "../lib/agentSessionReads";
import { useWindowedList } from "../lib/windowedList";
import { workPath } from "../lib/agentWorkPath";
import { AgentJobs } from "./AgentJobs";
import { AgentRunPanel } from "./AgentRunPanel";
import { AgentSessionRelease } from "./AgentSessionRelease";
import { MachineRecords, MachineRowsList, PausedLimitChip, STATE_PILL, StatePill, pressKeys } from "./AgentSessionCard";
import { AgentSubagents } from "./AgentSubagents";
import { type MachineState, NOT_IN_USE_COPY, STOPPED_AGENTS, STOPPED_AGENTS_COPY, downOf, maySetAside, stateOf, stoppedWith } from "../lib/machineStates";
import { AgentWorkPath } from "./AgentWorkPath";
import { MachineDownWords, MachineUseButton } from "./MachineDown";

export const EVERYONE = "Everyone";

/** What the dock or the sheet shows. */
export type LensSelection =
  | { kind: "session"; id: string }
  | { kind: "person"; person: string }
  /** The root of the map: one person, or everyone with "". */
  | { kind: "root"; person: string }
  /**
   * AMR-5b: an orchestrator outside the project. It is no session, so the view
   * never reads `session=` for it (under `project_id`, that read is empty).
   */
  | { kind: "context"; id: string }
  /**
   * AMR-20: the machine of a host chip. `key` is the key of THE machine
   * grouping (`machineChip`), and `from` is the card whose chip opened it.
   * AMR-20d: `person` is set when a machine node or a machine row opened it.
   * The card then shows the agents of that person on that machine, as the node does.
   */
  | { kind: "machine"; key: string; from: string; person?: string };

/** AMR-20: the selection that the host chip of a card opens: the machine of that card. */
export function machineSelection(s: Pick<LensSession, "id" | "host" | "hostKind" | "hostSource">): LensSelection {
  return { kind: "machine", key: machineChip(s).key, from: s.id };
}

/**
 * AMR-20d (task 4597). The selection that a machine node of the canvas, or a
 * machine row of the desktop List, opens: the machine card of that person.
 * `null` for a machine with no session.
 */
export function machineNodeSelection(person: string, sessions: readonly Pick<LensSession, "id" | "host" | "hostKind" | "hostSource">[]): LensSelection | null {
  const first = sessions[0];
  return first ? { kind: "machine", key: machineChip(first).key, from: first.id, person } : null;
}

/**
 * AMR-20d. The sessions of the machine card. A card that a machine node opened
 * reads the sessions of the map (`mapSessions`) of its person, so its count is
 * the count of the node. A card that a host chip opened reads every session of
 * the model on that machine.
 */
export function machineCardSessions(
  model: LensModel,
  selection: Extract<LensSelection, { kind: "machine" }>,
  mapSessions?: readonly LensSession[] | null,
): LensSession[] {
  // MCAP-2 (task 4398): a machine is one member on one label (B6). A card that a host chip opened
  // holds the agents of the member of that card, so it counts what the hover card and the Machines panel count.
  const person = machinePerson(model, selection);
  if (person === null) return [];
  return sessionsOfChip(selection.person ? (mapSessions ?? model.sessions) : model.sessions, person, selection.key);
}

/** MCAP-2. The member of a machine selection: the person of a node, else the person of the card whose chip opened it. */
export function machinePerson(model: LensModel, selection: Extract<LensSelection, { kind: "machine" }>): string | null {
  return selection.person ?? model.byId.get(selection.from)?.person ?? null;
}

/**
 * The session that a selection reads with `session=`, or `null`. Only a session
 * is read. A context node is never read (AMR-5b).
 */
export function selectedSessionId(selection: LensSelection | null): string | null {
  return selection?.kind === "session" ? selection.id : null;
}

/** The node of the graph that a selection lights. */
export function selectionNodeId(selection: LensSelection | null): string | null {
  if (!selection) return null;
  if (selection.kind === "session") return `s:${selection.id}`;
  // AMR-20 review P3: the machine of a host chip has no node of its own, so this ring lights none.
  // MCAP-3: `selectionNodeIds` lights the nodes of its agents, while the Machines panel shows it.
  // AMR-20d: the machine card of a machine node lights that node.
  if (selection.kind === "machine") return selection.person ? machineNodeId(selection.person, selection.key) : null;
  if (selection.kind === "context") return `c:${selection.id}`;
  if (selection.kind === "root") return ROOT_ID;
  return `p:${selection.person}`;
}

/**
 * MCAP-3 (task 4490). The nodes that a selection lights as a set. A machine
 * selection lights the cards of its agents (`machineCardSessions`), and only while
 * the Machines panel shows that machine (`panelShows`). Any other selection
 * lights the one node of `selectionNodeId`, or none.
 */
export function selectionNodeIds(
  model: LensModel,
  selection: LensSelection | null,
  panelShows: boolean,
  picked?: MachineRef | null,
): ReadonlySet<string> {
  // AMR-20d: the machine card of a machine node lights the node and the agent cards of that person on it.
  // Every other node dims (`isDimmed`), as for a pick of the Machines panel.
  if (selection?.kind === "machine" && selection.person && !panelShows) {
    const person = selection.person;
    const on = sessionsOfChip(model.sessions, person, selection.key);
    return new Set([machineNodeId(person, selection.key), ...on.map((s) => sessionNodeId(s.id))]);
  }
  if (selection?.kind === "machine") {
    if (!panelShows) return new Set();
    // `picked`: the row of the panel. It lights the agents of that member on that label (B6),
    // so a padded or upper-case host still lights. Without it, the machine of the selection lights (MCAP-2: one match).
    const on = picked ? sessionsOfMachine(model.sessions, picked) : machineCardSessions(model, selection);
    return new Set(on.map((s) => sessionNodeId(s.id)));
  }
  const id = selectionNodeId(selection);
  return id ? new Set([id]) : new Set();
}

/** The title of a selection, or `null` when it left the map. */
export function selectionTitle(
  model: LensModel,
  selection: LensSelection,
  nameOf: (email: string) => string,
): string | null {
  if (selection.kind === "session") return model.byId.get(selection.id)?.name ?? null;
  if (selection.kind === "context") return model.contexts.find((c) => c.id === selection.id)?.name ?? null;
  if (selection.kind === "machine") {
    const on = machineCardSessions(model, selection);
    return on.length > 0 ? machineChip(on[0]).label : null;
  }
  if (selection.kind === "person") {
    return model.people.some((p) => p.person === selection.person) ? nameOf(selection.person) : null;
  }
  if (!selection.person) return model.sessions.length > 0 ? EVERYONE : null;
  return model.people.some((p) => p.person === selection.person) ? nameOf(selection.person) : null;
}

export interface DetailsProps {
  model: LensModel;
  selection: LensSelection;
  onSelect: (next: LensSelection) => void;
  onOpenTask: (taskId: string) => void;
  personLabels?: ReadonlyMap<string, string>;
  nameOf: (email: string) => string;
  nowMs: number;
  /** AMR-4: the read of the selected session. Absent: only the map rows draw. */
  read?: SessionRead;
  onRetryRead?: () => void;
  /** SW-62 item 4: the project in scope, for the release of a session. */
  projectId?: string;
  /** SW-62 item 4: reads the map again after a release of a session. */
  onReleased?: () => void;
  /**
   * AMR-20c: the sessions that the whole map shows. "Machines" of a person or
   * of the root then reads the set of their rollup. Absent under Active.
   */
  mapSessions?: readonly LensSession[] | null;
  /** AMR-20d: the tree that the whole map draws. The head of a team with no frame then names its team. */
  tree?: WholeTree | null;
  /** MCAP-6b: the machine states of the map, and who looks. The card of a machine that is down then offers its two acts. */
  machines?: readonly MachineState[];
  me?: string | null;
  admin?: boolean;
  onMachineChanged?: () => void;
}

/** AMR-20d: the term of the team of a head whose team spans machines. */
export const TEAM_TERM = "Team";

/** AMR-20d: "Pipeline · 4 agents · 1 here · 2 on other machines", the team fact of the dock. */
export function spreadTeamWords(spread: TeamSpread): string {
  return [topologyChip(spread.team), teamCountWords(spread.team), `${spread.here} here`, elsewhereWords(spread.elsewhere)].join(" · ");
}

/** The height of one session row and of one task row, in rem. A long list sums it. */
const SESSION_ROW_REM = 2.75;
const TASK_ROW_REM = 2.5;

function Fact({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[6.5rem_1fr] gap-2 text-sm">
      <dt className="text-muted-foreground">{term}</dt>
      <dd className="min-w-0 break-words text-foreground">{children}</dd>
    </div>
  );
}

function SessionList({
  sessions,
  nowMs,
  onSelect,
}: {
  sessions: readonly LensSession[];
  nowMs: number;
  onSelect: DetailsProps["onSelect"];
}) {
  const long = sessions.length > WINDOW_ABOVE;
  const { attach, start, end, before, after } = useWindowedList(long ? sessions.map(() => SESSION_ROW_REM) : []);
  const drawn = long ? sessions.slice(start, end) : sessions;
  const list = (
    <ul
      className={`divide-y divide-border ${long ? "" : "overflow-hidden rounded-lg border border-border"}`}
      style={long ? { paddingTop: `${before}rem`, paddingBottom: `${after}rem` } : undefined}
    >
      {drawn.map((s) => {
        const open = () => onSelect({ kind: "session", id: s.id });
        return (
          <li key={s.id} style={{ height: `${SESSION_ROW_REM}rem` }}>
            <div
              role="button"
              tabIndex={0}
              onClick={open}
              onKeyDown={pressKeys(open)}
              data-agent-detail-row={s.state}
              className="flex h-full min-w-0 cursor-pointer items-center gap-2 px-2.5 hover:bg-secondary"
            >
              <Icon
                name={lensIcon(lookState(s))}
                size={14}
                className={`shrink-0 ${s.state === "you" ? "text-warning" : "text-muted-foreground"}`}
                aria-label={sessionWord(s)}
                role="img"
              />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-sm font-medium text-foreground">{s.name}</span>
                <span className="truncate text-xs text-muted-foreground">{sessionLine(s, nowMs)}</span>
              </span>
              <PausedLimitChip limit={s.pausedLimit} />
              <span className="shrink-0 text-[11px] text-muted-foreground">{relativeTime(s.lastAt, nowMs)}</span>
            </div>
          </li>
        );
      })}
    </ul>
  );
  if (!long) return list;
  return (
    <div ref={attach} className="max-h-96 overflow-y-auto rounded-lg border border-border">
      {list}
    </div>
  );
}

/**
 * The tasks of one session. A session read gives up to 300 runs, so a long list
 * draws only the rows on screen.
 */
function TaskRows({
  runs,
  pickedId,
  askedOf,
  onPick,
  onOpenTask,
}: {
  runs: LensSession["runs"];
  pickedId: string | null;
  askedOf: string | null;
  onPick: (runId: string) => void;
  onOpenTask: (taskId: string) => void;
}) {
  const long = runs.length > WINDOW_ABOVE;
  const { attach, start, end, before, after } = useWindowedList(long ? runs.map(() => TASK_ROW_REM) : []);
  const list = (
    <ul
      className={`divide-y divide-border ${long ? "" : "overflow-hidden rounded-lg border border-border"}`}
      style={long ? { paddingTop: `${before}rem`, paddingBottom: `${after}rem` } : undefined}
    >
      {(long ? runs.slice(start, end) : runs).map((r) => (
        <li
          key={r.run_id}
          style={{ height: `${TASK_ROW_REM}rem` }}
          className="flex min-w-0 items-center gap-2 px-2.5"
          data-agent-task-row=""
        >
          <Button
            variant="text"
            size="none"
            selected={pickedId === r.run_id}
            onClick={() => onPick(r.run_id)}
            layout="flex min-w-0 flex-1 justify-start text-left"
          >
            <span className="truncate text-sm">
              {r.task_number === null ? "" : `#${r.task_number} `}
              {r.title}
            </span>
          </Button>
          <span className={`${STATE_PILL} ${lensRun(r, askedOf).chip}`}>{lensRun(r, askedOf).word}</span>
          <Button
            variant="ghost"
            size="icon-sm"
            icon="ArrowUpRight"
            aria-label={`${OPEN_TASK_LABEL}: ${r.title}`}
            title={OPEN_TASK_LABEL}
            onClick={() => onOpenTask(r.task_id)}
          />
        </li>
      ))}
    </ul>
  );
  if (!long) return list;
  return (
    <div ref={attach} className="max-h-96 overflow-y-auto rounded-lg border border-border" data-agent-task-window="">
      {list}
    </div>
  );
}

/** The run panel of one task. It reads the task, and the panel reads its run. */
function TaskRunPanel({ taskId, personLabels }: { taskId: string; personLabels?: ReadonlyMap<string, string> }) {
  const [read, setRead] = useState<{ id: string; task: TaskRow | null } | null>(null);
  useEffect(() => {
    let live = true;
    projectsApi
      .task(taskId)
      .then((task) => {
        if (live) setRead({ id: taskId, task });
      })
      .catch(() => {
        if (live) setRead({ id: taskId, task: null });
      });
    return () => {
      live = false;
    };
  }, [taskId]);
  if (read?.id !== taskId) return <Skeleton className="h-16 w-full" />;
  if (!read.task) {
    return (
      <p role="alert" className="text-xs text-foreground">
        The run of this task did not load. Open the task to see it.
      </p>
    );
  }
  return (
    <AgentRunPanel
      key={read.task.id}
      task={read.task}
      personLabels={personLabels}
      onTaskChanged={(fresh) => setRead({ id: taskId, task: fresh })}
    />
  );
}

/** The run that a session opens on: the one that asks, else the newest. */
export function firstRun(session: Pick<LensSession, "runs">): LensSession["runs"][number] | null {
  return session.runs.find((r) => r.state === "awaiting") ?? session.runs[0] ?? null;
}

function SessionDetails({ session, ...props }: DetailsProps & { session: LensSession }) {
  const { model, nameOf, nowMs, onSelect, onOpenTask, personLabels } = props;
  const spread = props.tree ? teamSpread(props.tree, session.id) : null;
  // The panel opens on the run that asks. The first choice stays, so a re-read
  // never swaps the panel (and a typed reply) under the member.
  const [picked, setPicked] = useState<string | null>(() => firstRun(session)?.run_id ?? null);
  const read = props.read;
  // AMR-4: the summary map holds one lead run. The read of the session holds each.
  const runs =
    read?.kind === "ready" && read.runs.length > 0
      ? [...read.runs].sort((a, b) => Number(a.quiet) - Number(b.quiet) || (a.age ?? 0) - (b.age ?? 0))
      : session.runs;
  const run = runs.find((r) => r.run_id === picked) ?? firstRun({ runs });
  const subs =
    read?.kind === "ready" ? subRows(read.children) : session.children.length > 0 ? subRows(session.children) : null;
  // AMR-6 (task 4205): every job of the session, open and ended, the most urgent first. No job folds here.
  // `session=` says Open for each open job, so a job of the tree keeps its tree state (`reconcileJobs`).
  const jobs = downRows(
    [],
    read?.kind === "ready" && read.jobs ? reconcileJobs(jobRows(read.jobs), session.jobRows) : session.jobRows,
    null,
  ).filter(isJobRow);
  const names = (ids: readonly string[]) => ids.flatMap((id) => model.byId.get(id) ?? []);
  const wait = waitNow(session, nowMs);
  const place = sessionPlace({
    host: session.host,
    host_kind: session.hostKind,
    host_source: session.hostSource,
    model: session.model,
  });
  const lanes = names(session.dispatched).sort(compareSessions);
  // AMR-11: the path of the picked task. Each name comes from a row of the read (the ONE `seen` text).
  const ready = read?.kind === "ready" ? read : null;
  const path = run
    ? workPath({
        run,
        holder: { name: session.name, role: ready?.role ?? null },
        children: ready ? ready.children : session.children,
        jobs: ready?.jobs ?? [],
        taskRuns: new Set(runs.filter((r) => r.task_id === run.task_id).map((r) => r.run_id)),
        handoffs: ready?.handoffs ?? [],
        nodeName: (id) => model.byId.get(id)?.name ?? model.contexts.find((c) => c.id === id)?.name ?? null,
        personName: nameOf,
        nowMs,
      })
    : null;
  return (
    <div className="flex flex-col gap-3" data-agent-details="session">
      <div className="flex flex-wrap items-center gap-1.5">
        <StatePill state={session.state} stopped={session.stopped} />
        <PausedLimitChip limit={session.pausedLimit} />
        <span className="text-xs text-muted-foreground">
          {nameOf(session.person)} · {session.client}
        </span>
      </div>
      <dl className="flex flex-col gap-1.5">
        {spread ? (
          // AMR-20d: its team draws no frame on the map, so the dock names it.
          <Fact term={TEAM_TERM}>{spreadTeamWords(spread)}</Fact>
        ) : null}
        <Fact term="Machine">
          {place.host ?? NOT_REPORTED}
          {place.kind ? ` (${hostKindWord(place.kind)})` : ""}
        </Fact>
        <Fact term="Place">{hostSourceSentence(place.source)}</Fact>
        <Fact term="Model">
          <span className="inline-flex items-center gap-1">
            <Icon name={MODEL_ICON} size={12} aria-hidden />
            {place.model ?? NOT_REPORTED}
          </span>
        </Fact>
        <Fact term="Last event">{relativeTime(session.lastAt, nowMs) || "Unknown"}</Fact>
        {wait ? <Fact term="Waits on">{waitingText(wait, nowMs).replace(/^waiting on /, "")}</Fact> : null}
        {session.dispatchers.length > 0 ? (
          <Fact term={DISPATCHED_BY_LABEL}>
            {names(session.dispatchers)
              .map((s) => s.name)
              .join(", ")}
          </Fact>
        ) : null}
        {session.quietCount > 0 ? <Fact term="Quiet runs">{session.quietCount}</Fact> : null}
      </dl>
      <AgentSessionRelease
        sessionId={session.id}
        name={session.name}
        read={read}
        projectId={props.projectId}
        onReleased={props.onReleased}
      />
      {runs.length > 0 ? (
        <section aria-label="Tasks" className="flex flex-col gap-1">
          <h4 className="text-[11px] font-medium text-muted-foreground">{runs.length === 1 ? "Task" : "Tasks"}</h4>
          <TaskRows
            runs={runs}
            pickedId={run?.run_id ?? null}
            askedOf={session.askedOf}
            onPick={setPicked}
            onOpenTask={onOpenTask}
          />
        </section>
      ) : null}
      <AgentWorkPath path={path} nowMs={nowMs} />
      {run ? <TaskRunPanel taskId={run.task_id} personLabels={personLabels} /> : null}
      <AgentSubagents
        counts={session.subs}
        rows={subs}
        failed={read?.kind === "error"}
        onRetry={props.onRetryRead}
        nowMs={nowMs}
      />
      <AgentJobs rows={jobs} nowMs={nowMs} />
      {lanes.length > 0 ? (
        <section aria-label={DISPATCHED_LABEL} className="flex flex-col gap-1">
          <h4 className="text-[11px] font-medium text-muted-foreground">Sessions it dispatched</h4>
          <SessionList sessions={lanes} nowMs={nowMs} onSelect={onSelect} />
        </section>
      ) : null}
    </div>
  );
}

/** AMR-20c: the words of "Machines" with no session on the map. */
export const NO_MACHINES = "None";

/**
 * AMR-20c: "Machines" of a person or of the root: the names of
 * `namedMachines`, the helper of "N machines", and the words of the tip when an
 * agent names no machine.
 */
export function machineNames(sessions: readonly LensSession[]): string {
  const { named, unnamed } = namedMachines(sessions);
  const names = named.map((m) => m.host).join(", ");
  if (!names) return unnamed.length > 0 ? NO_MACHINE_WORD : NO_MACHINES;
  return unnamed.length > 0 ? `${names}, ${UNNAMED_TIP_WORDS}` : names;
}

/** The counts, the machines and the questions of a set of sessions. */
function CountDetails({ sessions, ...props }: DetailsProps & { sessions: readonly LensSession[] }) {
  const counts = countStates(sessions);
  // AMR-20c: under All the machines are those of the sessions that the map shows.
  const ids = new Set(sessions.map((s) => s.id));
  const machines = machineNames(props.mapSessions?.filter((s) => ids.has(s.id)) ?? sessions);
  const asks = sessions.filter((s) => s.state === "you");
  return (
    <>
      <dl className="flex flex-col gap-1.5">
        {LENS_STATES.map((state) => (
          <Fact key={state} term={lensWord(state)}>
            {counts[state]}
          </Fact>
        ))}
        {counts.stopped ? <Fact term={STOPPED_WORD}>{counts.stopped}</Fact> : null}
        <Fact term="Machines">{machines}</Fact>
      </dl>
      {asks.length > 0 ? (
        <section aria-label="Needs you" className="flex flex-col gap-1">
          <h4 className="text-[11px] font-medium text-muted-foreground">Sessions that need you</h4>
          <SessionList sessions={asks} nowMs={props.nowMs} onSelect={props.onSelect} />
        </section>
      ) : null}
    </>
  );
}

function PersonDetails({ person, ...props }: DetailsProps & { person: LensPerson }) {
  return (
    <div className="flex flex-col gap-3" data-agent-details="person">
      <div className="flex items-center gap-2">
        <PersonAvatar email={person.person} displayName={props.nameOf(person.person)} size={28} />
        <span className="truncate text-xs text-muted-foreground">{person.person}</span>
      </div>
      <CountDetails {...props} sessions={personSessions(person)} />
    </div>
  );
}

/** AMR-5b: the same facts as the card: the name, and where it works now. */
function ContextDetails({ context }: { context: LensContext }) {
  return (
    <div className="flex flex-col gap-3" data-agent-details="context">
      <p className="text-xs text-muted-foreground">{contextPlace(context.project)}</p>
      <dl className="flex flex-col gap-1.5">
        <Fact term="Orchestrator">{context.name}</Fact>
      </dl>
    </div>
  );
}

/** AMR-20: the words of the health of a machine until the heartbeat read reaches the map. */
export const MACHINE_HEALTH_TERM = "Health";
export const MACHINE_LIVE_LABEL = "Live sessions on this machine";
export const NO_LIVE_SESSION = "No live session.";

/**
 * AMR-20 (task 4374). The card of one machine: what the map read gives. Its
 * name, its kind, its source, and the sessions on it.
 *
 * MCAP-2 (task 4398, folds in SW-110b). The Health line shows the rows of the
 * machine record (`MachineRowsList`), the same rows as the hover card of the
 * chip. With no record (the flag is off, or no record matches), it reads
 * "Not reported", as before.
 */
function MachineDetails({ sessions, ...props }: DetailsProps & { sessions: readonly LensSession[] }) {
  const chip = machineChip(sessions[0]);
  const { records, nowMs } = useContext(MachineRecords);
  const record = machineOfSession(records, sessions[0]);
  // AMR-20c: one name is one machine. A known kind and "checked" win.
  const place = machinePlace(sessions);
  const aside = stateOf(props.machines, sessions[0].person, sessions[0].host)?.state === "not_in_use";
  const live = aside ? [] : sessions.filter((s) => isActive(s) && !s.stopped).sort(compareSessions);
  const down = downOf(props.machines, sessions[0].person, sessions[0].host);
  const stopped = down ? sessions.filter((s) => stoppedWith(down, s)).sort(compareSessions) : [];
  return (
    <div className="flex flex-col gap-3" data-agent-details="machine">
      <div className="flex min-w-0 items-center gap-2">
        <Icon name={hostKindIcon(place.kind)} size={16} className="shrink-0 text-muted-foreground" aria-hidden />
        <span className="truncate text-sm font-semibold text-foreground">{chip.label}</span>
      </div>
      {down ? <MachineDownWords down={down} nowMs={props.nowMs} /> : null}
      {machineUnnamed(sessions[0]) ? (
        // AMR-20d: "Machine not named" says how to fix it, as text, so a phone reads it with no hover.
        <p className="text-xs text-muted-foreground" data-agent-machine-hint="">
          {noMachineHint(sessions.length)}
        </p>
      ) : null}
      <dl className="flex flex-col gap-1.5">
        <Fact term="Kind">{hostKindWord(place.kind)}</Fact>
        <Fact term="Source">{hostSourceSentence(place.source)}</Fact>
        <Fact term="Agents">{`${sessions.length} · ${live.length} live`}</Fact>
        <Fact term={MACHINE_HEALTH_TERM}>
          {record ? <MachineRowsList machine={record} nowMs={nowMs || props.nowMs} className="text-xs" /> : NOT_REPORTED}
        </Fact>
      </dl>
      {down ? (
        // MCAP-6b: the way out of an outage. Each agent opens its task, where Release and the start on another machine are.
        <>
          <section aria-label={STOPPED_AGENTS} data-machine-move="" className="flex flex-col gap-1">
            <h4 className="text-xs font-medium text-foreground">{STOPPED_AGENTS}</h4>
            <p className="text-xs text-muted-foreground">{STOPPED_AGENTS_COPY}</p>
            <SessionList sessions={stopped} nowMs={props.nowMs} onSelect={props.onSelect} />
          </section>
          {maySetAside(down, props.me, props.admin === true) ? (
            <div className="flex flex-col items-start gap-1">
              <MachineUseButton key={`${down.person} ${down.host}`} machine={down} onChanged={() => props.onMachineChanged?.()} />
              <p className="text-xs text-muted-foreground">{NOT_IN_USE_COPY}</p>
            </div>
          ) : null}
        </>
      ) : (
        <section aria-label={MACHINE_LIVE_LABEL} className="flex flex-col gap-1">
          <h4 className="text-[11px] font-medium text-muted-foreground">{MACHINE_LIVE_LABEL}</h4>
          {live.length > 0 ? (
            <SessionList sessions={live} nowMs={props.nowMs} onSelect={props.onSelect} />
          ) : (
            <p className="text-xs text-muted-foreground">{NO_LIVE_SESSION}</p>
          )}
        </section>
      )}
    </div>
  );
}

export function AgentDetails(props: DetailsProps) {
  const { model, selection } = props;
  if (selection.kind === "machine") {
    const on = machineCardSessions(model, selection, props.mapSessions);
    return on.length > 0 ? <MachineDetails {...props} sessions={on} /> : null;
  }
  if (selection.kind === "context") {
    const context = model.contexts.find((c) => c.id === selection.id);
    return context ? <ContextDetails context={context} /> : null;
  }
  if (selection.kind === "session") {
    const session = model.byId.get(selection.id);
    return session ? <SessionDetails key={session.id} {...props} session={session} /> : null;
  }
  if (selection.kind === "person") {
    const person = model.people.find((p) => p.person === selection.person);
    return person ? <PersonDetails {...props} person={person} /> : null;
  }
  const sessions = selection.person ? model.sessions.filter((s) => s.person === selection.person) : model.sessions;
  return (
    <div className="flex flex-col gap-3" data-agent-details="root">
      <CountDetails {...props} sessions={sessions} />
    </div>
  );
}

export default AgentDetails;
