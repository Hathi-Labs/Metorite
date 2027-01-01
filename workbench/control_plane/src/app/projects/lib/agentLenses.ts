/**
 * The Agents view · one model for the map and the phone view
 * (WS-MCP AMR-1 to AMR-3, `agent_coordination.md` §5.12).
 *
 * It turns the checked map read of `agentMap.ts` into people, orchestrator
 * groups and sessions. It draws nothing and it reads nothing.
 *
 * ⚠️ It adds no fact. A state, a wait, a dispatch line and a machine all come
 * from the map read. A question text comes from the questions read, joined by
 * run id. A session with no structured wait says none.
 *
 * ⚠️ One vocabulary. A state is a key of `AGENT_STATES` (`statusAccent.ts`),
 * its words are those of the board lanes (`AGENT_LANES`), and its card edge is
 * `agentCardLook`. Every name is untrusted text: a view draws it as text.
 */
import { AGENT_DONE_KEY, AGENT_WORKING_BORDER, agentMarkFill, agentStateChip, agentStateVisual } from "@/lib/statusAccent";

import { type AgentEdge, agentCardLook } from "./agentCardLook";
import { type DownRow, type JobRow, type JobTally, JOB_LENS_STATE, jobFolded, jobWords, tallyRows } from "./agentDownstream";
import {
  type AgentMap,
  type LineKind,
  type MapChild,
  type MapContext,
  type MapJob,
  type MapRun,
  type MapSession,
  type MapTaskWords,
  type RunRole,
  type Topology,
  WAITS_ON_ANOTHER_AGENT,
  childrenOf,
  dispatchGraph,
  sortSessions,
} from "./agentMap";
import { NOT_REPORTED } from "./agentPlace";
import { AGENT_ENDED_WORDS, AGENT_LANES, type AgentWaitingOn, type PausedLimit, agentPillText, steerNotRead, waitingText } from "./agentRuns";

export type LensState = "you" | "failed" | "working" | "waiting" | "idle" | "done";

/** The order of the chips, the cards and the squares: what needs a person comes first. */
export const LENS_STATES: readonly LensState[] = ["you", "failed", "working", "waiting", "idle", "done"];

/** Each lens state is one state of the one agent vocabulary. */
const VOCABULARY: Record<LensState, string> = {
  you: "awaiting",
  failed: "failed",
  working: "working",
  waiting: "waiting",
  idle: "stale",
  done: AGENT_DONE_KEY,
};

/** A completed run reads and draws as Done here. */
const vocabularyKey = (key: string): string => (key === "completed" ? AGENT_DONE_KEY : key);

function vocabularyWord(key: string): string {
  const ended = key === AGENT_DONE_KEY ? "completed" : key;
  return AGENT_LANES.find((lane) => lane.key === ended)?.label ?? AGENT_ENDED_WORDS[ended] ?? ended;
}

export function lensWord(state: LensState): string {
  return vocabularyWord(VOCABULARY[state]);
}

/** The fill of the square of a state, a token of `AGENT_MARKS`. */
export function lensMark(state: LensState): string {
  return agentMarkFill(VOCABULARY[state]);
}

export function lensIcon(state: LensState): string {
  return agentStateVisual(VOCABULARY[state])?.icon ?? "Bot";
}

export function lensChip(state: LensState): string {
  return agentStateChip(VOCABULARY[state]);
}

export function lensEdge(state: LensState): AgentEdge | null {
  return agentCardLook(VOCABULARY[state]).edge;
}

/**
 * AMR-5c (task 4162). The edge of a card of the Agents map. The map holds many
 * cards, so a working card draws no travelling spectrum (the `live` edge). It
 * reads `working`, which no style animates, and takes the still border of
 * `AGENT_WORKING_BORDER`. Each other state keeps the edge of the board card.
 * The phone and the board keep `lensEdge`.
 */
export function mapEdge(state: LensState): { edge: Exclude<AgentEdge, "live"> | "working" | null; border: string } {
  const edge = lensEdge(state);
  return edge === "live" ? { edge: "working", border: AGENT_WORKING_BORDER } : { edge, border: "" };
}

/**
 * The word and the chip of one run, in the same words as a session. A quiet run
 * reads Idle. `askedOf` is the line of a session whose question is another
 * member's: its asking run reads that line, never "Needs you" (EA3-50).
 */
