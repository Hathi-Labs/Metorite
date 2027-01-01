/**
 * The Agents view · the program strip (WS-MCP AMR-10, task 4228,
 * `agent_coordination.md` §5.12).
 *
 * One strip above the map, in four groups: Now, Health, Flow today and Plan.
 * This file draws nothing and reads nothing, so a vitest proves each rule
 * (fence: `agentProgram.test.ts`).
 *
 * ⚠️ It adds no fact. Each number comes from the summary read through the
 * lens model, or from the AMR-9 `batonBoard`. A fact that no read gives today
 * reads "—", never a 0: a 0 would claim that nothing happened.
 * AMR-16: Flow today, Waits on people, is `wait_share` of the summary read.
 * Under its floor the read sends no figure, and the fact is absent, not "—".
 *
 * What fills each "—" (one place, so the next slice finds it):
 * - Flow today, merged and released: the release record of SW-72 (task 1918,
 *   `pm_release_events`). It holds the deployed commit and the merged pull
 *   requests. Next release: no row yet. The release slots are a rule of one
 *   organization, so the read must give them.
 * - Flow today, release (AMR-6, task 4205): the newest job of the kind
 *   `release` (SW-116) in the tree read, and its stage. The release watcher
 *   reports it under its own run. The lane wiring
 *   that reports it is task 4223. Until then, and under Active, which reads no
 *   job rows, the fact reads "—".
 * - Now, Merge queue: SW-117, SW-118 and SW-119, through `stationOf` in
 *   `agentBaton.ts`. Then this strip reads the station with no change here.
 * - Health, main green or red: no row yet. A server read of the CI state of
 *   main is needed.
 * - Health, quota and disk of each machine: the heartbeat of SW-77 (task
 *   1923, the machine record), which needs a quota and a disk field too.
 * - Plan, the current rung and its demo: the Order view of WS-ORD (ORD-1 to
 *   ORD-5, epic task 4068) and a read of the rung. Neither exists today.
 */
import { NOT_REPORTED } from "./agentPlace";
import { type BatonBoard, type StationKey, ageWords } from "./agentBaton";
import { type MapCut, type MapWaitShare, NO_DATA, OLDEST_WORD } from "./agentMap";
import { type JobState } from "./agentDownstream";
import { type LensSession } from "./agentLenses";
import { type ScaleCounts, type ScaleLevel, type TopologyCount, NO_MACHINE_WORD, UNNAMED_TIP_WORDS, namedMachines } from "./agentTree";
import { type Topology } from "./agentMap";
import { TOPOLOGY_COUNT_WORDS, inferredTitle } from "./agentTeams";

export type ProgramGroupKey = "flow" | "now" | "health" | "plan";

/** What a click on a number does: the AMR-9 station filter, or the People row of the oldest wait. */
export type ProgramFilter = { kind: "station"; station: StationKey } | { kind: "people"; person: string };

export interface ProgramFact {
  key: string;
  label: string;
  /** The value, or `null` when no read gives it today. A view draws `NO_DATA`. */
  value: string | null;
  /** `null`: the number is plain text. */
  filter: ProgramFilter | null;
  /** `warn`: the fact draws in the warning tone (a quiet orchestrator). */
  tone?: "warn";
  /** AMR-20: the tip of a fact whose label is cut, with the whole text. AMR-20c: of "+N", the hidden names. */
  title?: string;
  /** AMR-16: the rule of the fact, one line each. The strip draws it in an `InfoTip`, so a tap and a key reach it. */
  help?: readonly string[];
}

export interface ProgramGroup {
  key: ProgramGroupKey;
  label: string;
  facts: ProgramFact[];
}

export const PROGRAM_LABEL = "Delivery and health";
export const PROGRAM_WORDS: Record<ProgramGroupKey, string> = {
  flow: "Flow today",
  now: "Now",
  health: "Health",
  plan: "Plan",
};
export const FACT_WORDS = {
  merged: "Merged",
  released: "Released",
  next: "Next release",
  release: "Release",
  working: "Working",
  ci: "On CI",
  merge: "Merge queue",
  people: "Waits on people",
  main: "Main",
  quota: "Quota",
  disk: "Disk",
  orch: "Orchestrator",
  rung: "Rung",
} as const;
export const LIVE_WORD = "live";
export const QUIET_WORD = "quiet";
/** The most machines that the strip names. The rest read "+N". */
export const MACHINES_MAX = 4;
/** AMR-20: the longest machine name that the strip shows whole. A longer name is cut, and its tip holds it. */
export const MACHINE_NAME_MAX = 24;

