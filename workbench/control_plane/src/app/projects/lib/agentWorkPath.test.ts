/**
 * The work path of one task (WS-MCP AMR-11, task 4229, `agent_coordination.md`
 * §3.12.15). The path comes from the reads that exist: the SW-119 stages, the
 * run, the sub-agents and jobs of `session=`, the SW-59a role and the SW-118
 * handoffs. A name comes only from a row of `session=`.
 */
import { describe, expect, it } from "vitest";

import { type AgentMap, parseAgentMap } from "./agentMap";
import { session } from "./agentLensesFixtures";
import { sessionRead } from "./agentSessionReads";
import { type PathInput, type PathStep, placeHandoffs, pullNumber, stepTime, stepWords, workPath } from "./agentWorkPath";

const NOW = Date.parse("2026-11-29T22:00:00Z");
const PR = "https://github.com/acme/repo/pull/2971";
const RELEASE = "https://github.com/acme/repo/actions/runs/77";

const stage = (key: string, state: string, over: Record<string, unknown> = {}) => ({
  stage: key, state, since: null, link: null, detail: null, record: null, ...over,
});

/** Every SW-119 stage passed or claimed: the full path of a released task. */
const fullStages = () => [
  stage("audit", "na", { detail: "not tracked yet" }),
  stage("build", "passed", { since: "2026-11-29T14:10:00Z", link: PR }),
  stage("verify", "pending", { since: "2026-11-29T14:30:00Z", detail: "claimed", record: "v1" }),
  stage("review", "pending", { since: "2026-11-29T15:00:00Z", detail: "claimed", record: "rv1" }),
  stage("preview", "na", { detail: "not tracked yet" }),
  stage("ci", "passed", { since: "2026-11-29T15:20:00Z", link: PR }),
  stage("merge", "passed", { since: "2026-11-29T16:00:00Z", link: PR }),
  stage("release", "passed", { since: "2026-11-29T21:30:00Z", link: RELEASE }),
  stage("live", "pending"),
];

/** A `session=` answer of session `a`, with one run `r1` of task `t1`. */
function read(over: { stages?: unknown[]; stage?: string | null; children?: unknown[]; handoffs?: unknown[];
  run?: Record<string, unknown>; role?: string } = {}): AgentMap {
  return parseAgentMap({
    sessions: [session("a", { name: "lane-amr5", role: over.role ?? "builder" }), session("b", { name: "lane-merge" })],
    runs: [{
      run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working", age: 8 * 3600 + 13 * 60,
      stages: over.stages ?? fullStages(), stage: over.stage === undefined ? "live" : over.stage,
      waiting_on_person: false, waiting_since: null, ...over.run,
    }],
    lines: [],
    children: over.children ?? [
      { child_id: "v1", run_id: "r1", session_id: "a", name: "verifier", state: "completed", model: "Sonnet 5.5", age: 900 },
      { child_id: "rv1", run_id: "r1", session_id: "a", name: "adversarial reviewer", state: "completed", model: "Opus 5.5", age: 600 },
      { child_id: "q1", run_id: "r1", session_id: "a", name: "queue", state: "completed", age: 300,
        last_at: "2026-11-29T15:40:00Z", job_kind: "merge_queue", link: "https://github.com/acme/repo/queue" },
    ],
    handoffs: over.handoffs ?? [],
    count: 1, truncated: false, viewer: "admin",
  }) as AgentMap;
}

function input(map: AgentMap, over: Partial<PathInput> = {}): PathInput {
  const got = sessionRead(map, "a");
  if (got.kind !== "ready") throw new Error("no read");
  const names = new Map(map.sessions.map((s) => [s.id, s.name]));
  return {
    run: got.runs[0], holder: { name: "lane-amr5", role: got.role ?? null }, children: got.children,
    jobs: got.jobs ?? [], handoffs: got.handoffs ?? [], nodeName: (id) => names.get(id) ?? null,
    personName: (e) => (e === "vijay@x.test" ? "Vijay" : e), nowMs: NOW, ...over,
  };
}

const steps = (map: AgentMap, over: Partial<PathInput> = {}): PathStep[] =>
  (workPath(input(map, over))?.items ?? []).flatMap((i) => (i.kind === "step" ? [i.step] : []));
const byKey = (all: PathStep[], key: string) => all.find((s) => s.key === key) as PathStep;