export function lensRun(
  run: Pick<MapRun, "state" | "quiet">,
  askedOf: string | null = null,
): { word: string; chip: string } {
  if (askedOf !== null && !run.quiet && run.state === "awaiting") {
    return { word: askedOf, chip: agentStateChip("waiting") };
  }
  const key = vocabularyKey(run.quiet ? "stale" : run.state);
  return { word: vocabularyWord(key), chip: agentStateChip(key) };
}

/** The lens state of a sub-agent. A stopped or released one reads Idle: it does nothing now. */
export function lensOfChild(state: string): LensState {
  if (state === "failed") return "failed";
  if (state === "completed") return "done";
  if (state === "waiting") return "waiting";
  return state === "working" || state === "queued" || state === "answered" ? "working" : "idle";
}

/** One sub-agent, as the graph, the dock and the phone sheet draw it. */
export interface SubRow {
  id: string;
  name: string;
  state: LensState;
  model: string | null;
  /** Seconds since it started. */
  age: number | null;
}

/** AMR-6. "reviewer · opus · Working · 4m ago": the words of one sub-agent row, for a reader and a title. */
export function subRowWords(row: Pick<SubRow, "name" | "model" | "state">, when = ""): string {
  return [row.name, row.model ?? "", lensWord(row.state), when].filter(Boolean).join(" · ");
}

/** The sub-agents of a read: the most urgent first, then the newest. */
export function subRows(children: readonly MapChild[]): SubRow[] {
  return children
    .map((c) => ({ id: c.child_id, name: c.name, state: lensOfChild(c.state), model: c.model, age: c.age }))
    .sort(
      (a, b) =>
        LENS_STATES.indexOf(a.state) - LENS_STATES.indexOf(b.state) ||
        (a.age ?? Infinity) - (b.age ?? Infinity) ||
        a.id.localeCompare(b.id),
    );
}

/** AMR-6 (task 4205). The jobs of a read as rows. The order is that of `downRows`. */
export function jobRows(jobs: readonly MapJob[]): JobRow[] {
  return jobs.map((j) => ({
    id: j.child_id,
    name: j.name,
    job: j.kind,
    jobState: j.state,
    state: JOB_LENS_STATE[j.state],
    link: j.link,
    age: j.age,
    lastAt: j.last_at,
  }));
}

/**
 * AMR-6 (task 4205). The children of one card, the most urgent first: the rank
 * of `subRows`, so a failed job comes before a working sub-agent. A tie takes
 * the newest, then the id. A finished job that ended more than 1 hour before
 * `nowMs` folds (`jobFolded`). With `nowMs` null, no job folds.
 */
export function downRows(subs: readonly SubRow[], jobs: readonly JobRow[], nowMs: number | null): DownRow[] {
  // `null`: no fold. The details dock lists the full child tree.
  const rows: DownRow[] = [...subs, ...(nowMs === null ? jobs : jobs.filter((j) => !jobFolded(j, nowMs)))];
  return rows.sort(
    (a, b) =>
      LENS_STATES.indexOf(a.state) - LENS_STATES.indexOf(b.state) ||
      (a.age ?? Infinity) - (b.age ?? Infinity) ||
      a.id.localeCompare(b.id),
  );
}

/**
 * AMR-6. True when a card has children to unfold: a sub-agent, or a job row of
 * the read. The read folds a job after 1 hour, so a stale map can hold a row
 * that `downRows` folds until the next read.
 */
export const hasDown = (s: Pick<LensSession, "subs" | "jobRows">): boolean => s.subs.total > 0 || s.jobRows.length > 0;

/**
 * AMR-6. The open and the failed jobs that a card says. The counts of the
 * summary come first, as AMR-9 reads them for the baton. They hold no queued
 * count. When the rows hold each open job of the counts, the rows split them
 * into running and queued. Else the open jobs read `open`, so the words never
 * call a queued job running. With no counts, the rows decide.
 */
export function jobTally(s: Pick<LensSession, "jobs" | "jobRows">): JobTally {
  const rows = tallyRows(s.jobRows);
  if (!s.jobs) return rows;
  if (rows.running + rows.queued + rows.open === s.jobs.working) return { ...rows, failed: s.jobs.failed };
  return { running: 0, queued: 0, open: s.jobs.working, failed: s.jobs.failed };
}

