/**
 * The map read of the Agents canvas (AMR-7): one call for each refresh, a
 * summary in place of a failed tree, and a stale map while a new choice loads.
 *
 * This runner has no DOM and the repo has no hook render tool (no
 * @testing-library/react, no jsdom). So the decisions of the effect of
 * `useAgentMap` live in pure functions (`runMapRefresh`, `tickReads`,
 * `shownRead`), and `drive` runs them in the order the effect does: one load
 * when the effect starts, then one for each 30 s tick. The calls of a mock
 * `agentMapApi.read` are counted.
 */
import { readFileSync } from "node:fs";

import { describe, expect, it, vi } from "vitest";

import { type AgentMap, type AgentMapRead } from "../lib/agentMap";
import { fleet } from "../lib/agentLensesFixtures";
import { type AgentMapQuery, type MapDetail, agentMapQuery, mapDetail } from "../lib/api";
import { runMapRefresh, shownRead, tickReads } from "./AgentsAtWork";

const PID = "0b1c2d3e-0000-4000-8000-000000000001";
type Read = (q: AgentMapQuery) => Promise<AgentMap | null>;

/** A mock seam: `fail` lists the details whose read throws. */
function seam(fail: ReadonlySet<string> = new Set()) {
  const read = vi.fn<Read>(async (q) => {
    const query = agentMapQuery(q);
    if ([...fail].some((d) => query.includes(`detail=${d}`))) throw new Error("500");
    return fleet();
  });
  return { read, queries: () => read.mock.calls.map((c) => agentMapQuery(c[0])) };
}

/** The effect of `useAgentMap`: one fresh load, then `ticks` ticks of the poll. */
async function drive(want: MapDetail, read: Read, ticks: number, { fresh = true } = {}) {
  let state = { treeFailed: false, kind: "loading" as AgentMapRead["kind"] };
  const results = [];
  for (let i = 0; i <= ticks; i += 1) {
    const first = i === 0;
    if (!first && !tickReads(state.kind, true)) continue;
    const got = await runMapRefresh(want, { projectId: PID }, read, { fresh: first && fresh, treeFailed: state.treeFailed });
    // As the hook does: a failed refresh keeps a ready read on screen, and its state.
    if (!(got.read.kind === "error" && state.kind === "ready")) state = { treeFailed: got.treeFailed, kind: got.read.kind };
    results.push(got);
  }
  return results;
}

describe("one call for each refresh", () => {
  it("reads the tree once per load and per tick under Active, and never the summary (AMR-23)", async () => {
    const { read, queries } = seam();
    await drive(mapDetail(true), read, 2);
    expect(read).toHaveBeenCalledTimes(3);
    expect(queries().every((q) => q.endsWith("detail=tree"))).toBe(true);
  });
  it("reads the tree once per load and per tick under All, and never the summary", async () => {
    // AMR-23: the choice of Active or All is no longer an input of the read.
    const { read, queries } = seam();
    await drive(mapDetail(true), read, 2);
    expect(read).toHaveBeenCalledTimes(3);
    expect(queries().every((q) => q.endsWith("detail=tree"))).toBe(true);
    expect(mapDetail(false)).toBe("plain");
  });
  it("makes no call with no load: a tick of a dark or failed read, or of a hidden page, reads nothing", () => {
    expect(tickReads("dark", true)).toBe(false);
    expect(tickReads("error", true)).toBe(false);
    expect(tickReads("ready", false)).toBe(false);
    expect(tickReads("ready", true)).toBe(true);
  });
});

describe("a failed tree read", () => {
  it("makes ONE summary read in its place, and the next ticks read the summary only", async () => {
    const { read, queries } = seam(new Set(["tree"]));
    const results = await drive("tree", read, 2);
    // The load: the tree fails, one summary stands in. Each tick: one summary.
    expect(queries()).toEqual([
      `shape=map&project_id=${PID}&detail=tree`,
      `shape=map&project_id=${PID}&detail=summary`,
      `shape=map&project_id=${PID}&detail=summary`,
      `shape=map&project_id=${PID}&detail=summary`,
    ]);
    expect(results.every((r) => r.read.kind === "ready" && r.treeFailed)).toBe(true);
  });
  it("tries the tree again on a fresh load: Read again, a new choice or a new project", async () => {
    const { read, queries } = seam();
    const got = await runMapRefresh("tree", { projectId: PID }, read, { fresh: true, treeFailed: true });
    expect(queries()).toEqual([`shape=map&project_id=${PID}&detail=tree`]);
    expect(got.treeFailed).toBe(false);
  });
  it("is an error only when the summary fails too", async () => {
    const { read } = seam(new Set(["tree", "summary"]));
    const got = await runMapRefresh("tree", { projectId: PID }, read, { fresh: true, treeFailed: false });
    expect(got.read.kind).toBe("error");
    expect(read).toHaveBeenCalledTimes(2);
  });
  it("never falls back for a dark answer: the map is off, not failed", async () => {
    const read = vi.fn<Read>(async () => null);
    const got = await runMapRefresh("tree", { projectId: PID }, read, { fresh: true, treeFailed: false });
    expect(got.read.kind).toBe("dark");
    expect(read).toHaveBeenCalledTimes(1);
  });
  it("makes one call on a failed summary under Active", async () => {
    const { read } = seam(new Set(["summary"]));
    const got = await runMapRefresh("summary", {}, read, { fresh: true, treeFailed: false });
    expect(got.read.kind).toBe("error");
    expect(read).toHaveBeenCalledTimes(1);
  });
});