describe("the full path", () => {
  it("draws every step of a seeded task, with its time and its link", () => {
    const all = steps(read());
    expect(all.map((s) => s.label)).toEqual([
      "Claimed", "Built", "Verified", "Reviewed", "PR 2971", "CI passed", "Merge queue", "Merged", "Released", "Live",
    ]);
    expect(stepWords(byKey(all, "claimed"), NOW)).toBe("Claimed (lane-amr5, builder) · 13:47");
    expect(byKey(all, "claimed").role).toBe("builder");
    expect(stepWords(byKey(all, "verified"), NOW)).toBe("Verified (Sonnet 5.5, claimed) · 14:30");
    expect(stepWords(byKey(all, "reviewed"), NOW)).toBe("Reviewed (Opus 5.5, claimed) · 15:00");
    expect(byKey(all, "pr").link).toBe(PR);
    expect(byKey(all, "ci").link).toBe(PR);
    expect(byKey(all, "queue")).toMatchObject({ status: "done", at: "2026-11-29T15:40:00Z" });
    expect(byKey(all, "merged")).toMatchObject({ status: "done", link: PR });
    expect(stepWords(byKey(all, "released"), NOW)).toBe("Released · 21:30");
    expect(byKey(all, "released").link).toBe(RELEASE);
  });

  it("draws a step with no data dim and with no time, and never invents one", () => {
    const stages = fullStages().map((s) =>
      s.stage === "release" || s.stage === "live" ? stage(s.stage, "pending", { detail: "no release record" }) : s,
    );
    const all = steps(read({ stages, stage: "release" }));
    expect(byKey(all, "live")).toMatchObject({ status: "todo", noData: true, at: null, link: null });
    expect(stepWords(byKey(all, "live"), NOW)).toBe("Live · no data yet");
    // The current step is never dim, even with no record.
    expect(byKey(all, "released")).toMatchObject({ status: "current", noData: false, at: null });
  });

  it("draws no queue step after a merge that no queue job of the read holds", () => {
    const all = steps(read({ children: [] }));
    expect(all.map((s) => s.key)).not.toContain("queue");
  });

  it("draws the queue step done after a merge only when the queue job passed", () => {
    const queue = (state: string) =>
      byKey(steps(read({ children: [{ child_id: "q1", run_id: "r1", session_id: "a", name: "queue", state, age: 300,
        last_at: "2026-11-29T15:40:00Z", job_kind: "merge_queue", link: null }] })), "queue");
    expect(queue("completed")).toMatchObject({ status: "done", tone: "ok", at: "2026-11-29T15:40:00Z", note: null });
    expect(queue("failed")).toMatchObject({ status: "done", tone: "failed", note: "failed" });
    // `session=` says working for an open job: Open, not done, with no time.
    expect(queue("working")).toMatchObject({ status: "todo", tone: "ok", at: null, note: "open" });
    expect(queue("abandoned")).toMatchObject({ status: "todo", tone: "ok", at: null, note: "unknown" });
  });

  it("reads a Released or Live stage that is not tracked as no data", () => {
    const stages = fullStages().map((s) =>
      s.stage === "release" ? stage("release", "na", { detail: "not tracked yet" })
        : s.stage === "live" ? stage("live", "pending", { detail: "not tracked yet" }) : s,
    );
    const all = steps(read({ stages, stage: null }));
    expect(byKey(all, "released")).toMatchObject({ status: "todo", noData: true, note: null });
    expect(byKey(all, "live")).toMatchObject({ status: "todo", noData: true, note: null });
  });

  it("returns no path when the read gives no stages (an older gateway)", () => {
    const map = read();
    const run = { ...map.runs[0], stages: undefined };
    expect(workPath(input(map, { run }))).toBeNull();
  });
});

describe("the order and the current step", () => {
  it("marks the step of the SW-119 stage as current, and only that one", () => {
    const stages = fullStages().map((s) =>
      ["ci", "merge", "release"].includes(s.stage) ? stage(s.stage, "pending", s.stage === "ci" ? { detail: "running", since: "2026-11-29T15:20:00Z" } : {}) : s,
    );
    const path = workPath(input(read({ stages, stage: "ci" })));
    const all = (path?.items ?? []).flatMap((i) => (i.kind === "step" ? [i.step] : []));
    expect(path?.current).toBe("ci");
    expect(all.filter((s) => s.status === "current").map((s) => s.key)).toEqual(["ci"]);
    expect(byKey(all, "ci")).toMatchObject({ label: "CI", note: "running" });
    expect(byKey(all, "queue").status).toBe("todo");
    expect(byKey(all, "merged").status).toBe("todo");
  });

  it("maps a merge stage in the queue to the Merge queue step", () => {
    const stages = fullStages().map((s) => (s.stage === "merge" ? stage("merge", "pending", { detail: "in queue", since: "2026-11-29T15:30:00Z" }) : s));
    const all = steps(read({ stages, stage: "merge" }));
    expect(byKey(all, "queue")).toMatchObject({ status: "current", note: "in queue", at: "2026-11-29T15:30:00Z" });
    expect(byKey(all, "merged").status).toBe("todo");
  });

  it("has no current step when no stage is left", () => {
    expect(workPath(input(read({ stage: null })))?.current).toBeNull();
  });
});