/** AMR-6. How many jobs a card holds: the count of the summary, else the rows of the read. */
export const jobTotal = (s: Pick<LensSession, "jobs" | "jobRows">): number => s.jobs?.total ?? s.jobRows.length;

/**
 * AMR-6 (task 4205). The foot summary of a card, in words: "2 subagents · 1
 * working · 1 job running". The sub-agent part is `subWords`, the words of the
 * AMR-7 rollup. A card whose jobs all ended says "3 jobs". "" with no child.
 */
export function downWords(s: Pick<LensSession, "subs" | "jobs" | "jobRows">): string {
  const words = [subWords(s.subs), jobWords(jobTally(s))].filter(Boolean).join(" · ");
  const n = jobTotal(s);
  // With no word, the card holds no sub-agent and no open or failed job.
  return words || n === 0 ? words : `${n} ${n === 1 ? "job" : "jobs"}`;
}

export interface SubCounts {
  total: number;
  working: number;
  failed: number;
  done: number;
}

/** "7 subagents · 2 working · 1 failed", or "" with none. The parts, so a view colours "failed". */
export function subParts(subs: SubCounts): { total: string; working: string; failed: string } {
  return {
    total: subs.total === 0 ? "" : `${subs.total} ${subs.total === 1 ? "subagent" : "subagents"}`,
    working: subs.working > 0 ? `${subs.working} working` : "",
    failed: subs.failed > 0 ? `${subs.failed} failed` : "",
  };
}

export function subWords(subs: SubCounts): string {
  const parts = subParts(subs);
  return [parts.total, parts.working, parts.failed].filter(Boolean).join(" · ");
}

/** What a waiting session waits on, from the structured field of a run. */
export interface LensWait {
  on: AgentWaitingOn;
  until: string | null;
}

export interface LensSession {
  id: string;
  person: string;
  name: string;
  state: LensState;
  /**
   * AMR-10: the session's own state from the read, before SW-109 maps a quiet
   * orchestrator with a live lane to Waiting. The program strip judges an
   * orchestrator and a machine by it.
   */
  ownState: MapSession["state"];
  lastAt: string | null;
  /**
   * Seconds since the oldest listed run started, or 0. The map orders the
   * orchestrators by it (decision G4). The read holds no start of a session.
   */
  startedAge: number;
  client: string;
  host: MapSession["host"];
  hostKind: MapSession["host_kind"];
  hostSource: MapSession["host_source"];
  model: string | null;
  runCount: number;
  quietCount: number;
  /** The listed runs: the live ones first. */
  runs: MapRun[];
  /** The open sub-agents of those runs (SW-110). Empty on the summary read. */
  children: MapChild[];
  /** AMR-4: how many sub-agents it holds, by state. */
  subs: SubCounts;
  /** AMR-4: the sub-agent names, so the find box reaches them. */
  subNames: string[];
  /** AMR-4: the tasks that the summary names. The map of SW-102 sends none: its runs hold them. */
  tasks: MapTaskWords[];
  wait: LensWait | null;
  /** "Waiting for Ben": a run of ANOTHER member waits for that member's answer. */
  askedOf: string | null;
  /** The question of a run that waits on a person, when the viewer may read it. */
  question: string | null;
  /** The ids of the sessions that dispatched this one. */
  dispatchers: string[];
  /** The ids of the sessions that this one dispatched. */
  dispatched: string[];
  /** AMR-5b: the ids of the context nodes (orchestrators outside the project) that dispatched it. */
  contexts: string[];
  /** SW-116: how many of its external jobs failed. AMR-9 draws its baton red. */
  failedJobs: number;
  /** AMR-6: the job counts of the summary read, or `null` when the read sends none. */
  jobs: MapSession["jobs"] | null;
  /** AMR-6: the job rows of the read (the tree, the plain map), newest first. Empty on the summary read. */
  jobRows: JobRow[];
  /** AMR-8: the SW-59a role of its newest run, or `null`. Display data only. */
  role: RunRole | null;
  /** AMR-8: the SW-115 topology record of the team that it leads, or `null`. Display data only. */
  topology: Topology | null;
  /**
   * AMR-8: its sub-agents of the SW-115 kinds `verifies` and `reviews`, from the
   * child rows of the read. The summary read sends no row, so both read 0 there.
   */
  checks: { verifies: number; reviews: number };
  /** LIMIT-1c: it waits on the Claude limit of its machine. Absent: it does not. */
  pausedLimit?: PausedLimit;
  /** SW-64b: its agent did not read a steer in 10 minutes. Absent: none waits. */
  steerNotRead?: true;
  /** MCAP-6d: it stopped with its machine, which is down. Its words say "Stopped" and not its state. Absent: it did not. */
  stopped?: true;
}

