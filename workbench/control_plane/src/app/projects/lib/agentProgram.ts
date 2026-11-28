/**
 * The Agents view · the program strip (WS-MCP AMR-10, task 4228,
 * `agent_coordination.md` §5.12).
 *
 * One line above the map, in four groups: Flow today, Now, Health and Plan.
 * This file draws nothing and reads nothing, so a vitest proves each rule
 * (fence: `agentProgram.test.ts`).
 *
 * ⚠️ It adds no fact. Each number comes from the summary read through the
 * lens model, or from the AMR-9 `batonBoard`. A fact that no read gives today
 * reads "—", never a 0: a 0 would claim that nothing happened.
 *
 * What fills each "—" (one place, so the next slice finds it):
 * - Flow today, merged and released: the release record of SW-72 (task 1918,
 *   `pm_release_events`). It holds the deployed commit and the merged pull
 *   requests. Next release: no row yet. The release slots are a rule of one
 *   organization, so the read must give them.
 * - Now, Merge queue: SW-117, SW-118 and SW-119, through `stationOf` in
 *   `agentBaton.ts`. Then this strip reads the station with no change here.
 * - Health, main green or red: no row yet. A server read of the CI state of
 *   main is needed.
 * - Health, quota and disk of each machine: the heartbeat of SW-77 (task
 *   1923, `agent_box_health`), which needs a quota and a disk field too.
 * - Plan, the current rung and its demo: the Order view of WS-ORD (ORD-1 to
 *   ORD-5, epic task 4068) and a read of the rung. Neither exists today.
 */
import { NOT_REPORTED } from "./agentPlace";
import { type BatonBoard, type StationKey, ageWords } from "./agentBaton";
import { NO_DATA, OLDEST_WORD } from "./agentMap";
import { type LensSession } from "./agentLenses";
import { type ScaleCounts, type ScaleLevel } from "./agentTree";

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
export function isLive(s: Pick<LensSession, "ownState" | "lastAt">, nowMs: number): boolean {
  if (s.ownState === "waiting" || s.ownState === "waiting_on_person") return true;
  if (s.ownState !== "working") return false;
  const at = Date.parse(s.lastAt ?? "");
  return Number.isNaN(at) || nowMs - at <= LIVE_WITHIN_MS;
}

/** The read options of the strip. `truncated`: the read holds only the first sessions. */
export interface ProgramRead {
  nowMs: number;
  truncated?: boolean;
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

function healthGroup(sessions: readonly LensSession[], nowMs: number): ProgramGroup {
  const lanes = new Map<string, number>();
  for (const s of sessions) {
    if (!isLive(s, nowMs)) continue;
    const host = s.host ?? NOT_REPORTED;
    lanes.set(host, (lanes.get(host) ?? 0) + 1);
  }
  // Only a machine with a live session. A machine whose sessions are quiet is left out.
  const machines = [...lanes.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const facts: ProgramFact[] = [blank("main", FACT_WORDS.main)];
  for (const [host, live] of machines.slice(0, MACHINES_MAX)) {
    facts.push({ key: `machine:${host}`, label: host, value: `${live} ${LIVE_WORD}`, filter: null });
  }
  if (machines.length > MACHINES_MAX) {
    facts.push({ key: "machines:more", label: `+${machines.length - MACHINES_MAX}`, value: "", filter: null });
  }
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

/**
 * The four groups of the strip, for the sessions in scope (the People choice)
 * and their `batonBoard`. The board is the one count of the rail, so "On CI"
 * and the CI station never disagree.
 */
export function programStrip(sessions: readonly LensSession[], board: BatonBoard, read: ProgramRead): ProgramGroup[] {
  return [
    {
      key: "flow",
      label: PROGRAM_WORDS.flow,
      facts: [blank("merged", FACT_WORDS.merged), blank("released", FACT_WORDS.released), blank("next", FACT_WORDS.next)],
    },
    nowGroup(sessions, board, read.truncated ?? false),
    healthGroup(sessions, read.nowMs),
    { key: "plan", label: PROGRAM_WORDS.plan, facts: [blank("rung", FACT_WORDS.rung)] },
  ];
}

/** True when no fact of the group has data today. The group then reads its label and one "—". */
export function groupEmpty(group: ProgramGroup): boolean {
  return group.facts.every((f) => f.value === null);
}

/**
 * The facts that the map line draws: only the facts with data, so the line
 * stays short. The phone list keeps every fact.
 */
export function lineFacts(group: ProgramGroup): ProgramFact[] {
  return group.facts.filter((f) => f.value !== null);
}

/**
 * The order of the map line. Health comes first, so the state of the
 * orchestrator stays in view in a narrow pane.
 */
export const LINE_ORDER: readonly ProgramGroupKey[] = ["health", "now", "flow", "plan"];
/** The short name of a group with no data, in the tail of the map line. */
export const SHORT_WORDS: Record<ProgramGroupKey, string> = { flow: "Flow", now: "Now", health: "Health", plan: "Plan" };
export const NO_DATA_YET = "No data yet";

/** The map line: the groups with data in `LINE_ORDER`, and the tail of what it leaves out. */
export interface ProgramLine {
  groups: ProgramGroup[];
  /** The names that the line leaves out, in the order of the strip: a whole group, or one fact. */
  missing: string[];
}

/**
 * The map line of the strip. It leaves out each group with no data, and each
 * "—" fact of the other groups. The tail names them all, so no fact is lost.
 */
export function programLine(groups: readonly ProgramGroup[]): ProgramLine {
  // The tail keeps the order of the strip (Flow, Now, Health, Plan), as the phone list does.
  const missing: string[] = [];
  for (const g of groups) {
    if (groupEmpty(g)) missing.push(SHORT_WORDS[g.key]);
    else for (const f of g.facts) if (f.value === null) missing.push(f.label);
  }
  const shown = LINE_ORDER.map((key) => groups.find((g) => g.key === key)).filter(
    (g): g is ProgramGroup => !!g && !groupEmpty(g),
  );
  return { groups: shown, missing };
}

/** "No data yet: Flow, Main, Quota, Disk, Plan", or "" when nothing is left out. */
export function missingText(missing: readonly string[]): string {
  return missing.length ? `${NO_DATA_YET}: ${missing.join(", ")}` : "";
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
export type ScaleFilter = { kind: "level"; level: ScaleLevel } | { kind: "working" };

export interface ScaleFact {
  key: string;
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
 * · 9 orchestrators · 72 agents · 31 subagents · 14 working now". A truncated
 * read holds the first sessions only, so each count reads "N+". With
 * `doneFolded`, the done sessions stay folded, and the last fact says so.
 */
export function scaleFacts(
  counts: ScaleCounts,
  read: { truncated?: boolean; doneFolded?: boolean } = {},
): ScaleFact[] {
  const n = (v: number) => (read.truncated ? `${v}+` : String(v));
  const facts: ScaleFact[] = SCALE_ORDER.map((level) => {
    const [one, many] = SCALE_WORDS[level];
    return { key: level, text: `${n(counts[level])} ${counts[level] === 1 ? one : many}`, filter: { kind: "level", level } };
  });
  facts.push({ key: "working", text: `${n(counts.working)} ${WORKING_NOW}`, filter: { kind: "working" } });
  if (read.doneFolded) facts.push({ key: "done-folded", text: DONE_FOLDED_NOTE, filter: null });
  return facts;
}
