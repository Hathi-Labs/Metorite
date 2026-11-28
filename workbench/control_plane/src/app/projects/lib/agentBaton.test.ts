/**
 * AMR-9 (task 4227): who holds the work now. The baton rule, the rail counts,
 * the lines of the map, the stuck colours, the station filter and the no-name
 * rule.
 */
import { describe, expect, it } from "vitest";

import {
  type BatonBoard,
  PERSON_LATE_S,
  PERSON_STUCK_S,
  STATION_ORDER,
  ageWords,
  batonBoard,
  batonOf,
  heldBy,
  holderWords,
  personRowText,
  personStop,
  stationOf,
  stationText,
  toneKey,
} from "./agentBaton";
import { type Graph, type GraphOptions, layoutGraph, personRowId, stationNodeId, trunkNodeId } from "./agentGraph";
import { type LensModel, buildLensModel, cardFact } from "./agentLenses";
import { BATON_NOW, batonFleet, mapOf, run, session } from "./agentLensesFixtures";
import { ANOTHER_AGENT, WAITS_ON_ANOTHER_AGENT } from "./agentMap";
import { NEW_VIEW, planMap } from "./agentScale";

const NOW = BATON_NOW;
const names = new Map([["ben@x.test", "Ben Ode"]]);
const nameOf = (e: string) => names.get(e) ?? e;
const model = buildLensModel(batonFleet());
const board = batonBoard(model.sessions, NOW);
const options = (over: Partial<GraphOptions> = {}): GraphOptions => ({
  ...NEW_VIEW,
  mode: "active",
  person: "",
  find: "",
  pin: null,
  unit: 1,
  nameOf,
  rail: { board, picked: null },
  ...over,
});
const graph = layoutGraph(model, options());
const batonLines = (g: Graph) => g.edges.filter((e) => e.kind === "baton").map((e) => `${e.from}>${e.to}`).sort();
const holder = (id: string, m: LensModel = model, now = NOW) => batonOf(m.byId.get(id)!, now);

/** One session with the given runs, read by the lens model. */
const one = (runs: Array<Record<string, unknown>>, over: Record<string, unknown> = {}): LensModel =>
  buildLensModel(
    mapOf(
      [session("s", { state: "waiting", ...over })],
      runs.map((r, i) => run(`r${i}`, "s", r)),
    ),
  );
const at = (minutes: number) => new Date(NOW + minutes * 60_000).toISOString();

describe("the one holder function", () => {
  it("maps review, ci and deploy to their stations, and nothing else", () => {
    expect(stationOf("review")).toBe("review");
    expect(stationOf("ci")).toBe("ci");
    expect(stationOf("deploy")).toBe("release");
    expect(stationOf("member")).toBeNull();
    expect(stationOf("agent")).toBeNull();
  });
});

describe("the holder of each card", () => {
  it("gives each kind of holder", () => {
    expect(holder("lane-rv")?.holder).toEqual({ kind: "station", station: "review" });
    expect(holder("lane-ci1")?.holder).toEqual({ kind: "station", station: "ci" });
    expect(holder("lane-dp")?.holder).toEqual({ kind: "station", station: "release" });
    expect(holder("lane-pe")?.holder).toEqual({ kind: "person", person: "ben@x.test" });
    expect(holder("lane-ag")?.holder).toEqual({ kind: "agent", sessionId: "boss", contextId: null });
    expect(holder("ctx-lane")?.holder).toEqual({ kind: "agent", sessionId: null, contextId: "ctx" });
    expect(holder("lone")?.holder).toEqual({ kind: "agent", sessionId: null, contextId: null });
    expect(holder("kid")?.holder).toEqual({ kind: "child" });
    expect(holder("solo")).toBeNull();
    expect(holder("boss")).toBeNull();
  });
  it("gives a person for a member wait too", () => {
    const m = one([{ state: "waiting", waiting_on: "member", waiting_until: at(30), last_at: at(-10) }]);
    expect(holder("s", m)?.holder).toEqual({ kind: "person", person: "ana@x.test" });
  });
});