/** MCAP-6d. The word of an agent that stopped with its machine. */
export const STOPPED_WORD = "Stopped";

/** The word of one session: its state, or "Stopped" with a machine that is down. */
export const sessionWord = (s: Pick<LensSession, "state" | "stopped">): string => (s.stopped ? STOPPED_WORD : lensWord(s.state));

/** The state whose icon and colour a session takes. One that stopped with its machine looks idle: the alarm is on the machine. */
export const lookState = (s: Pick<LensSession, "state" | "stopped">): LensState => (s.stopped ? "idle" : s.state);

/** True when *s* counts under *state*. One that stopped with its machine counts as stopped, and under no state. */
export const inState = (s: Pick<LensSession, "state" | "stopped">, state: LensState): boolean => !s.stopped && s.state === state;

/**
 * AMR-5b (§3.12.8, G8). An orchestrator whose run is outside the project. It is
 * no session: it counts in no total, and only a lane that it dispatched draws it.
 */
export interface LensContext extends MapContext {
  /** The ids of the sessions of the map that it dispatched, sorted. */
  lanes: string[];
}

export interface LensGroup {
  /** Stable: the person, and the orchestrator id or "own". */
  key: string;
  /** The orchestrator of the group, or `null` for sessions with none on this person. */
  orch: LensSession | null;
  /** The sessions under it, sorted. Never the orchestrator itself. */
  sessions: LensSession[];
}

export interface LensPerson {
  person: string;
  groups: LensGroup[];
}

export interface LensModel {
  people: LensPerson[];
  sessions: LensSession[];
  byId: Map<string, LensSession>;
  /** AMR-5b: the orchestrators outside the project, with at least one lane on the map. */
  contexts: LensContext[];
  /** AMR-8: the SW-115 kind of each line, keyed by `lineKey(from, to)`. Absent: no kind. */
  lineKinds?: ReadonlyMap<string, LineKind>;
}

/** AMR-8. The key of one line in `LensModel.lineKinds`. */
export const lineKey = (from: string, to: string): string => `${from}\u0000${to}`;

const STATE_OF_MAP = {
  waiting_on_person: "you",
  waiting: "waiting",
  working: "working",
  quiet: "idle",
  failed: "failed",
  done: "done",
} as const;

const RANK = Object.fromEntries(LENS_STATES.map((s, i) => [s, i])) as Record<LensState, number>;

/** The sub-agents of a session: the counts of the summary, else a count of its listed children. */
function subsOf(s: MapSession, children: readonly MapChild[]): { subs: SubCounts; subNames: string[] } {
  if (s.subagents) {
    const { names, ...subs } = s.subagents;
    return { subs, subNames: names };
  }
  const states = children.map((c) => lensOfChild(c.state));
  return {
    subs: {
      total: children.length,
      working: states.filter((x) => x === "working").length,
      failed: states.filter((x) => x === "failed").length,
      done: states.filter((x) => x === "done").length,
    },
    subNames: [...new Set(children.map((c) => c.name))],
  };
}

export function compareSessions(a: LensSession, b: LensSession): number {
  return (
    RANK[a.state] - RANK[b.state] ||
    a.name.toLowerCase().localeCompare(b.name.toLowerCase()) ||
    a.id.localeCompare(b.id)
  );
}

/* ── AMR-9: the one run that holds the baton ───────────────────────────── */

/**
 * What one run waits on now, or `null`. Only a `waiting` run with a
 * `waiting_on`, or a run that asks a question. A wait whose time passed reads
 * `stale` on the server with no `waiting_on` (`filters.waiting_of`), so a
 * stale run waits on nothing and draws no baton.
 */
export function runWait(run: MapRun): AgentWaitingOn | null {
  if (run.quiet) return null;
  if (run.state === "waiting" && run.waiting_on) return run.waiting_on;
  return run.state === "awaiting" ? "member" : null;
}

