/**
 * AMR-10 (task 4228): the program strip and the ended fold. Each group with
 * data and without, "—" for a fact that no read gives and never a 0, the fold
 * of ended and old quiet sessions, the pill count outside the bound, and the
 * numbers that filter the map.
 */
import { describe, expect, it } from "vitest";

import { batonBoard, heldBy, personStop } from "./agentBaton";
import { buildLensModel } from "./agentLenses";
import { BATON_NOW, BEN, batonFleet, bigFleet, endedFleet, mapOf, quietBossFleet, run, session } from "./agentLensesFixtures";
import { NO_DATA } from "./agentMap";
import {
  FACT_WORDS,
  MACHINES_MAX,
  MACHINE_NAME_MAX,
  stripMachineName,
  PROGRAM_WORDS,
  type ProgramGroup,
  factText,
  filterOn,
  groupEmpty,
  groupText,
  isLive,
  LIVE_WITHIN_MS,
  PROGRAM_ORDER,
  programStrip,
  WAIT_SHARE_COPY,
  waitShareCounts,
  waitShareFact,
  waitShareText,
} from "./agentProgram";
import { type MapWaitShare } from "./agentMap";
import {
  CARDS_MAX,
  ENDED_AFTER_MS,
  type MapMode,
  NEW_VIEW,
  type PlanOptions,
  endedIds,
  isEnded,
  planMap,
  restView,
} from "./agentScale";

const NOW = BATON_NOW;
const nameOf = (email: string) => email;

const options = (over: Partial<PlanOptions> = {}): PlanOptions => ({
  ...NEW_VIEW,
  mode: "all",
  person: "",
  find: "",
  pin: null,
  nameOf,
  ...over,
});
const shownOf = (model: ReturnType<typeof buildLensModel>, o: PlanOptions) =>
  planMap(model, o)
    .flatMap((p) => [...p.shown])
    .sort();
const group = (groups: ProgramGroup[], key: ProgramGroup["key"]) => groups.find((g) => g.key === key)!;
const fact = (g: ProgramGroup, key: string) => g.facts.find((f) => f.key === key);

describe("the ended fold", () => {
  const model = buildLensModel(endedFleet(), new Map(), BEN);
  const ids = endedIds(model.sessions, NOW);
  const s = (id: string) => model.byId.get(id)!;

  it("holds a Done session and a session quiet for more than 24 hours", () => {
    expect([...ids].sort()).toEqual(["gone", "old"]);
    expect(isEnded(s("fresh"), NOW)).toBe(false);
    expect(isEnded(s("broke"), NOW)).toBe(false);
    expect(isEnded(s("live"), NOW)).toBe(false);
    // The edge: quiet for exactly 24 hours keeps its card, one more ms folds it.
    const at = (ms: number) => ({ state: "idle" as const, lastAt: new Date(NOW - ms).toISOString() });
    expect(isEnded(at(ENDED_AFTER_MS), NOW)).toBe(false);
    expect(isEnded(at(ENDED_AFTER_MS + 1), NOW)).toBe(true);
    // An idle session with no time keeps its card.
    expect(isEnded({ state: "idle", lastAt: null }, NOW)).toBe(false);
  });

  it("hides them under All, and a click on the pill shows them", () => {
    expect(shownOf(model, options({ ended: { ids, open: false } }))).toEqual(["boss", "broke", "fresh", "live"]);
    expect(shownOf(model, options({ ended: { ids, open: true } }))).toEqual(["boss", "broke", "fresh", "gone", "live", "old"]);
    // With no fold, All draws them as cards: what the pill now folds.
    expect(shownOf(model, options({ ended: null }))).toEqual(["boss", "broke", "fresh", "gone", "live", "old"]);
  });

  it("keeps them out of the idle or done node under Active, and shows them when open", () => {
    const active = (o: Partial<PlanOptions>) => planMap(model, options({ mode: "active" as MapMode, ...o }));
    const folded = active({ ended: { ids, open: false } });
    expect(folded[0].rest).toEqual({ count: 1, open: false });
    expect([...folded[0].shown].sort()).toEqual(["boss", "broke", "live"]);
    // The idle or done node, open, shows the quiet one of today only.
    const rest = active({ ...restView(NEW_VIEW, "ana@x.test"), ended: { ids, open: false } });
    expect([...rest[0].shown].sort()).toEqual(["boss", "broke", "fresh", "live"]);
    const open = active({ ended: { ids, open: true } });
    expect([...open[0].shown].sort()).toEqual(["boss", "broke", "gone", "live", "old"]);
    expect(open[0].rest).toEqual({ count: 1, open: false });
  });

  it("lets the find and the selection reach an ended session", () => {
    expect(shownOf(model, options({ ended: { ids, open: false }, find: "old" }))).toEqual(["old"]);
    expect(shownOf(model, options({ ended: { ids, open: false }, pin: "gone" }))).toContain("gone");
  });

  it("counts outside the bound of 40 cards", () => {
    const big = buildLensModel(bigFleet(500), new Map(), BEN);
    // The fleet's runs hold no time, so only the Done sessions fold.
    const many = endedIds(big.sessions, NOW);
    expect(many.size).toBeGreaterThan(CARDS_MAX);
    const shown = planMap(big, options({ ended: { ids: many, open: false } })).flatMap((p) => [...p.shown]);
    expect(shown.length).toBeLessThanOrEqual(CARDS_MAX);
    expect(shown.some((id) => many.has(id))).toBe(false);
  });
});

