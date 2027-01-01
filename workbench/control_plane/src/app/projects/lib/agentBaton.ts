/**
 * The Agents view · who holds the work now (WS-MCP AMR-9, task 4227,
 * `agent_coordination.md` §5.12).
 *
 * Each agent card has at most ONE baton: the holder of its work now. A holder
 * is a station of the delivery rail (Review, CI, Merge queue, Release, Live),
 * the People row of a person, another agent card, or a sub-agent. The map
 * draws one line from the card to its holder. This file draws nothing and
 * reads nothing, so a vitest proves each rule (fence: `agentBaton.test.ts`).
 *
 * ⚠️ It adds no fact. A holder comes from the summary read only: `waiting_on`,
 * `waiting_until`, the run state, the dispatcher lines, the AMR-5b context
 * rows and the SW-116 job counts. The card words and the line read the one
 * run that `batonRun` (`agentLenses.ts`) picks. A holder that the map does not
 * draw reads "another agent" or "a person", with no name.
 */
import { agentMarkFill, agentStateChip } from "@/lib/statusAccent";

import { type LensSession, batonRun, waitedAgent } from "./agentLenses";
import {
  A_PERSON,
  LATE_WORD,
  NO_DATA,
  OLDEST_WORD,
  STATION_WORDS,
  STUCK_WORD,
} from "./agentMap";
import { type AgentWaitingOn } from "./agentRuns";

/** The stations of the delivery rail, in delivery order. Each has a fixed place. */
export type StationKey = keyof typeof STATION_WORDS;
export const STATION_ORDER: readonly StationKey[] = ["review", "ci", "merge", "release", "live"];

/**
 * How stuck a baton is. `late` draws amber and reads "late". `stuck` draws red
 * and reads "late": a person wait over 24 hours. `failed` draws red and reads
 * "failed": the session has a failed job (SW-116).
 */
export type BatonTone = "ok" | "late" | "stuck" | "failed";

export type BatonHolder =
  | { kind: "station"; station: StationKey }
  /** The People row of the person who owns the session on the map. */
  | { kind: "person"; person: string }
  /**
   * Another agent. `sessionId` is its dispatcher on the map, or `contextId`
   * the AMR-5b context node. Both `null`: the map does not hold it.
   */
  | { kind: "agent"; sessionId: string | null; contextId: string | null }
  /** A sub-agent holds the work. It draws no line. */
  | { kind: "child" };

export interface Baton {
  sessionId: string;
  /** The run that holds the baton, or `null` when the session state gave it. */
  runId: string | null;
  holder: BatonHolder;
  tone: BatonTone;
  /** Seconds since the wait started, or `null` when the read gives no time. */
  ageS: number | null;
}

/** A person wait reads amber after 4 hours and red after 24 hours. */
export const PERSON_LATE_S = 4 * 3600;
export const PERSON_STUCK_S = 24 * 3600;

/**
 * THE one place where a wait becomes a station. `review`, `ci` and `deploy`
 * have data today. Merge queue and Live have none: SW-117, SW-118 and SW-119
 * add their data. Then this function maps the new words, behind a feature
 * check of the read, and no second path draws them.
 */
export function stationOf(on: AgentWaitingOn): StationKey | null {
  if (on === "review") return "review";
  if (on === "ci") return "ci";
  if (on === "deploy") return "release";
  return null;
}

/** True when the read can fill the station today. See `stationOf`. */
export function stationHasData(key: StationKey): boolean {
  return key === "review" || key === "ci" || key === "release";
}

function personTone(ageS: number | null): BatonTone {
  if (ageS !== null && ageS >= PERSON_STUCK_S) return "stuck";
  return ageS !== null && ageS >= PERSON_LATE_S ? "late" : "ok";
}

/**
 * The baton of a session at `nowMs`. The run is the pick of `batonRun`, so
 * the card words say the same holder. `review`, `ci` and `deploy` go to their
 * station, a person wait to the People row of the session's person, and an
 * agent wait to `waitedAgent`. A failed job (SW-116) draws the baton red.
 * With no run that waits, a session that needs a person gives the person, and
 * a session with a working sub-agent gives the sub-agent. `inScope`: the
 * sessions that a line can reach (`waitedAgent`). A session that stopped with
 * its machine (MCAP-6d) waits on nothing, so no station counts it.
 */