/**
 * Seconds since a wait started. The run's `last_at` is its life clock. A later
 * activity clears a wait (`agent_runs._move_run`), so while the wait holds,
 * the newest activity is the line that set it. `age` counts from the start of
 * the run, so it is only the fallback: it can read longer than the wait.
 */
export function waitAgeS(run: Pick<MapRun, "last_at" | "age">, nowMs: number): number | null {
  const at = Date.parse(run.last_at ?? "");
  if (!Number.isNaN(at)) return Math.max(0, Math.floor((nowMs - at) / 1000));
  return run.age;
}

/** The delivery order of a wait. A person comes before it, and another agent after it. */
const WAIT_RANK: Record<AgentWaitingOn, number> = { member: 0, review: 1, ci: 2, deploy: 3, agent: 4 };

export interface BatonRun {
  run: MapRun;
  on: AgentWaitingOn;
  /**
   * A `waiting` run whose `waiting_until` passed after the read. The next read
   * says `stale` and drops the wait, so this lasts until that read only.
   */
  late: boolean;
  ageS: number | null;
}

/**
 * THE baton rule (AMR-9). One run for each session, the most urgent first: a
 * wait past its time, then a person, then Review, CI and Release in delivery
 * order, then another agent. A tie takes the oldest wait, then the run id.
 * `nowMs` null reads no clock, so no wait is late. The card words and the
 * baton line both read this one pick.
 */
export function batonRun(s: Pick<LensSession, "runs">, nowMs: number | null): BatonRun | null {
  const found = s.runs.flatMap((run): BatonRun[] => {
    const on = runWait(run);
    if (!on) return [];
    const until = Date.parse(run.waiting_until ?? "");
    const late = nowMs !== null && on !== "member" && !Number.isNaN(until) && until < nowMs;
    return [{ run, on, late, ageS: nowMs === null ? run.age : waitAgeS(run, nowMs) }];
  });
  found.sort(
    (a, b) =>
      Number(b.late) - Number(a.late) ||
      WAIT_RANK[a.on] - WAIT_RANK[b.on] ||
      (b.ageS ?? -1) - (a.ageS ?? -1) ||
      a.run.run_id.localeCompare(b.run.run_id),
  );
  return found[0] ?? null;
}

function waitOf(runs: readonly MapRun[]): LensWait | null {
  const pick = batonRun({ runs: runs.filter((r) => r.state === "waiting") }, null);
  return pick ? { on: pick.on, until: pick.run.waiting_until } : null;
}

/**
 * The wait that a card says now: the run of the baton rule at `nowMs`, so the
 * words and the line never disagree. Only a session that waits has one.
 */
export function waitNow(s: LensSession, nowMs: number): LensWait | null {
  if (s.state !== "waiting") return null;
  if (s.askedOf) return s.wait;
  const pick = batonRun({ runs: s.runs.filter((r) => r.state === "waiting") }, nowMs);
  return pick ? { on: pick.on, until: pick.run.waiting_until } : null;
}

/** Who looks at the view. `labels` resolves an address to a name. */
export interface LensViewer {
  email?: string | null;
  labels?: ReadonlyMap<string, string>;
}

/**
 * Build the model. `questions` maps a run id to the text of its open question.
 *
 * ⚠️ EA3-50: "Needs you" reads to the member of the session only. A session of
 * another member that waits for an answer is `waiting` on a person, and its
 * line names that member. With no viewer, no session needs "you".
 * FLEET-3: a session whose `paused_limit` is `signed_out` needs "you" for its
 * own member only. A person must sign in again.
 *
 * An orchestrator is a session with no dispatcher on the map that dispatched at
 * least one session. Its group holds each session of ITS OWN person below it in
 * the dispatch chain. A session of another person stays under that person, and
 * its dispatch line still joins the two.
 */
