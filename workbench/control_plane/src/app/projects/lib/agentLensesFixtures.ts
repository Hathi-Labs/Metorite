/** The fleet that the tests of the Agents lenses share. Not a test file, so an import runs no test. */
import { type AgentMap, parseAgentMap } from "./agentMap";

export const session = (id: string, over: Record<string, unknown> = {}) => ({
  id,
  person: "ana@x.test",
  name: id,
  client: "Claude Code",
  state: "working",
  last_at: "2026-11-26T11:55:00Z",
  run_count: 1,
  quiet_count: 0,
  ...over,
});
export const run = (id: string, sessionId: string, over: Record<string, unknown> = {}) => ({
  run_id: id,
  session_id: sessionId,
  task_id: `t-${id}`,
  task_number: 7,
  title: `Task of ${sessionId}`,
  state: "working",
  quiet: false,
  age: 60,
  ...over,
});
export const mapOf = (sessions: unknown[], runs: unknown[] = [], lines: unknown[] = []): AgentMap =>
  parseAgentMap({ sessions, runs, lines, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;

/** The member who looks: the one whose session asks in `fleet()`. */
export const BEN = { email: "ben@x.test" };

/** boss dispatched lane-a and lane-b (of another person). lane-a dispatched sub. solo holds nothing. */
export const fleet = () =>
  mapOf(
    [
      session("boss"),
      session("lane-a", { state: "waiting" }),
      session("lane-b", { person: "ben@x.test", state: "waiting_on_person" }),
      session("sub", { state: "quiet" }),
      session("solo", { state: "quiet" }),
    ],
    [
      run("r1", "boss"),
      run("r2", "lane-a", { state: "waiting", waiting_on: "ci", waiting_until: "2026-11-26T12:25:00Z" }),
      run("r3", "lane-b", { state: "awaiting" }),
    ],
    [
      { from: "boss", to: "lane-a" },
      { from: "boss", to: "lane-b" },
      { from: "lane-a", to: "sub" },
    ],
  );

/** A large fleet in the shape of the summary read: 3 people, 15 orchestrators, `size` sessions. */
export function bigFleet(size = 500, subsEach = 4): AgentMap {
  const states = ["waiting_on_person", "failed", "working", "working", "waiting", "quiet", "quiet", "done"];
  const people = ["ana@x.test", "ben@x.test", "cy@x.test"];
  const orchs = Array.from({ length: 15 }, (_, i) => ({ id: `o${i}`, person: people[i % 3] }));
  const sessions = orchs.map((o) =>
    session(o.id, {
      person: o.person,
      state: o.id === "o14" ? "quiet" : "working",
      subagents: { total: 0, working: 0, failed: 0, done: 0, names: [] },
    }),
  );
  const runs = orchs.map((o) => run(`r-${o.id}`, o.id));
  const lines: Array<{ from: string; to: string }> = [];
  for (let i = 0; i < size - orchs.length; i += 1) {
    const orch = orchs[i % orchs.length];
    // The last orchestrator holds idle sessions only.
    const state = orch.id === "o14" ? "quiet" : states[(i * 7) % states.length];
    const id = `s${i}`;
    sessions.push(
      session(id, {
        person: orch.person,
        state,
        host: i % 2 ? "metorite-home" : "Vijay PC",
        subagents: { total: subsEach, working: 1, failed: 1, done: subsEach - 2, names: [`builder ${i}`] },
      }),
    );
    const runState: Record<string, string> = { waiting_on_person: "awaiting", failed: "failed", done: "completed", quiet: "stale" };
    runs.push(run(`r-${id}`, id, { state: runState[state] ?? state, quiet: state === "quiet" }));
    lines.push({ from: orch.id, to: id });
  }
  if (size <= 15) lines.length = 0;
  return mapOf(sessions, runs, lines);
}

/**
 * The fleet of AMR-5, 64 sessions of two people. Ana holds 4 active agents and
 * 43 idle or done ones. Ben holds 17 idle or done ones, so nothing of Ben is
 * active. Ana's orchestrator `boss` dispatched three of the active ones.
 */
export function splitFleet(): AgentMap {
  const quiet = (id: string, i: number, over: Record<string, unknown> = {}) =>
    session(id, { state: i % 2 ? "done" : "quiet", ...over });
  return mapOf(
    [
      session("boss"),
      session("lane-1"),
      session("lane-2", { state: "waiting" }),
      session("lane-3", { state: "failed" }),
      ...Array.from({ length: 43 }, (_, i) => quiet(`a${i}`, i)),
      ...Array.from({ length: 17 }, (_, i) => quiet(`b${i}`, i, { person: "ben@x.test" })),
    ],
    [
      run("rb", "boss"),
      run("r1", "lane-1"),
      run("r2", "lane-2", { state: "waiting", waiting_on: "ci", waiting_until: "2026-11-26T12:04:00Z" }),
    ],
    [1, 2, 3].map((n) => ({ from: "boss", to: `lane-${n}` })),
  );
}

/** `size` working sessions of three people, ten to an orchestrator. */
export function workingFleet(size = 500): AgentMap {
  const people = ["ana@x.test", "ben@x.test", "cy@x.test"];
  const lines: Array<{ from: string; to: string }> = [];
  const sessions = Array.from({ length: size }, (_, i) => {
    const head = i - (i % 10);
    if (i !== head) lines.push({ from: `w${head}`, to: `w${i}` });
    return session(`w${i}`, { person: people[(head / 10) % 3] });
  });
  return mapOf(sessions, sessions.map((s) => run(`r-${s.id}`, s.id)), lines);
}

/** AMR-5b. A context row of the summary read: an orchestrator outside the project. */
export const contextRow = (id: string, person: string, project: string | null = null) => ({
  id,
  name: id,
  person,
  context: true,
  context_project: project === null ? null : { name: project },
});

/**
 * AMR-5b. Ana holds `boss` with its lane, and two lanes with no orchestrator.
 * Ben holds one lane. `ctx-ana` (Ana, outside the project) dispatched `own-1`
 * and Ben's lane. `ctx-zed` (Zed, not on the map) dispatched `own-2`.
 */
export function outsideFleet(): AgentMap {
  return mapOf(
    [
      session("boss"),
      session("lane-x"),
      session("own-1"),
      session("own-2"),
      session("ben-1", { person: "ben@x.test" }),
      contextRow("ctx-ana", "ana@x.test", "Platform"),
      contextRow("ctx-zed", "zed@x.test"),
    ],
    ["boss", "lane-x", "own-1", "own-2", "ben-1"].map((id) => run(`r-${id}`, id)),
    [
      { from: "boss", to: "lane-x" },
      { from: "ctx-ana", to: "own-1" },
      { from: "ctx-ana", to: "ben-1" },
      { from: "ctx-zed", to: "own-2" },
    ],
  );
}

/** AMR-9. The clock of `batonFleet`. */
export const BATON_NOW = Date.parse("2026-11-26T12:00:00Z");
const ago = (minutes: number): string => new Date(BATON_NOW - minutes * 60_000).toISOString();

/**
 * AMR-9. `boss` dispatched six lanes: one waits on review, two on CI, one on
 * the release, one on another agent (its dispatcher) and one on a person. Ben
 * holds a question of 5 hours. `lone` waits on an agent that the map does not
 * hold. `kid` waits on nothing, and two sub-agents work for it. `ctx-lane`
 * waits on the context `ctx` (an orchestrator outside the project).
 */
export function batonFleet(): AgentMap {
  const waits = (on: string, minutes: number, untilIn = 30) => ({
    state: "waiting",
    waiting_on: on,
    last_at: ago(minutes),
    waiting_until: new Date(BATON_NOW + untilIn * 60_000).toISOString(),
  });
  return mapOf(
    [
      session("boss"),
      session("lane-rv", { state: "waiting" }),
      session("lane-ci1", { state: "waiting" }),
      session("lane-ci2", { state: "waiting" }),
      session("lane-dp", { state: "waiting" }),
      session("lane-ag", { state: "waiting" }),
      session("lane-pe", { person: "ben@x.test", state: "waiting_on_person" }),
      session("lone", { state: "waiting" }),
      session("kid", { subagents: { total: 2, working: 2, failed: 0, done: 0, names: ["a", "b"] } }),
      session("solo"),
      session("ctx-lane", { state: "waiting" }),
      contextRow("ctx", "ana@x.test"),
    ],
    [
      run("r-boss", "boss"),
      run("r-rv", "lane-rv", waits("review", 12)),
      run("r-ci1", "lane-ci1", waits("ci", 20)),
      run("r-ci2", "lane-ci2", waits("ci", 5)),
      run("r-dp", "lane-dp", waits("deploy", 3)),
      run("r-ag", "lane-ag", waits("agent", 7)),
      run("r-pe", "lane-pe", { state: "awaiting", last_at: ago(300) }),
      run("r-lone", "lone", waits("agent", 2)),
      run("r-kid", "kid"),
      run("r-solo", "solo"),
      run("r-ctx", "ctx-lane", waits("agent", 4)),
    ],
    [
      ...["lane-rv", "lane-ci1", "lane-ci2", "lane-dp", "lane-ag", "lane-pe"].map((to) => ({ from: "boss", to })),
      { from: "ctx", to: "ctx-lane" },
    ],
  );
}

/**
 * AMR-10. The ended fold and the program strip, at `BATON_NOW`. `boss` (on
 * "Vijay PC") dispatched `live` and `fresh` (on "metorite-home"). `fresh` has
 * been quiet for 2 hours, and `old` for 3 days. `gone` ended (Done) and
 * `broke` failed, so the read sends both with no open run. Each row is a shape
 * of `_session_row` and `_run_row` (`agent_summary.py`).
 */
export function endedFleet(): AgentMap {
  return mapOf(
    [
      session("boss", { host: "Vijay PC", last_at: ago(1) }),
      session("live", { host: "metorite-home", last_at: ago(2) }),
      session("fresh", { host: "metorite-home", state: "quiet", last_at: ago(120), quiet_last_at: ago(120), quiet_count: 1 }),
      session("old", { state: "quiet", last_at: ago(3 * 24 * 60), quiet_last_at: ago(3 * 24 * 60), quiet_count: 1 }),
      session("gone", { state: "done", last_at: ago(300), run_count: 0 }),
      session("broke", { state: "failed", last_at: ago(60), run_count: 0 }),
    ],
    [
      run("r-boss", "boss", { last_at: ago(1) }),
      run("r-live", "live", { last_at: ago(2) }),
      run("r-fresh", "fresh", { state: "stale", quiet: true, last_at: ago(120) }),
      run("r-old", "old", { state: "stale", quiet: true, last_at: ago(3 * 24 * 60) }),
      run("r-gone", "gone", { state: "completed", last_at: ago(300) }),
      run("r-broke", "broke", { state: "failed", last_at: ago(60) }),
    ],
    [
      { from: "boss", to: "live" },
      { from: "boss", to: "fresh" },
    ],
  );
}

/**
 * AMR-10, the case of 2026-11-28. `boss` (on "Vijay PC") has been quiet for 3
 * days, and its lane `lane` (on "metorite-home") works. SW-109 reads the boss
 * as Waiting, but its own state from the read is `quiet`.
 */
export function quietBossFleet(): AgentMap {
  const days3 = ago(3 * 24 * 60);
  return mapOf(
    [
      session("boss", { host: "Vijay PC", state: "quiet", last_at: days3, quiet_last_at: days3, quiet_count: 1 }),
      session("lane", { host: "metorite-home", last_at: ago(2) }),
    ],
    [run("r-boss", "boss", { state: "stale", quiet: true, last_at: days3 }), run("r-lane", "lane", { last_at: ago(2) })],
    [{ from: "boss", to: "lane" }],
  );
}