export function batonOf(s: LensSession, nowMs: number, inScope?: ReadonlySet<string> | null): Baton | null {
  if (s.stopped) return null;
  const failed = s.failedJobs > 0;
  const pick = batonRun(s, nowMs);
  if (pick) {
    let holder: BatonHolder | null;
    if (pick.on === "member") holder = { kind: "person", person: s.person };
    else if (pick.on === "agent") holder = { kind: "agent", ...(waitedAgent(s, inScope) ?? { sessionId: null, contextId: null }) };
    else {
      const station = stationOf(pick.on);
      holder = station ? { kind: "station", station } : null;
    }
    if (holder) {
      const tone: BatonTone = failed
        ? "failed"
        : holder.kind === "person"
          ? personTone(pick.ageS)
          : pick.late
            ? "late"
            : "ok";
      return { sessionId: s.id, runId: pick.run.run_id, holder, tone, ageS: pick.ageS };
    }
  }
  if (s.state === "you" || s.askedOf !== null) {
    const at = Date.parse(s.lastAt ?? "");
    const ageS = Number.isNaN(at) ? null : Math.max(0, Math.floor((nowMs - at) / 1000));
    const tone = failed ? "failed" : personTone(ageS);
    return { sessionId: s.id, runId: null, holder: { kind: "person", person: s.person }, tone, ageS };
  }
  if (s.subs.working > 0) {
    return { sessionId: s.id, runId: null, holder: { kind: "child" }, tone: failed ? "failed" : "ok", ageS: null };
  }
  return null;
}

/** One station of the rail. `sessions`: the cards that it holds. */
export interface StationRow {
  key: StationKey;
  count: number;
  oldestS: number | null;
  tone: BatonTone;
  /** False for a station that the read cannot fill yet. */
  data: boolean;
  sessions: string[];
}

/** One row of the People station: a person who holds a question or an approval. */
export interface PersonRow {
  person: string;
  count: number;
  oldestS: number | null;
  tone: BatonTone;
  sessions: string[];
}

export interface BatonBoard {
  /** Session id to its baton. A session that waits on nothing has none. */
  batons: ReadonlyMap<string, Baton>;
  /** The five stations, in delivery order, always. */
  stations: StationRow[];
  /** The People rows: the oldest wait first. */
  people: PersonRow[];
}

export const TONE_RANK: Record<BatonTone, number> = { ok: 0, late: 1, stuck: 2, failed: 3 };

export function worse(a: BatonTone, b: BatonTone): BatonTone {
  return TONE_RANK[b] > TONE_RANK[a] ? b : a;
}

function older(a: number | null, b: number | null): number | null {
  if (a === null) return b;
  return b === null ? a : Math.max(a, b);
}

/**
 * The batons of the sessions in scope, and the counts of the rail.
 *
 * ⚠️ Two counts, on purpose. A station counts every session in scope that it
 * holds, folded or not. A trunk node of the map counts only the lines that the
 * map draws, so its chip says "N lines drawn".
 */
export function batonBoard(sessions: readonly LensSession[], nowMs: number): BatonBoard {
  const batons = new Map<string, Baton>();
  const scope = new Set(sessions.map((s) => s.id));
  const stations = new Map<StationKey, StationRow>(
    STATION_ORDER.map((key) => [key, { key, count: 0, oldestS: null, tone: "ok", data: stationHasData(key), sessions: [] }]),
  );
  const people = new Map<string, PersonRow>();
  for (const s of sessions) {
    const baton = batonOf(s, nowMs, scope);
    if (!baton) continue;
    batons.set(s.id, baton);
    const h = baton.holder;
    const row =
      h.kind === "station"
        ? stations.get(h.station)!
        : h.kind === "person"
          ? (people.get(h.person) ?? { person: h.person, count: 0, oldestS: null, tone: "ok" as BatonTone, sessions: [] })
          : null;
    if (!row) continue;
    if (h.kind === "person") people.set(h.person, row as PersonRow);
    row.count += 1;
    row.oldestS = older(row.oldestS, baton.ageS);
    row.tone = worse(row.tone, baton.tone);
    row.sessions.push(s.id);
  }
  return {
    batons,
    stations: STATION_ORDER.map((key) => stations.get(key)!),
    people: [...people.values()].sort(
      (a, b) => (b.oldestS ?? -1) - (a.oldestS ?? -1) || a.person.localeCompare(b.person),
    ),
  };
}