/** AMR-20. A machine name of the strip: cut to `MACHINE_NAME_MAX` letters and "…" when it is longer. */
export function stripMachineName(host: string): string {
  const letters = [...host];
  return letters.length > MACHINE_NAME_MAX ? `${letters.slice(0, MACHINE_NAME_MAX).join("")}…` : host;
}

/**
 * A session with no event for this long is not live, whatever its state. It
 * mirrors `MAP_QUIET_AFTER_S` of the summary read (2 hours).
 */
export const LIVE_WITHIN_MS = 2 * 60 * 60 * 1000;

/**
 * A session that works now, by its OWN state from the read (`ownState`). A
 * session that waits, or waits on a person, is live at every age: the read
 * never marks a wait quiet (`quiet` in `agent_summary.py`). A working session
 * is live when its last event is at most 2 hours old. A working session with
 * no time trusts its state. The lens state will not do: SW-109 maps a quiet
 * orchestrator with a live lane to Waiting.
 */
export function isLive(s: Pick<LensSession, "ownState" | "lastAt" | "stopped">, nowMs: number): boolean {
  // MCAP-6d: its machine is down, so a declared wait is no sign of life.
  if (s.stopped) return false;
  if (s.ownState === "waiting" || s.ownState === "waiting_on_person") return true;
  if (s.ownState !== "working") return false;
  const at = Date.parse(s.lastAt ?? "");
  return Number.isNaN(at) || nowMs - at <= LIVE_WITHIN_MS;
}

/** The read options of the strip. `truncated`: the read holds only the first sessions. */
export interface ProgramRead {
  nowMs: number;
  truncated?: boolean;
  /**
   * AMR-20c: the sessions that the whole map shows (`WholeTree.sessions`). The
   * machines of the Health line are then theirs, so its names and "+N" agree
   * with "N machines" of the scale group. Absent under Active, which has no
   * scale group.
   */
  mapSessions?: readonly LensSession[] | null;
  /** AMR-16: the wait share of the read. Absent or null: no fact. */
  waitShare?: MapWaitShare | null;
  /** AMR-16: a People choice narrows the map. The wait share counts everyone, so it hides then. */
  peopleFiltered?: boolean;
  /** AMR-16: the viewer is an admin (`viewer` of the read). Any other viewer counts only the runs they can see. */
  admin?: boolean;
}

/* ── AMR-16: the wait share ─────────────────────────────────────────────── */

/** The words of the wait share. "of run time", never "of cycle time" (owner, 2026-12-09). */
export const WAIT_SHARE_COPY = {
  label: "Wait share",
  asks: "Asks only: the time from an agent's question to the person's answer.",
  window: "Runs that ended today, in UTC.",
  rule: "Person time / (person time + agent time).",
  reach: "Only the runs you can see.",
} as const;

/** "62% of run time today". The share rounds to a whole percent. */
export function waitShareText(share: number): string {
  return `${Math.round(share * 100)}% of run time today`;
}

/** "8 runs, 5 finished tasks". */
export function waitShareCounts(runs: number, finished: number): string {
  return `${runs} ${runs === 1 ? "run" : "runs"}, ${finished} finished ${finished === 1 ? "task" : "tasks"}`;
}

/**
 * AMR-16 (task 4299). The fact "Wait share 62% of run time today", in the
 * Flow today group. Null with no wait share in the read, and under a People
 * choice: the server counts the runs of everyone that the viewer can see, so
 * the figure would not match the narrowed map. Its help holds the rule and
 * the counts, and for a viewer who is not an admin, the reach.
 */
export function waitShareFact(read: Pick<ProgramRead, "waitShare" | "peopleFiltered" | "admin">): ProgramFact | null {
  const share = read.waitShare;
  if (!share || read.peopleFiltered) return null;
  const help = [
    WAIT_SHARE_COPY.asks,
    WAIT_SHARE_COPY.window,
    WAIT_SHARE_COPY.rule,
    `${waitShareCounts(share.runs, share.finished_tasks)}.`,
    ...(read.admin ? [] : [WAIT_SHARE_COPY.reach]),
  ];
  return { key: "wait_share", label: WAIT_SHARE_COPY.label, value: waitShareText(share.share), filter: null, help };
}

const blank = (key: string, label: string): ProgramFact => ({ key, label, value: null, filter: null });