export function buildLensModel(
  map: AgentMap,
  questions: ReadonlyMap<string, string> = new Map(),
  viewer: LensViewer = {},
): LensModel {
  const me = (viewer.email ?? "").trim().toLowerCase();
  const dispatch = dispatchGraph(map);
  const outside = contextLanes(map);
  const sessions: LensSession[] = sortSessions(map.sessions, dispatch.waiting).map((s) => {
    const runs = map.runs
      .filter((r) => r.session_id === s.id)
      .sort((a, b) => Number(a.quiet) - Number(b.quiet) || (a.age ?? 0) - (b.age ?? 0) || a.run_id.localeCompare(b.run_id));
    // FLEET-3 (D7): a session that waits on a sign-in needs its own member, and
    // only that member. Another viewer sees its usual state. The two limit kinds never do this.
    const signIn = s.paused_limit === "signed_out" && me !== "" && s.person.trim().toLowerCase() === me;
    // SW-109: a quiet orchestrator with a live lane waits. It is never "lost".
    const mapped: LensState = signIn ? "you" : dispatch.waiting.has(s.id) ? "waiting" : STATE_OF_MAP[s.state];
    const others = mapped === "you" && (!me || s.person.trim().toLowerCase() !== me);
    const state: LensState = others ? "waiting" : mapped;
    const asked = runs.find((r) => r.state === "awaiting" && questions.has(r.run_id));
    const children = runs.flatMap((r) => childrenOf(map, r.run_id));
    return {
      id: s.id,
      person: s.person,
      name: s.name,
      state,
      ownState: s.state,
      lastAt: s.last_at,
      startedAge: Math.max(0, ...runs.map((r) => r.age ?? 0)),
      client: s.client,
      host: s.host,
      hostKind: s.host_kind,
      hostSource: s.host_source,
      model: s.model,
      runCount: s.run_count,
      quietCount: s.quiet_count,
      runs,
      children,
      ...subsOf(s, children),
      tasks: s.tasks ?? [],
      // The awaiting state is the fact that names the wait of another member.
      wait: others ? { on: "member", until: null } : state === "waiting" ? waitOf(runs) : null,
      askedOf: others
        ? agentPillText("awaiting", { memberEmail: s.person, viewerEmail: me, labels: viewer.labels }).text
        : null,
      question: state === "you" && asked ? (questions.get(asked.run_id) ?? null) : null,
      dispatchers: dispatch.dispatchers.get(s.id) ?? [],
      dispatched: dispatch.dispatched.get(s.id) ?? [],
      contexts: outside.of.get(s.id) ?? [],
      failedJobs: s.jobs?.failed ?? 0,
      jobs: s.jobs ?? null,
      jobRows: jobRows((map.jobs ?? []).filter((j) => j.session_id === s.id)),
      role: s.role ?? null,
      topology: s.topology ?? null,
      checks: checksOf(map.children.filter((c) => c.session_id === s.id)),
      ...(s.paused_limit ? { pausedLimit: s.paused_limit } : {}),
      ...(steerNotRead(s.steer_unread) ? { steerNotRead: true as const } : {}),
    };
  });
  const byId = new Map(sessions.map((s) => [s.id, s]));

  /** The top of the chain of a session. The lines hold no loop, so this ends. */
  const rootOf = (s: LensSession): LensSession => {
    let at = s;
    const seen = new Set<string>();
    while (at.dispatchers.length > 0 && !seen.has(at.id)) {
      seen.add(at.id);
      at = byId.get(at.dispatchers[0]) ?? at;
    }
    return at;
  };
  const isOrch = (s: LensSession): boolean => s.dispatchers.length === 0 && s.dispatched.length > 0;

  const people = new Map<string, Map<string, LensGroup>>();
  const groupOf = (person: string, orch: LensSession | null): LensGroup => {
    const groups = people.get(person) ?? new Map<string, LensGroup>();
    people.set(person, groups);
    const key = `${person}|${orch?.id ?? "own"}`;
    const held = groups.get(key) ?? { key, orch, sessions: [] };
    groups.set(key, held);
    return held;
  };
  for (const s of sessions) {
    if (isOrch(s)) {
      groupOf(s.person, s);
      continue;
    }
    const root = rootOf(s);
    groupOf(s.person, isOrch(root) && root.person === s.person ? root : null).sessions.push(s);
  }

  const urgency = (list: LensSession[]): number => Math.min(...list.map((s) => RANK[s.state]));
  const out: LensPerson[] = [...people.entries()].map(([person, groups]) => ({
    person,
    groups: [...groups.values()]
      .map((g) => ({ ...g, sessions: [...g.sessions].sort(compareSessions) }))
      // Orchestrators first, by urgency. The sessions with no orchestrator come last.
      .sort(
        (a, b) =>
          Number(a.orch === null) - Number(b.orch === null) ||
          urgency(membersOf(a)) - urgency(membersOf(b)) ||
          a.key.localeCompare(b.key),
      ),
  }));
  out.sort(
    (a, b) =>
      urgency(a.groups.flatMap(membersOf)) - urgency(b.groups.flatMap(membersOf)) ||
      a.person.localeCompare(b.person),
  );
  const lineKinds = new Map<string, LineKind>();
  for (const line of map.lines) if (line.kind) lineKinds.set(lineKey(line.from, line.to), line.kind);
  return { people: out, sessions, byId, contexts: outside.contexts, lineKinds };
}