/** The station filter: a station, and the People choice that it was set under. */
export interface StationPick {
  key: StationKey;
  scope: string;
}

/**
 * The station filter after a read or a change of the People choice. It ends
 * when the People choice changes, or when the read empties its station. An
 * ended filter never comes back by itself: the view stores the `null`.
 */
export function keptStation(pick: StationPick | null, board: BatonBoard, scope: string): StationPick | null {
  if (!pick || pick.scope !== scope) return null;
  return heldBy(board, pick.key) ? pick : null;
}

/** The cards that a station holds, for the station filter. `null` when it holds none. */
export function heldBy(board: BatonBoard, key: StationKey | null): ReadonlySet<string> | null {
  const row = key ? board.stations.find((s) => s.key === key) : undefined;
  return row && row.count > 0 ? new Set(row.sessions) : null;
}

/** "20 min", "2 h", "3 d": the age of the oldest wait. */
export function ageWords(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${Math.max(1, minutes)} min`;
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? `${hours} h` : `${Math.floor(hours / 24)} d`;
}

function counted(label: string, row: { count: number; oldestS: number | null; tone: BatonTone }): string {
  const parts = [label, String(row.count)];
  if (row.count > 0 && row.oldestS !== null) parts.push(`${OLDEST_WORD} ${ageWords(row.oldestS)}`);
  const word = toneWord(row.tone);
  if (word) parts.push(word);
  return parts.join(" · ");
}

/** "failed" for a failed job only, "late" for a late or stuck wait, else "". The phone list reads the same. */
export function toneWord(tone: BatonTone): string {
  return tone === "failed" ? STUCK_WORD : tone === "ok" ? "" : LATE_WORD;
}

/**
 * "CI · 4 · oldest 20 min". A station with no data today reads "Live · —",
 * never a count: a 0 would claim that nothing waits (metorite-78, 2026-11-28).
 */
export function stationText(row: StationRow): string {
  if (!row.data) return `${STATION_WORDS[row.key]} · ${NO_DATA}`;
  return counted(STATION_WORDS[row.key], row);
}

/** "Vijay Varada · 3 · oldest 2 h". A person with no address reads "a person". */
export function personRowText(row: PersonRow, nameOf: (email: string) => string): string {
  return counted(personName(row.person, nameOf), row);
}

function personName(person: string, nameOf: (email: string) => string): string {
  const name = person.trim() ? nameOf(person).trim() : "";
  return name || A_PERSON.charAt(0).toUpperCase() + A_PERSON.slice(1);
}

/**
 * The vocabulary key of a tone (`statusAccent.ts`): `late` is the amber of
 * `awaiting`, `stuck` and `failed` are the red of `failed`, and `ok` is the
 * neutral `waiting`.
 */
export function toneKey(tone: BatonTone): string {
  return tone === "late" ? "awaiting" : tone === "ok" ? "waiting" : "failed";
}

export function toneChip(tone: BatonTone): string {
  return agentStateChip(toneKey(tone));
}

export function toneMark(tone: BatonTone): string {
  return agentMarkFill(toneKey(tone));
}

/** The mark of a station that the read cannot fill yet: the idle fill. */
export const NO_DATA_MARK = agentMarkFill("stale");

/**
 * Where a click on a People row goes: the first stop of the "Needs you" pager
 * that this person holds, else the held session with the oldest wait. `stops`
 * is the order of `questionStops`. `null` when the person holds nothing.
 */
export function personStop(board: BatonBoard, person: string, stops: readonly string[]): string | null {
  const held = board.people.find((r) => r.person === person)?.sessions ?? [];
  const stop = stops.find((id) => held.includes(id));
  if (stop) return stop;
  const age = (id: string) => board.batons.get(id)?.ageS ?? -1;
  return [...held].sort((a, b) => age(b) - age(a) || a.localeCompare(b))[0] ?? null;
}