function nowGroup(sessions: readonly LensSession[], board: BatonBoard, truncated: boolean): ProgramGroup {
  // A truncated read holds the first sessions only, so each count is a floor.
  // That includes 0: a session past the cut can hold it.
  const count = (n: number): string => (truncated ? `${n}+` : String(n));
  const ci = board.stations.find((r) => r.key === "ci")!;
  const merge = board.stations.find((r) => r.key === "merge")!;
  const waits = board.people.reduce((n, r) => n + r.count, 0);
  const oldest = board.people.reduce<number | null>(
    (at, r) => (r.oldestS === null ? at : Math.max(at ?? 0, r.oldestS)),
    null,
  );
  const station = (key: StationKey, label: string, row: typeof ci): ProgramFact =>
    row.data
      ? { key, label, value: count(row.count), filter: row.count > 0 ? { kind: "station", station: key } : null }
      : blank(key, label);
  return {
    key: "now",
    label: PROGRAM_WORDS.now,
    facts: [
      { key: "working", label: FACT_WORDS.working, value: count(sessions.filter((s) => s.state === "working").length), filter: null },
      station("ci", FACT_WORDS.ci, ci),
      station("merge", FACT_WORDS.merge, merge),
      {
        key: "people",
        label: FACT_WORDS.people,
        value: waits > 0 && oldest !== null ? `${count(waits)}, ${OLDEST_WORD} ${ageWords(oldest)}` : count(waits),
        // The People rows are sorted oldest first (`batonBoard`).
        filter: board.people[0] ? { kind: "people", person: board.people[0].person } : null,
      },
    ],
  };
}

/**
 * The machine facts of the Health line (AMR-10, AMR-20c). A machine with no
 * live session has no fact. The line names at most `MACHINES_MAX` machines,
 * the most live first, and "+N" stands for the others.
 *
 * With `mapSessions` (All), the machines are those of the map, from
 * `namedMachines`: the helper of "N machines". So "+N" covers each machine
 * that the line does not name, a quiet one too, and its tip lists them. With no
 * live machine it reads "+N quiet". Live agents with no machine named come
 * after it, outside the count.
 *
 * With none (Active, and the phone), only a machine with a live session counts,
 * and the live agents with no machine named stand among them, as in AMR-10.
 */
function machineFacts(sessions: readonly LensSession[], nowMs: number, mapSessions: readonly LensSession[] | null): ProgramFact[] {
  const live = (list: readonly LensSession[]): LensSession[] => list.filter((s) => isLive(s, nowMs));
  const { named, unnamed } = namedMachines(mapSessions ?? live(sessions));
  interface Row {
    key: string;
    name: string;
    /** The word that breaks a tie of the live counts. AMR-10 sorted the unnamed group as "Not reported". */
    sort: string;
    live: number;
  }
  const rows: Row[] = named.map((m) => ({ key: `machine:${m.host}`, name: m.host, sort: m.host, live: live(m.sessions).length }));
  const rest: Row = { key: "machines:unnamed", name: NO_MACHINE_WORD, sort: NOT_REPORTED, live: live(unnamed).length };
  if (!mapSessions && rest.live > 0) rows.push(rest);
  rows.sort((a, b) => b.live - a.live || a.sort.localeCompare(b.sort));
  const fact = (row: Row): ProgramFact => {
    const label = stripMachineName(row.name);
    return { key: row.key, label, value: `${row.live} ${LIVE_WORD}`, filter: null, ...(label !== row.name ? { title: row.name } : {}) };
  };
  const shown = rows.filter((row) => row.live > 0).slice(0, MACHINES_MAX);
  const hidden = rows.slice(shown.length);
  const facts = shown.map(fact);
  if (hidden.length > 0) {
    const label = shown.length > 0 ? `+${hidden.length}` : `+${hidden.length} ${QUIET_WORD}`;
    facts.push({ key: "machines:more", label, value: "", filter: null, title: hidden.map((row) => row.name).join(", ") });
  }
  if (mapSessions && rest.live > 0) facts.push(fact(rest));
  return facts;
}

function healthGroup(sessions: readonly LensSession[], nowMs: number, mapSessions: readonly LensSession[] | null): ProgramGroup {
  const facts: ProgramFact[] = [blank("main", FACT_WORDS.main)];
  facts.push(...machineFacts(sessions, nowMs, mapSessions));
  facts.push(blank("quota", FACT_WORDS.quota), blank("disk", FACT_WORDS.disk));
  facts.push(orchFact(sessions, nowMs));
  return { key: "health", label: PROGRAM_WORDS.health, facts };
}

/**
 * The orchestrator: a session that dispatched a lane, with no dispatcher on the
 * map. "live" when one of them is live by its own state. "quiet · 3 d" in the
 * warning tone when each is quiet: the age is that of the newest event of any
 * of them. "—" when the map holds none.
 */