describe("the read that the hook returns", () => {
  const ready: AgentMapRead = { kind: "ready", map: fleet() };
  const held = { project: "a", detail: "summary" as MapDetail, read: ready, treeFailed: false };
  it("keeps the last map, marked stale, while a new choice of the same project loads", () => {
    const got = shownRead(held, { enabled: true, project: "a", detail: "tree" });
    expect(got.kind === "ready" && got.stale).toBe(true);
  });
  it("never shows the map of another project", () => {
    expect(shownRead(held, { enabled: true, project: "b", detail: "tree" }).kind).toBe("loading");
    expect(shownRead(held, { enabled: true, project: "b", detail: "summary" }).kind).toBe("loading");
    expect(shownRead(held, { enabled: false, project: "a", detail: "summary" }).kind).toBe("loading");
  });
  it("marks the summary that stands in for a failed tree", () => {
    const got = shownRead({ ...held, detail: "tree", treeFailed: true }, { enabled: true, project: "a", detail: "tree" });
    expect(got.kind === "ready" && got.treeFailed).toBe(true);
  });
  it("is the hook: one fresh load when the effect starts, and a tick that is not fresh", () => {
    const source = readFileSync(new URL("./AgentsAtWork.tsx", import.meta.url), "utf-8");
    const hook = source.slice(source.indexOf("export function useAgentMap("), source.indexOf("/** True below 640 px"));
    // Exact counts: one call site of the seam, one fresh load, one tick load.
    expect(hook.match(/runMapRefresh\(/g)).toHaveLength(1);
    expect(hook.match(/load\(alive, true\)/g)).toHaveLength(1);
    expect(hook.match(/load\(alive, false\)/g)).toHaveLength(1);
    expect(hook.match(/load\(alive,/g)).toHaveLength(2);
    expect(
      hook.match(/if \(tickReads\(kindRef\.current, document\.visibilityState === "visible", freshPending\)\) void load\(alive, false\);/g),
    ).toHaveLength(1);
    expect(hook).not.toContain("agentMapApi.read(");
    // The page makes exactly one call of the hook for the lens map.
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");
    expect(page.match(/useAgentMap\(/g)).toHaveLength(1);
  });
});

describe("a failed tick keeps a good tree (AMR-7 re-review)", () => {
  it("does not fall back on a tick: it keeps the tree, and the next tick reads the tree again", async () => {
    let n = 0;
    const read = vi.fn<Read>(async (q) => {
      n += 1;
      if (n === 2 && agentMapQuery(q).includes("detail=tree")) throw new Error("500");
      return fleet();
    });
    const results = await drive("tree", read, 2);
    const queries = read.mock.calls.map((c) => agentMapQuery(c[0]));
    // Load, the failed tick, the next tick: three tree reads, and no summary.
    expect(queries).toEqual([0, 1, 2].map(() => `shape=map&project_id=${PID}&detail=tree`));
    expect(results.map((r) => r.read.kind)).toEqual(["ready", "error", "ready"]);
    expect(results.every((r) => !r.treeFailed)).toBe(true);
  });
  it("still falls back on a fresh load", async () => {
    const { read, queries } = seam(new Set(["tree"]));
    const got = await runMapRefresh("tree", { projectId: PID }, read, { fresh: true, treeFailed: false });
    expect(got.treeFailed).toBe(true);
    expect(queries()).toEqual([`shape=map&project_id=${PID}&detail=tree`, `shape=map&project_id=${PID}&detail=summary`]);
  });
});

describe("a slow fresh load (AMR-7 verify)", () => {
  it("lets no tick read while the fresh load of the current choice is in flight", () => {
    // A stale map reads "ready", so only the pending flag stops the tick.
    expect(tickReads("ready", true, true)).toBe(false);
    expect(tickReads("ready", true, false)).toBe(true);
  });
  it("makes one request in 31 s when the fresh load takes longer than a tick", async () => {
    let settle: (m: AgentMap) => void = () => {};
    const read = vi.fn<Read>(() => new Promise<AgentMap>((resolve) => (settle = resolve)));
    // As the effect does: the fresh load starts, and a tick comes 30 s later, before it settles.
    let freshPending = true;
    const fresh = runMapRefresh("tree", { projectId: PID }, read, { fresh: true, treeFailed: false }).finally(() => {
      freshPending = false;
    });
    if (tickReads("ready", true, freshPending)) await runMapRefresh("tree", { projectId: PID }, read, { fresh: false, treeFailed: false });
    expect(read).toHaveBeenCalledTimes(1);
    settle(fleet());
    await fresh;
    expect(tickReads("ready", true, freshPending)).toBe(true);
  });
});