describe("the program strip with data", () => {
  const model = buildLensModel(batonFleet(), new Map(), BEN);
  const board = batonBoard(model.sessions, NOW);
  const groups = programStrip(model.sessions, board, { nowMs: NOW });

  it("has the four groups in order, Now first", () => {
    expect(PROGRAM_ORDER).toEqual(["now", "health", "flow", "plan"]);
    expect(groups.map((g) => g.key)).toEqual(["now", "health", "flow", "plan"]);
    expect(groups.map((g) => g.label)).toEqual([PROGRAM_WORDS.now, PROGRAM_WORDS.health, PROGRAM_WORDS.flow, PROGRAM_WORDS.plan]);
  });

  it("counts Now from the one batonBoard", () => {
    const now = group(groups, "now");
    expect(fact(now, "ci")).toMatchObject({ value: "2", filter: { kind: "station", station: "ci" } });
    expect(fact(now, "ci")!.value).toBe(String(board.stations.find((r) => r.key === "ci")!.count));
    // boss, kid and solo work. The lanes wait.
    expect(fact(now, "working")).toMatchObject({ value: "3", filter: null });
    expect(fact(now, "people")).toMatchObject({ value: "1, oldest 5 h", filter: { kind: "people", person: "ben@x.test" } });
    expect(groupText(now)).toBe("Now: Working 3 · On CI 2 · Merge queue — · Waits on people 1, oldest 5 h");
  });

  it("reads each count of a truncated read as a floor, N+, and 0 too", () => {
    const cut = group(programStrip(model.sessions, board, { nowMs: NOW, truncated: true }), "now");
    expect(groupText(cut)).toBe("Now: Working 3+ · On CI 2+ · Merge queue — · Waits on people 1+, oldest 5 h");
    expect(fact(cut, "ci")!.filter).toEqual({ kind: "station", station: "ci" });
    // A plain 0 can be false: a session past the cut can hold it. So it reads "0+".
    const empty = group(programStrip([], batonBoard([], NOW), { nowMs: NOW, truncated: true }), "now");
    expect(fact(empty, "working")!.value).toBe("0+");
    expect(fact(empty, "ci")!.value).toBe("0+");
    expect(fact(empty, "people")!.value).toBe("0+");
  });

  it("names each machine with a live session, and the orchestrator", () => {
    const fleet = buildLensModel(endedFleet(), new Map(), BEN);
    const health = group(programStrip(fleet.sessions, batonBoard(fleet.sessions, NOW), { nowMs: NOW }), "health");
    // The quiet, ended and failed sessions hold no machine: "Not reported" is left out.
    expect(health.facts.map(factText)).toEqual([
      "Main —",
      "metorite-home 1 live",
      "Vijay PC 1 live",
      "Quota —",
      "Disk —",
      "Orchestrator live",
    ]);
    expect(fact(health, "orch")!.tone).toBeUndefined();
    expect(groupEmpty(health)).toBe(false);
  });

  it("judges the orchestrator by its own state: a boss quiet for 3 days reads quiet", () => {
    const quiet = buildLensModel(quietBossFleet(), new Map(), BEN);
    const boss = quiet.byId.get("boss")!;
    // SW-109 maps the quiet boss with a working lane to Waiting. The strip does not.
    expect(boss.state).toBe("waiting");
    expect(boss.ownState).toBe("quiet");
    expect(isLive(boss, NOW)).toBe(false);
    const health = group(programStrip(quiet.sessions, batonBoard(quiet.sessions, NOW), { nowMs: NOW }), "health");
    expect(fact(health, "orch")).toMatchObject({ value: "quiet · 3 d", tone: "warn" });
    // The quiet boss is no live session of its machine.
    expect(health.facts.map(factText)).toEqual(["Main —", "metorite-home 1 live", "Quota —", "Disk —", "Orchestrator quiet · 3 d"]);
  });

  it("reads a working session with an old event as not live", () => {
    const s = { ownState: "working" as const, lastAt: new Date(NOW - LIVE_WITHIN_MS - 1).toISOString() };
    expect(isLive(s, NOW)).toBe(false);
    expect(isLive({ ...s, lastAt: new Date(NOW - LIVE_WITHIN_MS).toISOString() }, NOW)).toBe(true);
    expect(isLive({ ...s, lastAt: null }, NOW)).toBe(true);
    expect(isLive({ ownState: "quiet", lastAt: new Date(NOW).toISOString() }, NOW)).toBe(false);
  });

  it("reads a wait as live at every age, because the read never marks a wait quiet", () => {
    const old = new Date(NOW - 3 * 24 * 60 * 60 * 1000).toISOString();
    expect(isLive({ ownState: "waiting", lastAt: old }, NOW)).toBe(true);
    expect(isLive({ ownState: "waiting_on_person", lastAt: old }, NOW)).toBe(true);
    expect(isLive({ ownState: "waiting_on_person", lastAt: null }, NOW)).toBe(true);
  });

  it("reads an orchestrator that waits on a person, last active 3 h ago, as live", () => {
    const h3 = new Date(NOW - 3 * 60 * 60 * 1000).toISOString();
    const waits = buildLensModel(
      mapOf(
        [
          session("boss", { host: "Vijay PC", state: "waiting_on_person", last_at: h3 }),
          session("lane", { host: "metorite-home", last_at: new Date(NOW - 2 * 60 * 1000).toISOString() }),
        ],
        [run("r-boss", "boss", { state: "awaiting", last_at: h3 }), run("r-lane", "lane")],
        [{ from: "boss", to: "lane" }],
      ),
      new Map(),
      BEN,
    );
    const health = group(programStrip(waits.sessions, batonBoard(waits.sessions, NOW), { nowMs: NOW }), "health");
    expect(factText(fact(health, "orch")!)).toBe("Orchestrator live");
    expect(fact(health, "orch")!.tone).toBeUndefined();
  });

  it("cuts a long machine name to 24 letters and an ellipsis, with the whole name in the tip (AMR-20)", () => {
    const base = model.sessions[0];
    const long = "build-farm-eu-west-2-node-17.internal.example.company.com";
    const sessions = [
      { ...base, id: "a", host: long },
      { ...base, id: "b", host: "metorite-home" },
    ];
    const health = group(programStrip(sessions, batonBoard(sessions, NOW), { nowMs: NOW }), "health");
    const cut = fact(health, `machine:${long}`)!;
    expect(cut.label).toBe(`${long.slice(0, MACHINE_NAME_MAX)}…`);
    expect([...cut.label].length).toBe(MACHINE_NAME_MAX + 1);
    expect(cut.title).toBe(long);
    const short = fact(health, "machine:metorite-home")!;
    expect(short.label).toBe("metorite-home");
    expect(short.title).toBeUndefined();
    expect(stripMachineName("x".repeat(MACHINE_NAME_MAX))).toBe("x".repeat(MACHINE_NAME_MAX));
  });

  it("caps the machines and says how many more", () => {
    const base = model.sessions[0];
    const sessions = Array.from({ length: MACHINES_MAX + 2 }, (_, i) => ({ ...base, id: `m${i}`, host: `box-${i}` }));
    const health = group(programStrip(sessions, batonBoard(sessions, NOW), { nowMs: NOW }), "health");
    expect(health.facts.filter((f) => f.key.startsWith("machine:"))).toHaveLength(MACHINES_MAX);
    expect(fact(health, "machines:more")!.label).toBe("+2");
  });
});