describe("the lines of the map", () => {
  it("draws one line from each card to its holder", () => {
    expect(batonLines(graph)).toEqual(
      [
        `s:lane-rv>${stationNodeId("review")}`,
        `s:lane-ci1>${trunkNodeId(stationNodeId("ci"))}`,
        `s:lane-ci2>${trunkNodeId(stationNodeId("ci"))}`,
        `s:lane-dp>${stationNodeId("release")}`,
        `s:lane-pe>${personRowId("ben@x.test")}`,
        "s:lane-ag>s:boss",
        "s:ctx-lane>c:ctx",
      ].sort(),
    );
  });
  it("bundles the lines to one station into one trunk with a count", () => {
    const trunk = graph.nodes.find((n) => n.id === trunkNodeId(stationNodeId("ci")));
    expect(trunk).toMatchObject({ kind: "trunk", count: 2, target: stationNodeId("ci") });
    const out = graph.edges.filter((e) => e.from === trunk!.id);
    expect(out.map((e) => `${e.to}:${e.kind}`)).toEqual([`${stationNodeId("ci")}:trunk`]);
    // A station with one line has no trunk.
    expect(graph.nodes.some((n) => n.id === trunkNodeId(stationNodeId("review")))).toBe(false);
  });
  it("draws at most one baton line from each card", () => {
    const from = graph.edges.filter((e) => e.kind === "baton").map((e) => e.from);
    expect(new Set(from).size).toBe(from.length);
  });
  it("draws no line for a sub-agent holder, an agent off the map, or no wait", () => {
    const from = new Set(graph.edges.filter((e) => e.kind === "baton").map((e) => e.from));
    for (const id of ["s:kid", "s:lone", "s:solo", "s:boss"]) expect(from.has(id), id).toBe(false);
  });
  it("words a card that waits on an agent off the map, and names no one", () => {
    const lone = model.byId.get("lone")!;
    expect(cardFact(lone, NOW)).toBe(WAITS_ON_ANOTHER_AGENT);
    expect(holderWords(batonOf(lone, NOW)!, model, nameOf)).toBe(ANOTHER_AGENT);
    // An agent on the map keeps its own words.
    expect(cardFact(model.byId.get("lane-ag")!, NOW)).toBe("Waiting · An agent · 30 min");
  });
  it("keeps the dispatch lines", () => {
    expect(graph.edges.filter((e) => e.kind === "dispatch").map((e) => e.id)).toContain("s:boss>s:lane-rv");
  });
  it("draws no rail without the rail option", () => {
    const plain = layoutGraph(model, options({ rail: null }));
    expect(plain.nodes.some((n) => n.kind === "station")).toBe(false);
    expect(plain.edges.some((e) => e.kind === "baton")).toBe(false);
  });
});

describe("the rail", () => {
  it("draws the five stations in delivery order at fixed rows, whatever the counts", () => {
    const stations = graph.nodes.filter((n) => n.kind === "station");
    expect(stations.map((n) => n.id)).toEqual(STATION_ORDER.map(stationNodeId));
    const empty = layoutGraph(model, options({ rail: { board: batonBoard([], NOW), picked: null } }));
    for (const key of STATION_ORDER) {
      const a = graph.nodes.find((n) => n.id === stationNodeId(key))!;
      const b = empty.nodes.find((n) => n.id === stationNodeId(key))!;
      expect([b.x, b.y]).toEqual([a.x, a.y]);
    }
    const ys = stations.map((n) => n.y);
    expect([...ys].sort((a, b) => a - b)).toEqual(ys);
  });
  it("puts the People station under the rail", () => {
    const live = graph.nodes.find((n) => n.id === stationNodeId("live"))!;
    const ben = graph.nodes.find((n) => n.id === personRowId("ben@x.test"))!;
    expect(ben.y).toBeGreaterThan(live.y + live.h);
    expect(ben.x).toBe(live.x);
  });
  it("counts each station and its oldest wait", () => {
    const ci = board.stations.find((s) => s.key === "ci")!;
    expect([ci.count, ci.oldestS]).toEqual([2, 20 * 60]);
    expect(stationText(ci)).toBe("CI · 2 · oldest 20 min");
    expect(stationText(board.stations.find((s) => s.key === "review")!)).toBe("Review · 1 · oldest 12 min");
    expect(stationText(board.stations.find((s) => s.key === "release")!)).toBe("Release · 1 · oldest 3 min");
  });
  it("draws Merge queue and Live with no data today", () => {
    expect(stationText(board.stations.find((s) => s.key === "merge")!)).toBe("Merge queue · 0 · —");
    expect(stationText(board.stations.find((s) => s.key === "live")!)).toBe("Live · 0 · —");
  });
  it("gives one People row for each person who holds a question", () => {
    expect(board.people.map((r) => [r.person, r.count, r.oldestS])).toEqual([["ben@x.test", 1, 300 * 60]]);
    expect(personRowText(board.people[0], nameOf)).toBe("Ben Ode · 1 · oldest 5 h · past due");
  });
  it("words an age in minutes, hours and days", () => {
    expect([ageWords(10), ageWords(20 * 60), ageWords(2 * 3600), ageWords(3 * 86400)]).toEqual([
      "1 min",
      "20 min",
      "2 h",
      "3 d",
    ]);
  });
});