describe("a stuck step", () => {
  it("takes the failed tone for a failed stage or a failed claim", () => {
    const stages = fullStages().map((s) =>
      s.stage === "ci" ? stage("ci", "failed", { link: PR }) : s.stage === "verify" ? stage("verify", "pending", { detail: "claimed failed" }) : s,
    );
    const all = steps(read({ stages, stage: "ci" }));
    expect(byKey(all, "ci")).toMatchObject({ label: "CI failed", tone: "failed", status: "current" });
    expect(byKey(all, "verified")).toMatchObject({ tone: "failed", note: "claimed failed" });
  });

  it("reads a person wait late after 4 hours and stuck after 24 hours (AMR-9)", () => {
    const at = (hours: number) => new Date(NOW - hours * 3600_000).toISOString();
    const tone = (hours: number) =>
      byKey(steps(read({ stage: "review", run: { waiting_on_person: true, waiting_since: at(hours) } })), "reviewed").tone;
    expect(tone(1)).toBe("ok");
    expect(tone(5)).toBe("late");
    expect(tone(30)).toBe("stuck");
  });
});

describe("an inline handoff", () => {
  it("stands after the last step that came before it, with the giver and the taker", () => {
    const map = read({
      handoffs: [
        { kind: "handed_to", from: "a", to: "b", taker: "agent", person: null, at: "2026-11-29T15:50:00Z", task_id: "t1" },
        { kind: "handed_to", from: "a", to: null, taker: "person", person: "vijay@x.test", at: "2026-11-29T15:10:00Z", task_id: "t1" },
        // Another task: not on this path.
        { kind: "handed_to", from: "a", to: "b", taker: "agent", person: null, at: "2026-11-29T15:55:00Z", task_id: "t9" },
      ],
    });
    const items = workPath(input(map))?.items ?? [];
    const flat = items.map((i) => (i.kind === "step" ? i.step.key : `${i.handoff.giver}>${i.handoff.taker}`));
    expect(flat).toEqual([
      // The pull request opened at 14:10, so the 15:10 handoff stands after it.
      "claimed", "built", "verified", "reviewed", "pr", "lane-amr5>Vijay", "ci", "queue", "lane-amr5>lane-merge",
      "merged", "released", "live",
    ]);
  });

  it("names no taker and no giver that the map does not hold", () => {
    const handoffs = [
      { from: "zz", to: "a", taker: "agent" as const, person: null, at: "2026-11-29T15:50:00Z", task_id: "t1" },
      { from: "a", to: "yy", taker: "agent" as const, person: null, at: "2026-11-29T15:50:30Z", task_id: "t1" },
      { from: "a", to: null, taker: "person" as const, person: null, at: "2026-11-29T15:51:00Z", task_id: "t1" },
    ];
    const hand = (workPath(input(read(), { handoffs }))?.items ?? []).flatMap((i) => (i.kind === "handoff" ? [i.handoff] : []));
    expect(hand.map((h) => [h.giver, h.taker])).toEqual([
      ["another agent", "lane-amr5"], ["lane-amr5", "another agent"], ["lane-amr5", "a person"],
    ]);
  });

  it("puts a handoff before every timed step first, and a line with no task nowhere", () => {
    const items = placeHandoffs([], [{ giver: "x", taker: "y", at: null }]);
    expect(items).toEqual([{ kind: "handoff", handoff: { giver: "x", taker: "y", at: null } }]);
    const map = read({ handoffs: [{ kind: "handed_to", from: "a", to: "b", taker: "agent", person: null, at: "2026-11-29T15:50:00Z" }] });
    expect((workPath(input(map))?.items ?? []).some((i) => i.kind === "handoff")).toBe(false);
  });
});