/** AMR-8. The sub-agents that verify or review, by their SW-115 kind. */
function checksOf(children: readonly MapChild[]): LensSession["checks"] {
  return {
    verifies: children.filter((c) => c.kind === "verifies").length,
    reviews: children.filter((c) => c.kind === "reviews").length,
  };
}

/**
 * AMR-5b. The lanes of each context node: the lines from it to a session of the
 * map. A context with no such lane is left out. A line from a session never
 * makes a context, and `dispatchGraph` drops each line from a context.
 */
function contextLanes(map: Pick<AgentMap, "sessions" | "lines" | "contexts">): {
  contexts: LensContext[];
  of: Map<string, string[]>;
} {
  const known = new Set(map.sessions.map((s) => s.id));
  const lanes = new Map<string, Set<string>>();
  for (const c of map.contexts ?? []) if (!known.has(c.id)) lanes.set(c.id, new Set());
  for (const line of map.lines) {
    if (known.has(line.to)) lanes.get(line.from)?.add(line.to);
  }
  const contexts: LensContext[] = [];
  const of = new Map<string, string[]>();
  for (const c of map.contexts ?? []) {
    const mine = [...(lanes.get(c.id) ?? [])].sort();
    if (mine.length === 0 || contexts.some((x) => x.id === c.id)) continue;
    contexts.push({ ...c, lanes: mine });
    for (const lane of mine) of.set(lane, [...(of.get(lane) ?? []), c.id]);
  }
  contexts.sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id.localeCompare(b.id));
  for (const list of of.values()) list.sort();
  return { contexts, of };
}

/** The orchestrator of a group, then its sessions. */
export function membersOf(group: LensGroup): LensSession[] {
  return group.orch ? [group.orch, ...group.sessions] : group.sessions;
}

export function personSessions(person: LensPerson): LensSession[] {
  return person.groups.flatMap(membersOf);
}

/** The sessions by state. `stopped`: those that stopped with their machine (MCAP-6d). Absent: none did. */
export type LensCounts = Record<LensState, number> & { stopped?: number };

export function countStates(sessions: readonly LensSession[]): LensCounts {
  const counts: LensCounts = { you: 0, failed: 0, working: 0, waiting: 0, idle: 0, done: 0 };
  for (const s of sessions) {
    if (s.stopped) counts.stopped = (counts.stopped ?? 0) + 1;
    else counts[s.state] += 1;
  }
  return counts;
}

/* ── The switch and the find box ────────────────────────────────────────── */

/** The states of the Active switch. Idle and Done fold (`agent_coordination.md` §3.12.2). */
export const DEFAULT_STATES: readonly LensState[] = ["you", "failed", "working", "waiting"];

/** A task as the find box reads it: its title and its number. */
const taskText = (number: number | null, title: string): string[] => [title, number === null ? "" : `#${number}`];

export function findText(s: LensSession, personName: string): string {
  return [
    s.name,
    s.person,
    personName,
    s.client,
    s.host ?? "",
    s.model ?? "",
    ...s.subNames,
    ...s.runs.flatMap((r) => taskText(r.task_number, r.title)),
    ...s.tasks.flatMap((t) => taskText(t.number, t.title)),
  ]
    .join(" ")
    .toLowerCase();
}

export function matchesFind(s: LensSession, find: string, personName: string): boolean {
  const q = find.trim().toLowerCase();
  return !q || findText(s, personName).includes(q);
}