function orchFact(sessions: readonly LensSession[], nowMs: number): ProgramFact {
  const orchs = sessions.filter((s) => s.dispatchers.length === 0 && s.dispatched.length > 0);
  if (orchs.length === 0) return blank("orch", FACT_WORDS.orch);
  if (orchs.some((s) => isLive(s, nowMs))) return { key: "orch", label: FACT_WORDS.orch, value: LIVE_WORD, filter: null };
  const newest = Math.max(...orchs.map((s) => Date.parse(s.lastAt ?? "")).filter((at) => !Number.isNaN(at)));
  const value = Number.isFinite(newest) ? `${QUIET_WORD} · ${ageWords(Math.max(0, (nowMs - newest) / 1000))}` : QUIET_WORD;
  return { key: "orch", label: FACT_WORDS.orch, value, filter: null, tone: "warn" };
}

/** AMR-6. The word of the release fact for each stage of the newest release job. */
export const RELEASE_WORDS: Record<Exclude<JobState, "unknown">, string> = {
  running: "running",
  queued: "queued",
  open: "open",
  failed: "failed",
  passed: "done",
};

/** "21:30": the UTC time of an ISO time, or "" when it does not parse. AMR-11 reads it too. */
export function utcClock(iso: string | null): string {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return "";
  const d = new Date(at);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

/**
 * AMR-6 (task 4205). The newest release: the newest job of the kind `release`
 * of the sessions in scope. The strip reads "Release running", "Release
 * queued", "Release failed", or "Release done 21:30", with the UTC time of its
 * end. "Release —" with no such job. A job that its parent ended first tells
 * no stage, so it does not count.
 */
export function releaseFact(sessions: readonly Pick<LensSession, "jobRows">[]): ProgramFact {
  const newest = sessions
    .flatMap((s) => s.jobRows)
    .filter((j) => j.job === "release" && j.jobState !== "unknown")
    .sort((a, b) => (a.age ?? Infinity) - (b.age ?? Infinity) || a.id.localeCompare(b.id))[0];
  if (!newest || newest.jobState === "unknown") return blank("release", FACT_WORDS.release);
  const word = RELEASE_WORDS[newest.jobState];
  const at = newest.jobState === "passed" ? utcClock(newest.lastAt) : "";
  return { key: "release", label: FACT_WORDS.release, value: at ? `${word} ${at}` : word, filter: null };
}

/**
 * The order of the strip, on the map line and on the phone. Now comes first:
 * the first question of a PM is what moves now. Then Health, Flow today and Plan.
 */
export const PROGRAM_ORDER: readonly ProgramGroupKey[] = ["now", "health", "flow", "plan"];

/**
 * The four groups of the strip in `PROGRAM_ORDER`, for the sessions in scope
 * (the People choice) and their `batonBoard`. The board is the one count of
 * the rail, so "On CI" and the CI station never disagree.
 */
export function programStrip(sessions: readonly LensSession[], board: BatonBoard, read: ProgramRead): ProgramGroup[] {
  const waits = waitShareFact(read);
  const groups: Record<ProgramGroupKey, ProgramGroup> = {
    now: nowGroup(sessions, board, read.truncated ?? false),
    health: healthGroup(sessions, read.nowMs, read.mapSessions ?? null),
    flow: {
      key: "flow",
      label: PROGRAM_WORDS.flow,
      facts: [
        blank("merged", FACT_WORDS.merged),
        blank("released", FACT_WORDS.released),
        blank("next", FACT_WORDS.next),
        releaseFact(sessions),
        // AMR-16: absent with no figure, never a "—" in its place.
        ...(waits ? [waits] : []),
      ],
    },
    plan: { key: "plan", label: PROGRAM_WORDS.plan, facts: [blank("rung", FACT_WORDS.rung)] },
  };
  return PROGRAM_ORDER.map((key) => groups[key]);
}

/** True when no fact of the group has data today. The group then reads its label and one "—". */
export function groupEmpty(group: ProgramGroup): boolean {
  return group.facts.every((f) => f.value === null);
}

/** "On CI 2", "Merge queue —", "metorite-home 3 live", "+2". */
export function factText(fact: ProgramFact): string {
  if (fact.value === null) return `${fact.label} ${NO_DATA}`;
  return fact.value ? `${fact.label} ${fact.value}` : fact.label;
}

/** "Flow today —", or "Now: Working 4 · On CI 2 · Merge queue — · Waits on people 0". */
export function groupText(group: ProgramGroup): string {
  if (groupEmpty(group)) return `${group.label} ${NO_DATA}`;
  return `${group.label}: ${group.facts.map(factText).join(" · ")}`;
}

/** True when the filter of a fact is on now. */
export function filterOn(filter: ProgramFilter | null, station: StationKey | null): boolean {
  return filter?.kind === "station" && filter.station === station;
}

/* ── AMR-7: the scale group of the whole map ────────────────────────────── */

/**
 * What a number of the scale group does. A level opens the whole map down to
 * that level and folds what is under it (`foldsToLevel`). "Working now"
 * narrows the map to the working agents, and a second click clears it.
 */
export type ScaleFilter =
  | { kind: "level"; level: ScaleLevel }
  | { kind: "working" }
  /** AMR-8: narrows the map to the teams of one topology. A second click clears it. */
  | { kind: "topology"; topology: Topology };

export interface ScaleFact {
  key: string;
  /** The tip of the fact, when its number needs one. */
  title?: string;
  /** "3 people", "14 working now", or the note of the done fold. */
  text: string;
  /** `null`: plain text, as the note of the done fold. */
  filter: ScaleFilter | null;
}

export const SCALE_LABEL = "The whole map";
export const SCALE_WORDS = {
  people: ["person", "people"],
  machines: ["machine", "machines"],
  orchestrators: ["orchestrator", "orchestrators"],
  agents: ["agent", "agents"],
  subagents: ["subagent", "subagents"],
} as const satisfies Record<ScaleLevel, readonly [string, string]>;
export const WORKING_NOW = "working now";
/** The note of the done fold past `WHOLE_NODES_MAX` nodes. */
export const DONE_FOLDED_NOTE = "Done folded: over 1,500 nodes";

const SCALE_ORDER: readonly ScaleLevel[] = ["people", "machines", "orchestrators", "agents", "subagents"];

/**
 * The scale group of the strip, on the whole map only: "3 people · 4 machines
 * · 9 orchestrators · 72 agents · 31 subagents · 14 working now".
 *
 * A count reads "N+" only when the read left out what it counts. `cut` is the
 * `truncated_counts` of the tree read: the sessions, the agents, the people,
 * the machines and the working agents take "+" when `cut.sessions` > 0, and the
 * sub-agents when `cut.subagents` > 0. With no `cut` (not a tree read),
 * `truncated` sets "+" on each count. With `doneFolded`, the last fact says
 * that the done sessions stay folded.
 */
export function scaleFacts(
  counts: ScaleCounts,
  read: { cut?: MapCut | null; truncated?: boolean; doneFolded?: boolean } = {},
): ScaleFact[] {
  const sessionsCut = read.cut ? read.cut.sessions > 0 : Boolean(read.truncated);
  const subsCut = read.cut ? read.cut.subagents > 0 : Boolean(read.truncated);
  const n = (v: number, cut: boolean) => (cut ? `${v}+` : String(v));
  const facts: ScaleFact[] = SCALE_ORDER.map((level) => {
    const [one, many] = SCALE_WORDS[level];
    const v = counts[level];
    const fact: ScaleFact = {
      key: level,
      text: `${n(v, level === "subagents" ? subsCut : sessionsCut)} ${v === 1 ? one : many}`,
      filter: { kind: "level", level },
    };
    // The tip of "N machines" says that some agents name no machine. It keeps the "+" of a cut.
    if (level === "machines" && counts.unnamed > 0) fact.title = `${fact.text}, ${UNNAMED_TIP_WORDS}`;
    return fact;
  });
  facts.push({ key: "working", text: `${n(counts.working, sessionsCut)} ${WORKING_NOW}`, filter: { kind: "working" } });
  if (read.doneFolded) facts.push({ key: "done-folded", text: DONE_FOLDED_NOTE, filter: null });
  return facts;
}

/**
 * AMR-8 (task 4209). The topology counts of the scale group: "2 pipelines · 1
 * fan-out". Each count is a filter of the teams of its topology. Its tip says
 * how many of them the map inferred. A topology with no team is left out.
 */
export function topologyFacts(counts: readonly TopologyCount[]): ScaleFact[] {
  return counts.map((c) => {
    const [one, many] = TOPOLOGY_COUNT_WORDS[c.topology];
    const fact: ScaleFact = {
      key: `topology:${c.topology}`,
      text: `${c.teams} ${c.teams === 1 ? one : many}`,
      filter: { kind: "topology", topology: c.topology },
    };
    if (c.inferred > 0) fact.title = inferredTitle(c.inferred);
    return fact;
  });
}

/**
 * The `truncated` of the program strip and the scale group. A tree read says
 * what it cut: its Now counts take "+" only when it left out sessions, never
 * for the sub-agent cap alone. Any other read keeps its `truncated`.
 */
export function sessionsCut(map: { truncated: boolean; cut?: MapCut }): boolean {
  return map.cut ? map.cut.sessions > 0 : map.truncated;
}
