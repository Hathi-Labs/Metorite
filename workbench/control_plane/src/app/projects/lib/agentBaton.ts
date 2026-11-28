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
 * `waiting_until`, the run state, the dispatcher lines and the AMR-5b context
 * rows. A holder that the read does not name reads "another agent" or "a
 * person", with no name.
 */
import { agentMarkFill, agentStateChip } from "@/lib/statusAccent";

import { type LensModel, type LensSession } from "./agentLenses";
import {
  ANOTHER_AGENT,
  A_PERSON,
  A_SUB_AGENT,
  NO_DATA,
  OLDEST_WORD,
  PAST_DUE_WORD,
  STATION_WORDS,
  STUCK_WORD,
  type MapRun,
} from "./agentMap";
import { type AgentWaitingOn } from "./agentRuns";

/** The stations of the delivery rail, in delivery order. Each has a fixed place. */
export type StationKey = keyof typeof STATION_WORDS;
export const STATION_ORDER: readonly StationKey[] = ["review", "ci", "merge", "release", "live"];

/** How stuck a baton is. `late` draws amber and `failed` draws red. */
export type BatonTone = "ok" | "late" | "failed";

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

function holderOfRun(run: MapRun, s: LensSession): BatonHolder | null {
  if (run.waiting_on === "agent") {
    return { kind: "agent", sessionId: s.dispatchers[0] ?? null, contextId: s.dispatchers[0] ? null : (s.contexts[0] ?? null) };
  }
  if (run.waiting_on === "member" || (!run.quiet && run.state === "awaiting")) return { kind: "person", person: s.person };
  if (run.waiting_on) {
    const station = stationOf(run.waiting_on);
    return station ? { kind: "station", station } : null;
  }
  return null;
}

function pastDue(until: string | null, nowMs: number): boolean {
  const at = Date.parse(until ?? "");
  return !Number.isNaN(at) && at < nowMs;
}

function personTone(ageS: number | null): BatonTone {
  if (ageS !== null && ageS >= PERSON_STUCK_S) return "failed";
  return ageS !== null && ageS >= PERSON_LATE_S ? "late" : "ok";
}

/**
 * THE baton rule. One baton per session, the most urgent first: a failed run,
 * then a wait past its `waiting_until`, then a person, then the delivery order
 * of the stations, then another agent. A tie takes the oldest wait, then the
 * run id. With no run that waits, a session that needs a person gives the
 * person, and a session with a working sub-agent gives the sub-agent.
 */
export function batonOf(s: LensSession, nowMs: number): Baton | null {
  const found = s.runs.flatMap((run) => {
    const holder = holderOfRun(run, s);
    if (!holder) return [];
    const ageS = waitAgeS(run, nowMs);
    const late = holder.kind !== "person" && pastDue(run.waiting_until, nowMs);
    const tone: BatonTone =
      run.state === "failed" ? "failed" : holder.kind === "person" ? personTone(ageS) : late ? "late" : "ok";
    const rank =
      run.state === "failed"
        ? 0
        : late
          ? 1
          : holder.kind === "person"
            ? 2
            : holder.kind === "station"
              ? 3 + STATION_ORDER.indexOf(holder.station)
              : 3 + STATION_ORDER.length;
    return [{ baton: { sessionId: s.id, runId: run.run_id, holder, tone, ageS }, rank, id: run.run_id }];
  });
  found.sort((a, b) => a.rank - b.rank || (b.baton.ageS ?? -1) - (a.baton.ageS ?? -1) || a.id.localeCompare(b.id));
  if (found[0]) return found[0].baton;
  if (s.state === "you" || s.askedOf !== null) {
    const at = Date.parse(s.lastAt ?? "");
    const ageS = Number.isNaN(at) ? null : Math.max(0, Math.floor((nowMs - at) / 1000));
    return { sessionId: s.id, runId: null, holder: { kind: "person", person: s.person }, tone: personTone(ageS), ageS };
  }
  if (s.subs.working > 0) return { sessionId: s.id, runId: null, holder: { kind: "child" }, tone: "ok", ageS: null };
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

const TONE_RANK: Record<BatonTone, number> = { ok: 0, late: 1, failed: 2 };

function worse(a: BatonTone, b: BatonTone): BatonTone {
  return TONE_RANK[b] > TONE_RANK[a] ? b : a;
}

function older(a: number | null, b: number | null): number | null {
  if (a === null) return b;
  return b === null ? a : Math.max(a, b);
}

/** The batons of the sessions in scope, and the counts of the rail. */
export function batonBoard(sessions: readonly LensSession[], nowMs: number): BatonBoard {
  const batons = new Map<string, Baton>();
  const stations = new Map<StationKey, StationRow>(
    STATION_ORDER.map((key) => [key, { key, count: 0, oldestS: null, tone: "ok", data: stationHasData(key), sessions: [] }]),
  );
  const people = new Map<string, PersonRow>();
  for (const s of sessions) {
    const baton = batonOf(s, nowMs);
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

/** "past due" for a late baton, "failed" for a stuck one, else "". */
export function toneWord(tone: BatonTone): string {
  return tone === "late" ? PAST_DUE_WORD : tone === "failed" ? STUCK_WORD : "";
}

/** "CI · 4 · oldest 20 min". A station with no data today: "Merge queue · 0 · —". */
export function stationText(row: StationRow): string {
  if (!row.data) return `${STATION_WORDS[row.key]} · 0 · ${NO_DATA}`;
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
 * `awaiting`, `failed` is red, and `ok` is the neutral `waiting`.
 */
export function toneKey(tone: BatonTone): string {
  return tone === "late" ? "awaiting" : tone === "failed" ? "failed" : "waiting";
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
 * Who holds the baton, in words. A name comes only from the map: a session
 * card, a context row or the person of the session. Else "another agent" or
 * "a person".
 */
export function holderWords(baton: Baton, model: Pick<LensModel, "byId" | "contexts">, nameOf: (email: string) => string): string {
  const h = baton.holder;
  if (h.kind === "station") return STATION_WORDS[h.station];
  if (h.kind === "person") return personName(h.person, nameOf);
  if (h.kind === "child") return A_SUB_AGENT;
  const name = h.sessionId
    ? model.byId.get(h.sessionId)?.name
    : h.contextId
      ? model.contexts.find((c) => c.id === h.contextId)?.name
      : undefined;
  return name?.trim() || ANOTHER_AGENT;
}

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