describe("the program strip with no data", () => {
  const groups = programStrip([], batonBoard([], NOW), { nowMs: NOW });

  it("reads each empty group as its label and a muted —", () => {
    for (const key of ["flow", "health", "plan"] as const) {
      const g = group(groups, key);
      expect(groupEmpty(g)).toBe(true);
      expect(groupText(g)).toBe(`${g.label} ${NO_DATA}`);
    }
  });

  it("never writes a fake 0 for a fact that no read gives", () => {
    const blanks = groups.flatMap((g) => g.facts).filter((f) => f.value === null);
    expect(blanks.map((f) => f.key).sort()).toEqual(["disk", "main", "merge", "merged", "next", "orch", "quota", "release", "released", "rung"]);
    for (const f of blanks) {
      expect(factText(f)).toBe(`${f.label} ${NO_DATA}`);
      expect(f.filter).toBeNull();
    }
    // Merge queue has no data, with sessions or not.
    const full = buildLensModel(batonFleet(), new Map(), BEN);
    const now = group(programStrip(full.sessions, batonBoard(full.sessions, NOW), { nowMs: NOW }), "now");
    expect(factText(fact(now, "merge")!)).toBe(`${FACT_WORDS.merge} ${NO_DATA}`);
  });

  it("gives a true 0 for Now, because the read lists every open session", () => {
    const now = group(groups, "now");
    expect(fact(now, "working")!.value).toBe("0");
    expect(fact(now, "ci")).toMatchObject({ value: "0", filter: null });
    expect(fact(now, "people")).toMatchObject({ value: "0", filter: null });
  });
});