describe("the stuck colours", () => {
  it("reads a wait past its time as amber", () => {
    const m = one([{ state: "waiting", waiting_on: "ci", waiting_until: at(-5), last_at: at(-40) }]);
    expect(batonOf(m.byId.get("s")!, NOW)?.tone).toBe("late");
    expect(toneKey("late")).toBe("awaiting");
  });
  it("reads a failed run as red", () => {
    const m = one([{ state: "failed", waiting_on: "ci", waiting_until: at(30), last_at: at(-5) }]);
    expect(batonOf(m.byId.get("s")!, NOW)?.tone).toBe("failed");
    expect(toneKey("failed")).toBe("failed");
  });
  it("reads a person wait as amber after 4 h and red after 24 h", () => {
    const wait = (minutes: number) =>
      batonOf(one([{ state: "awaiting", last_at: at(-minutes) }], { state: "waiting_on_person" }).byId.get("s")!, NOW)?.tone;
    expect(wait(PERSON_LATE_S / 60 - 1)).toBe("ok");
    expect(wait(PERSON_LATE_S / 60)).toBe("late");
    expect(wait(PERSON_STUCK_S / 60)).toBe("failed");
  });
  it("gives the trunk the worst tone of its lines", () => {
    const m = buildLensModel(
      mapOf(
        [session("a", { state: "waiting" }), session("b", { state: "waiting" })],
        [
          run("ra", "a", { state: "waiting", waiting_on: "ci", waiting_until: at(-1), last_at: at(-9) }),
          run("rb", "b", { state: "waiting", waiting_on: "ci", waiting_until: at(9), last_at: at(-2) }),
        ],
      ),
    );
    const g = layoutGraph(m, options({ rail: { board: batonBoard(m.sessions, NOW), picked: null } }));
    expect(g.nodes.find((n) => n.id === trunkNodeId(stationNodeId("ci")))).toMatchObject({ tone: "late" });
  });
});

describe("the one baton of a card", () => {
  it("takes the most urgent run: failed, past due, person, then the delivery order", () => {
    const runs = [
      { state: "waiting", waiting_on: "deploy", waiting_until: at(30), last_at: at(-60) },
      { state: "waiting", waiting_on: "review", waiting_until: at(30), last_at: at(-1) },
    ];
    const pick = (list: Array<Record<string, unknown>>) => batonOf(one(list).byId.get("s")!, NOW)?.holder;
    expect(pick(runs)).toEqual({ kind: "station", station: "review" });
    const person = { state: "awaiting", last_at: at(-1) };
    expect(pick([...runs, person])).toEqual({ kind: "person", person: "ana@x.test" });
    const late = { state: "waiting", waiting_on: "ci", waiting_until: at(-1), last_at: at(-9) };
    expect(pick([...runs, person, late])).toEqual({ kind: "station", station: "ci" });
    const failed = { state: "failed", waiting_on: "deploy", waiting_until: at(30), last_at: at(-1) };
    expect(batonOf(one([...runs, person, late, failed]).byId.get("s")!, NOW)).toMatchObject({
      runId: "r4",
      tone: "failed",
    });
  });
});

describe("the station filter", () => {
  const plan = (o: GraphOptions) => planMap(model, o).flatMap((p) => [...p.shown]);
  it("holds the cards of the station", () => {
    expect([...(heldBy(board, "ci") ?? [])].sort()).toEqual(["lane-ci1", "lane-ci2"]);
    expect(heldBy(board, "merge")).toBeNull();
    expect(heldBy(board, null)).toBeNull();
  });
  it("narrows the map to those cards and their orchestrator", () => {
    const shown = plan(options({ only: heldBy(board, "ci") }));
    expect(shown.sort()).toEqual(["boss", "lane-ci1", "lane-ci2"]);
  });
  it("composes with the find", () => {
    const shown = plan(options({ only: heldBy(board, "ci"), find: "lane-ci2" }));
    expect(shown.sort()).toEqual(["boss", "lane-ci2"]);
  });
  it("keeps the rail while it filters", () => {
    const g = layoutGraph(model, options({ only: heldBy(board, "ci"), rail: { board, picked: "ci" } }));
    expect(g.nodes.filter((n) => n.kind === "station")).toHaveLength(STATION_ORDER.length);
    expect(g.nodes.find((n) => n.id === stationNodeId("ci"))).toMatchObject({ picked: true });
    expect(batonLines(g)).toEqual([
      `s:lane-ci1>${trunkNodeId(stationNodeId("ci"))}`,
      `s:lane-ci2>${trunkNodeId(stationNodeId("ci"))}`,
    ]);
  });
});

describe("a People row", () => {
  it("goes to the question stop of the person, else the oldest wait", () => {
    expect(personStop(board, "ben@x.test", ["x", "lane-pe"])).toBe("lane-pe");
    expect(personStop(board, "ben@x.test", [])).toBe("lane-pe");
    expect(personStop(board, "zed@x.test", [])).toBeNull();
  });
});

describe("the no-name rule", () => {
  it("names only what the read gave", () => {
    const words = (b: BatonBoard, m: LensModel) =>
      [...b.batons.values()].map((baton) => holderWords(baton, m, nameOf));
    expect(words(board, model).sort()).toEqual(
      ["Ben Ode", "CI", "CI", "Release", "Review", ANOTHER_AGENT, "a sub-agent", "boss", "ctx"].sort(),
    );
  });
  it("reads a person with no address as a person", () => {
    const row = { person: "", count: 1, oldestS: 60, tone: "ok" as const, sessions: ["s"] };
    expect(personRowText(row, nameOf)).toBe("A person · 1 · oldest 1 min");
    const baton = { sessionId: "s", runId: null, holder: { kind: "person" as const, person: " " }, tone: "ok" as const, ageS: 1 };
    expect(holderWords(baton, model, nameOf)).toBe("A person");
  });
});