describe("a hidden step shows its kind only", () => {
  it("reads Reviewed with no name when the read holds no row of the reviewer", () => {
    // The stage says claimed: a reviewer under a run that the viewer cannot see.
    // The server gives no record id for it. An older visible reviewer is not named.
    const stages = fullStages().map((s) => (s.stage === "review" ? { ...s, record: null } : s));
    const map = read({ stages });
    const reviewed = byKey(steps(map), "reviewed");
    expect(reviewed).toMatchObject({ label: "Reviewed", who: null, role: null, status: "done", note: "claimed" });
    expect(stepWords(reviewed, NOW)).toBe("Reviewed (claimed) · 15:00");
    expect(JSON.stringify(workPath(input(map)))).not.toContain("Opus");
  });

  it("names the record of the stage, never the newest row that looks like one", () => {
    // The verify record is v1. A newer row named "verifier" is not the record.
    const children = [
      { child_id: "v1", run_id: "r1", session_id: "a", name: "first", state: "completed", model: "Haiku 5", age: 900 },
      { child_id: "v9", run_id: "r1", session_id: "a", name: "verifier", state: "completed", model: "Other Model", age: 5 },
    ];
    expect(byKey(steps(read({ children })), "verified").who).toBe("Haiku 5");
  });

  it("names no row of another task, no id that the read lacks, and no row for a stage with no record", () => {
    const children = [
      { child_id: "rv1", run_id: "r9", session_id: "a", name: "reviewer", state: "completed", model: "Other Model", age: 5 },
    ];
    const reviewed = byKey(steps(read({ children })), "reviewed");
    expect(reviewed.who).toBeNull();
    const ghost = fullStages().map((s) => (s.stage === "review" ? { ...s, record: "not-in-read" } : s));
    expect(byKey(steps(read({ stages: ghost })), "reviewed").who).toBeNull();
    const stages = fullStages().map((s) => (s.stage === "verify" ? stage("verify", "pending") : s));
    expect(byKey(steps(read({ stages })), "verified").who).toBeNull();
  });
});

describe("links", () => {
  it("keeps only an http or https link, from the read to the step", () => {
    const stages = fullStages().map((s) =>
      s.stage === "build" ? { ...s, link: "javascript:alert(1)" } : s.stage === "release" ? { ...s, link: "https://u:p@x.test/r" } : s,
    );
    const all = steps(read({ stages }));
    expect(byKey(all, "pr")).toMatchObject({ link: null, status: "todo", label: "PR" });
    expect(byKey(all, "released").link).toBeNull();
    expect(JSON.stringify(all)).not.toContain("javascript:");
  });

  it("reads the number of a pull request from its link only", () => {
    expect(pullNumber(PR)).toBe("2971");
    expect(pullNumber("https://github.com/acme/repo/pull/12/files")).toBe("12");
    expect(pullNumber("https://github.com/acme/repo/issues/12")).toBe("");
    expect(pullNumber(null)).toBe("");
  });
});

describe("the time of a step", () => {
  it("reads the UTC clock today and the day before that", () => {
    expect(stepTime("2026-11-29T13:47:00Z", NOW)).toBe("13:47");
    expect(stepTime("2026-11-28T09:05:00Z", NOW)).toBe("28 Nov 09:05");
    expect(stepTime("nope", NOW)).toBe("");
  });
});

describe("the read", () => {
  it("drops a stage, a detail and a role that are not in the vocabulary", () => {
    const map = read({
      stages: [stage("build", "passed", { detail: "<b>agent text</b>" }), stage("deploy", "passed"), stage("ci", "bogus")],
      role: "admin",
    });
    expect(map.runs[0].stages).toEqual([{ stage: "build", state: "passed", since: null, link: null, detail: null, record: null }]);
    expect(map.sessions[0].role).toBeNull();
  });

  it("keeps the task of a handoff line, and drops a line with no taker of its kind", () => {
    const map = read({
      handoffs: [
        { from: "a", to: "b", taker: "agent", person: null, at: "2026-11-29T15:50:00Z", task_id: "t1" },
        { from: "a", to: null, taker: "agent", person: null, at: "2026-11-29T15:50:00Z", task_id: "t1" },
        { from: "a", to: "b", taker: "robot", person: null, at: null },
      ],
    });
    expect(map.handoffs).toEqual([
      { from: "a", to: "b", taker: "agent", person: null, at: "2026-11-29T15:50:00Z", task_id: "t1" },
    ]);
  });
});