/** The second line of a card: the question, else the wait, else the task. */
export function sessionLine(s: LensSession, nowMs: number): string {
  if (s.question) return s.question;
  if (s.askedOf) return s.askedOf;
  const wait = waitNow(s, nowMs);
  if (wait) {
    const text = waitingText(wait, nowMs);
    return text.charAt(0).toUpperCase() + text.slice(1);
  }
  const run = s.runs[0];
  if (!run) {
    if (s.quietCount === 0) return "No open task";
    return s.quietCount === 1 ? "1 quiet run" : `${s.quietCount} quiet runs`;
  }
  return run.task_number === null ? run.title : `#${run.task_number} ${run.title}`;
}

/** The short names of a wait, on a card of the map. */
const WAIT_SHORT: Record<AgentWaitingOn, string> = {
  ci: "CI",
  review: "Review",
  deploy: "Deploy",
  member: "A person",
  agent: "An agent",
};

/**
 * AMR-9. The agent that a session waits on, when the map can draw its line:
 * the first dispatcher in `inScope` (the sessions of the People choice), else
 * the AMR-5b context. `null`: the line has no end, and the card reads "Waits
 * on another agent". With no `inScope`, every session of the map counts.
 */
export function waitedAgent(
  s: Pick<LensSession, "dispatchers" | "contexts">,
  inScope?: ReadonlySet<string> | null,
): { sessionId: string | null; contextId: string | null } | null {
  const dispatcher = s.dispatchers.find((id) => !inScope || inScope.has(id));
  if (dispatcher) return { sessionId: dispatcher, contextId: null };
  return s.contexts[0] ? { sessionId: null, contextId: s.contexts[0] } : null;
}

/**
 * The wait fact of a map card (decision G1): "Stopped" with its machine, "Needs you", "Waiting · CI ·
 * 25 min", the member that another session asks, or "Failed". `null` for a
 * session that waits on nothing. `inScope`: see `waitedAgent`.
 */
export function cardFact(s: LensSession, nowMs: number, inScope?: ReadonlySet<string> | null): string | null {
  if (s.stopped) return STOPPED_WORD;
  if (s.state === "you" || s.state === "failed") return lensWord(s.state);
  if (s.state !== "waiting") return null;
  if (s.askedOf) return s.askedOf;
  const wait = waitNow(s, nowMs);
  // AMR-9: the map draws no card of the agent that this one waits on.
  if (wait?.on === "agent" && !waitedAgent(s, inScope)) return WAITS_ON_ANOTHER_AGENT;
  const parts = [lensWord("waiting")];
  if (wait) {
    parts.push(WAIT_SHORT[wait.on]);
    const until = Date.parse(wait.until ?? "");
    if (!Number.isNaN(until)) parts.push(`${Math.max(1, Math.ceil((until - nowMs) / 60_000))} min`);
  }
  return parts.join(" · ");
}

/** What a session does now: the number and the title of its task, else its latest line. */
export function workLine(s: LensSession, nowMs: number): string {
  const run = s.runs[0];
  if (!run) return sessionLine(s, nowMs);
  return run.task_number === null ? run.title : `#${run.task_number} ${run.title}`;
}

export function machineWord(s: Pick<LensSession, "host">): string {
  return s.host ?? NOT_REPORTED;
}

/** "6 stopped": the agents that stopped with their machine. */
export const stoppedCount = (n: number): string => `${n} ${STOPPED_WORD.toLowerCase()}`;

/** "3 need you", "2 working": the counts of a person or an orchestrator, in words. */
export function countWords(counts: LensCounts): Array<{ state: LensState | "stopped"; text: string }> {
  const words: Record<LensState, string> = {
    you: "need you",
    failed: "failed",
    working: "working",
    waiting: "waiting",
    idle: "idle",
    done: "done",
  };
  const parts: Array<{ state: LensState | "stopped"; text: string }> = LENS_STATES.filter((s) => counts[s] > 0).map((s) => ({
    state: s,
    text: s === "you" && counts[s] === 1 ? "1 needs you" : `${counts[s]} ${words[s]}`,
  }));
  return counts.stopped ? [...parts, { state: "stopped", text: stoppedCount(counts.stopped) }] : parts;
}

/** How many sessions of a list are not idle and not done. */
export function activeCount(sessions: readonly LensSession[]): number {
  return sessions.filter((s) => s.state !== "idle" && s.state !== "done").length;
}