describe("the order of the strip", () => {
  it("keeps Now first with every session set, and with none", () => {
    const model = buildLensModel(endedFleet(), new Map(), BEN);
    for (const sessions of [model.sessions, []]) {
      const groups = programStrip(sessions, batonBoard(sessions, NOW), { nowMs: NOW });
      expect(groups.map((g) => g.key)).toEqual(["now", "health", "flow", "plan"]);
    }
  });
});

describe("the numbers that filter", () => {
  const model = buildLensModel(batonFleet(), new Map(), BEN);
  const board = batonBoard(model.sessions, NOW);
  const now = group(programStrip(model.sessions, board, { nowMs: NOW }), "now");

  it("On CI sets the AMR-9 station filter", () => {
    const filter = fact(now, "ci")!.filter!;
    expect(filter).toEqual({ kind: "station", station: "ci" });
    expect(filterOn(filter, "ci")).toBe(true);
    expect(filterOn(filter, "review")).toBe(false);
    const shown = shownOf(model, options({ mode: "active", only: heldBy(board, "ci") }));
    expect(shown).toEqual(["boss", "lane-ci1", "lane-ci2"]);
  });

  it("the wait share label differs from the Now count label", () => {
    expect(WAIT_SHARE_COPY.label).not.toBe(FACT_WORDS.people);
  });

  it("Waits on people goes to the People row of the oldest wait", () => {
    const filter = fact(now, "people")!.filter!;
    expect(filter.kind).toBe("people");
    expect(filter.kind === "people" && personStop(board, filter.person, [])).toBe("lane-pe");
  });

  it("Working and the machines are plain text", () => {
    expect(fact(now, "working")!.filter).toBeNull();
  });
});

describe("AMR-16: the wait share", () => {
  const share = (over: Partial<MapWaitShare> = {}): MapWaitShare => ({
    share: 0.62,
    person_s: 620,
    agent_s: 380,
    runs: 8,
    finished_tasks: 5,
    ...over,
  });
  const flowOf = (read: Parameters<typeof programStrip>[2]) => group(programStrip([], batonBoard([], NOW), read), "flow");

  it("reads one fact in Flow today, after the release", () => {
    const flow = flowOf({ nowMs: NOW, waitShare: share(), admin: true });
    expect(flow.facts.map((f) => f.key)).toEqual(["merged", "released", "next", "release", "wait_share"]);
    const f = fact(flow, "wait_share")!;
    expect(factText(f)).toBe("Wait share 62% of run time today");
    expect(f.filter).toBeNull();
    // The figure gives the group data, so it no longer reads one "—".
    expect(groupEmpty(flow)).toBe(false);
  });

  it("is absent with no figure, never a 0 or a dash", () => {
    for (const waitShare of [undefined, null]) {
      const flow = flowOf({ nowMs: NOW, waitShare, admin: true });
      expect(fact(flow, "wait_share")).toBeUndefined();
      expect(groupEmpty(flow)).toBe(true);
    }
  });

  it("hides under a People choice", () => {
    expect(waitShareFact({ waitShare: share(), peopleFiltered: true, admin: true })).toBeNull();
    expect(fact(flowOf({ nowMs: NOW, waitShare: share(), peopleFiltered: true }), "wait_share")).toBeUndefined();
    expect(waitShareFact({ waitShare: share(), peopleFiltered: false, admin: true })).not.toBeNull();
  });

  it("reads a true 0% when the runs held no ask", () => {
    expect(waitShareFact({ waitShare: share({ share: 0, person_s: 0 }), admin: true })!.value).toBe("0% of run time today");
  });

  it("rounds to a whole percent", () => {
    expect(waitShareText(0.6249)).toBe("62% of run time today");
    expect(waitShareText(0.625)).toBe("63% of run time today");
    expect(waitShareText(0.004)).toBe("0% of run time today");
    expect(waitShareText(0.996)).toBe("100% of run time today");
    expect(waitShareText(1)).toBe("100% of run time today");
  });

  it("gives the rule and the counts in its help, and the reach for a viewer who is not an admin", () => {
    const admin = waitShareFact({ waitShare: share(), admin: true })!;
    expect(admin.help).toEqual([WAIT_SHARE_COPY.asks, WAIT_SHARE_COPY.window, WAIT_SHARE_COPY.rule, "8 runs, 5 finished tasks."]);
    const member = waitShareFact({ waitShare: share(), admin: false })!;
    expect(member.help).toEqual([...admin.help!, WAIT_SHARE_COPY.reach]);
    expect(WAIT_SHARE_COPY.reach).toBe("Only the runs you can see.");
    expect(waitShareCounts(1, 1)).toBe("1 run, 1 finished task");
  });

  it("says run time, never cycle time, and names no agent", () => {
    const words = [...Object.values(WAIT_SHARE_COPY), waitShareText(0.5)].join(" ");
    expect(words).not.toMatch(/cycle/i);
    expect(words).toMatch(/run time/);
    expect(words).toMatch(/asks only/i);
    expect(words).toMatch(/UTC/);
  });
});
