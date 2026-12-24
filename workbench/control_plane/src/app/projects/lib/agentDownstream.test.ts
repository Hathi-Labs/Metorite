/**
 * The downstream work of each agent (WS-MCP AMR-6, task 4205,
 * `agent_coordination.md` §3.12.14): the job rows, the order, the cap of 8,
 * the 1-hour fold, the foot summary, the safe link and the release fact.
 */
import { describe, expect, it } from "vitest";

import { type Graph, type GraphOptions, TREE_X, layoutGraph } from "./agentGraph";
import { batonBoard } from "./agentBaton";
import {
  type DownRow,
  type JobRow,
  DOWN_ROWS_MAX,
  JOB_FOLD_AFTER_MS,
  JOB_KINDS,
  JOB_KIND_WORDS,
  JOB_STATES,
  JOB_STATE_WORDS,
  capRows,
  isJobRow,
  jobFolded,
  jobKindOf,
  jobRowWords,
  jobStateOf,
  jobTitle,
  jobWords,
  reconcileJobs,
  safeLink,
  tallyRows,
} from "./agentDownstream";
import { type SubRow, buildLensModel, downRows, downWords, jobRows, jobTally, subRowWords, subRows } from "./agentLenses";
import { session } from "./agentLensesFixtures";
import { parseAgentMap } from "./agentMap";
import { factText, releaseFact } from "./agentProgram";
import { NEW_VIEW } from "./agentScale";
import { OPEN_TREE, cardRows, outlineRows, wholeTree } from "./agentTree";

const NOW = Date.parse("2026-11-29T12:00:00Z");
const ago = (ms: number) => new Date(NOW - ms).toISOString();
const ANA = { email: "ana@x.test" };

const job = (id: string, over: Partial<JobRow> = {}): JobRow => ({
  id,
  name: id,
  job: "github_action",
  jobState: "running",
  state: "working",
  link: null,
  age: 60,
  lastAt: ago(60_000),
  ...over,
});
const sub = (id: string, over: Partial<SubRow> = {}): SubRow => ({
  id,
  name: id,
  state: "working",
  model: null,
  age: 60,
  ...over,
});
const subCounts = (total: number, working = 0, failed = 0) => ({ total, working, failed, done: total - working - failed, names: [] });

/** A tree read: one session `a` with one run, and the child rows given. */
const treeBody = (children: unknown[], extra: Record<string, unknown> = {}) => ({
  sessions: [session("a", { subagents: subCounts(2, 1), jobs: { total: 3, working: 1, failed: 1, done: 1, unknown: 0 } })],
  runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working" }],
  lines: [],
  children,
  count: 1,
  truncated: false,
  viewer: "admin",
  truncated_counts: { sessions: 0, subagents: 0, jobs: 0 },
  ...extra,
});
const jobChild = (id: string, over: Record<string, unknown> = {}) => ({
  child_id: id,
  run_id: "r1",
  session_id: "a",
  name: id,
  state: "working",
  model: null,
  age: 30,
  last_at: ago(30_000),
  job_kind: "github_action",
  link: "https://github.com/acme/repo/actions/runs/1",
  ...over,
});

describe("the job words (SW-116)", () => {
  it("has a word for each of the six kinds and drops any other kind", () => {
    expect(JOB_KINDS).toEqual(["github_action", "ci_local", "merge_queue", "release", "review", "account_switch"]);
    for (const k of JOB_KINDS) {
      expect(jobKindOf(k)).toBe(k);
      expect(JOB_KIND_WORDS[k]).toBeTruthy();
    }
    expect(jobKindOf("deploy")).toBeNull();
    expect(jobKindOf("")).toBeNull();
  });
  it("reads each state word of the tree read, and any other word as unknown", () => {
    expect(JOB_STATES).toEqual(["queued", "running", "open", "passed", "failed", "unknown"]);
    expect(jobStateOf("queued", "tree")).toBe("queued");
    expect(jobStateOf("working", "tree")).toBe("running");
    expect(jobStateOf("completed", "tree")).toBe("passed");
    expect(jobStateOf("failed", "tree")).toBe("failed");
    expect(jobStateOf("unknown", "tree")).toBe("unknown");
    expect(jobStateOf("abandoned", "tree")).toBe("unknown");
    expect(jobStateOf("", "tree")).toBe("unknown");
    for (const s of JOB_STATES) expect(JOB_STATE_WORDS[s]).toBeTruthy();
  });
  it("reads an open job of the plain map or `session=` as open, never as running or queued (F1)", () => {
    expect(jobStateOf("working", "read")).toBe("open");
    expect(jobStateOf("queued", "read")).toBe("open");
    expect(jobStateOf("completed", "read")).toBe("passed");
    expect(jobStateOf("failed", "read")).toBe("failed");
    expect(JOB_STATE_WORDS.open).toBe("Open");
    const plain: Record<string, unknown> = treeBody([jobChild("j1"), jobChild("j2", { state: "completed" })]);
    delete plain.truncated_counts;
    expect(parseAgentMap(plain)!.jobs!.map((j) => j.state)).toEqual(["open", "passed"]);
  });
  it("parses a job of each kind and state into `jobs`, never into `children`", () => {
    const children = [
      { child_id: "c1", run_id: "r1", session_id: "a", name: "builder", state: "working", model: "opus", age: 10 },
      ...JOB_KINDS.map((kind, i) => jobChild(`j-${kind}`, { job_kind: kind, state: ["queued", "working", "completed", "failed", "unknown", "completed"][i] })),
      jobChild("j-odd", { job_kind: "deploy" }),
    ];
    const map = parseAgentMap(treeBody(children))!;
    expect(map.children.map((c) => c.child_id)).toEqual(["c1"]);
    expect(map.jobs!.map((j) => [j.kind, j.state])).toEqual([
      ["github_action", "queued"],
      ["ci_local", "running"],
      ["merge_queue", "passed"],
      ["release", "failed"],
      ["review", "unknown"],
      ["account_switch", "passed"],
    ]);
    expect(map.cut).toEqual({ sessions: 0, subagents: 0, jobs: 0 });
  });
  it("names an unnamed job Job", () => {
    const map = parseAgentMap(treeBody([jobChild("j1", { name: "" })]))!;
    expect(map.jobs![0].name).toBe("Job");
  });
});

describe("the plain name of a job kind (metorite-78)", () => {
  const plain = {
    github_action: "GitHub Actions",
    ci_local: "Local CI",
    merge_queue: "Merge queue",
    release: "Release",
    review: "Review",
    account_switch: "Account switch",
  } as const;
  for (const k of JOB_KINDS) {
    it(`says ${plain[k]} for ${k}, alone when the job name is the raw kind or empty`, () => {
      expect(JOB_KIND_WORDS[k]).toBe(plain[k]);
      expect(jobTitle({ job: k, name: k })).toBe(plain[k]);
      expect(jobTitle({ job: k, name: "" })).toBe(plain[k]);
      expect(jobTitle({ job: k, name: "Job" })).toBe(plain[k]);
      expect(jobTitle({ job: k, name: plain[k] })).toBe(plain[k]);
    });
  }
  it("adds the own name of a job after the plain name", () => {
    expect(jobTitle({ job: "github_action", name: "pr-check" })).toBe("GitHub Actions · pr-check");
    expect(jobTitle({ job: "release", name: " 21:30 abc1234 " })).toBe("Release · 21:30 abc1234");
  });
  it("names an unnamed job of the read by its kind alone", () => {
    const map = parseAgentMap(treeBody([jobChild("j1", { name: "", job_kind: "ci_local" })]))!;
    expect(jobTitle({ job: map.jobs![0].kind, name: map.jobs![0].name })).toBe("Local CI");
  });
});

describe("a queued job reads queued on the map and in the dock (Opus review P2)", () => {
  it("takes the open state of the tree row when the tree holds the job", () => {
    const open = { jobState: "open", state: "working" } as const;
    const read = [job("q", open), job("r", open), job("f", { jobState: "failed", state: "failed" }), job("solo", open)];
    const tree = [
      job("q", { jobState: "queued", state: "waiting" }),
      job("r"),
      job("f", { jobState: "queued", state: "waiting" }),
    ];
    const out = reconcileJobs(read, tree);
    expect(out.map((j) => [j.id, j.jobState, j.state])).toEqual([
      ["q", "queued", "waiting"],
      ["r", "running", "working"],
      // An ended state of the read is newer than the tree, so it stays.
      ["f", "failed", "failed"],
      // No tree row: the read cannot tell queued from running, so it stays open.
      ["solo", "open", "working"],
    ]);
    expect(tallyRows(out)).toEqual({ running: 1, queued: 1, open: 1, failed: 1 });
    expect(jobWords(tallyRows(out))).toBe("1 job running · 1 queued · 1 open · 1 failed");
  });
});

describe("a job link is http or https only", () => {
  it("keeps an http or https link", () => {
    expect(safeLink("https://github.com/acme/repo/actions/runs/1")).toBe("https://github.com/acme/repo/actions/runs/1");
    expect(safeLink("http://box.local:8080/ci/3")).toBe("http://box.local:8080/ci/3");
  });
  it("drops every other scheme, a user name, a password and a value that is not text", () => {
    for (const bad of [
      "javascript:alert(1)",
      "JavaScript:alert(1)",
      "data:text/html,<script>1</script>",
      "vbscript:x",
      "file:///etc/passwd",
      "ftp://x.test/a",
      "//evil.test/a",
      "/relative",
      "https://user:pw@x.test/a",
      "https://user@x.test/a",
      "",
      "   ",
    ]) {
      expect(safeLink(bad), bad).toBeNull();
    }
    for (const bad of [null, undefined, 3, {}, ["https://x.test"]]) expect(safeLink(bad)).toBeNull();
  });
  it("gives the parsed job a null link when the read sends a bad one", () => {
    const map = parseAgentMap(treeBody([jobChild("j1", { link: "javascript:alert(1)" }), jobChild("j2", { link: null })]))!;
    expect(map.jobs!.map((j) => j.link)).toEqual([null, null]);
  });
});

describe("the order of the children of a card", () => {
  it("puts the most urgent first, so a failed job comes before a working sub-agent", () => {
    const rows = downRows(
      [sub("s-work", { age: 5 }), sub("s-done", { state: "done", age: 1 })],
      [job("j-fail", { jobState: "failed", state: "failed", age: 900 }), job("j-run", { age: 1 })],
      NOW,
    );
    expect(rows.map((r) => r.id)).toEqual(["j-fail", "j-run", "s-work", "s-done"]);
  });
  it("breaks a tie by the newest, then by the id", () => {
    const rows = downRows([sub("b", { age: 10 }), sub("a", { age: 10 })], [job("c", { age: 5 })], NOW);
    expect(rows.map((r) => r.id)).toEqual(["c", "a", "b"]);
  });
  it("tells a job row from a sub-agent row", () => {
    expect(isJobRow(job("j"))).toBe(true);
    expect(isJobRow(sub("s"))).toBe(false);
  });
});

describe("at most 8 children on a card, then +N more", () => {
  it("shows 8 and counts the rest", () => {
    const rows = Array.from({ length: 11 }, (_, i) => job(`j${i}`));
    const { shown, more } = capRows(rows);
    expect(DOWN_ROWS_MAX).toBe(8);
    expect(shown).toHaveLength(8);
    expect(more).toBe(3);
  });
  it("adds the sub-agents that the caps of the read did not send", () => {
    const rows: DownRow[] = [sub("s1"), job("j1")];
    // The counts hold 5 sub-agents. The read sent 1.
    expect(cardRows({ subs: subCounts(5) }, rows)).toEqual({ shown: rows, more: 4 });
  });
  it("says nothing more with 8 rows or less", () => {
    expect(capRows([job("a")]).more).toBe(0);
    expect(capRows(Array.from({ length: 8 }, (_, i) => job(`j${i}`))).more).toBe(0);
  });
});

describe("a finished job folds after 1 hour", () => {
  it("folds a passed, failed or unknown job that ended more than 1 hour ago", () => {
    expect(JOB_FOLD_AFTER_MS).toBe(60 * 60 * 1000);
    for (const jobState of ["passed", "failed", "unknown"] as const) {
      expect(jobFolded({ jobState, lastAt: ago(JOB_FOLD_AFTER_MS + 1000) }, NOW)).toBe(true);
      expect(jobFolded({ jobState, lastAt: ago(JOB_FOLD_AFTER_MS - 1000) }, NOW)).toBe(false);
    }
  });
  it("never folds an open job, or a job with no time", () => {
    for (const jobState of ["queued", "running"] as const) {
      expect(jobFolded({ jobState, lastAt: ago(10 * JOB_FOLD_AFTER_MS) }, NOW)).toBe(false);
    }
    expect(jobFolded({ jobState: "passed", lastAt: null }, NOW)).toBe(false);
  });
  it("drops a folded job from the rows of the card, and the dock (no clock) keeps it", () => {
    const old = job("old", { jobState: "passed", state: "done", lastAt: ago(2 * JOB_FOLD_AFTER_MS) });
    const fresh = job("fresh", { jobState: "passed", state: "done", lastAt: ago(5 * 60_000) });
    expect(downRows([], [old, fresh], NOW).map((r) => r.id)).toEqual(["fresh"]);
    expect(downRows([], [old, fresh], null).map((r) => r.id).sort()).toEqual(["fresh", "old"]);
  });
});

describe("the foot summary of a card", () => {
  const card = (subs: ReturnType<typeof subCounts>, jobs: JobRow[] = [], counts: { total: number; working: number; failed: number; done: number; unknown: number } | null = null) => ({
    subs,
    jobs: counts,
    jobRows: jobs,
  });
  it("says the sub-agents, then the open and the failed jobs", () => {
    expect(downWords(card(subCounts(2), [job("j")]))).toBe("2 subagents · 1 job running");
    expect(downWords(card(subCounts(3, 1), [job("a"), job("b"), job("c", { jobState: "failed", state: "failed" })]))).toBe(
      "3 subagents · 1 working · 2 jobs running · 1 failed",
    );
    expect(downWords(card(subCounts(0), [job("f", { jobState: "failed", state: "failed" })]))).toBe("1 job failed");
  });
  it("never counts a queued job as running", () => {
    const q = job("q", { jobState: "queued", state: "waiting" });
    expect(jobTally({ jobs: null, jobRows: [q] })).toEqual({ running: 0, queued: 1, open: 0, failed: 0 });
    expect(downWords(card(subCounts(0), [q]))).toBe("1 job queued");
    expect(downWords(card(subCounts(0), [job("r"), q, q]))).toBe("1 job running · 2 queued");
  });
  it("says open, not running, when the counts of the summary cannot split the open jobs", () => {
    const counts = { total: 4, working: 2, failed: 1, done: 1, unknown: 0 };
    // The Active view has no job rows, so the 2 open jobs can be queued.
    expect(jobTally({ jobs: counts, jobRows: [] })).toEqual({ running: 0, queued: 0, open: 2, failed: 1 });
    expect(downWords(card(subCounts(1), [], counts))).toBe("1 subagent · 2 jobs open · 1 failed");
  });
  it("splits the open jobs of the counts by the rows when the rows hold each one", () => {
    const counts = { total: 2, working: 2, failed: 0, done: 0, unknown: 0 };
    const rows = [job("r"), job("q", { jobState: "queued", state: "waiting" })];
    expect(jobTally({ jobs: counts, jobRows: rows })).toEqual({ running: 1, queued: 1, open: 0, failed: 0 });
    // 1 row of 2 open jobs: the rows cannot split them.
    expect(jobTally({ jobs: counts, jobRows: [rows[1]] })).toEqual({ running: 0, queued: 0, open: 2, failed: 0 });
  });
  it("says the job count when each job ended well, and nothing with no child", () => {
    expect(downWords(card(subCounts(0), [job("p", { jobState: "passed", state: "done" })]))).toBe("1 job");
    expect(downWords(card(subCounts(0), [], { total: 3, working: 0, failed: 0, done: 3, unknown: 0 }))).toBe("3 jobs");
    expect(downWords(card(subCounts(0)))).toBe("");
    expect(jobWords({ running: 0, queued: 0, open: 0, failed: 0 })).toBe("");
  });
});

describe("the words of one row", () => {
  it("says the kind, the name, the state and the age of a job", () => {
    expect(jobRowWords(job("pr-check", { job: "ci_local", jobState: "failed" }), "4m ago")).toBe("Local CI · pr-check · Failed · 4m ago");
    expect(jobRowWords(job("review", { job: "review" }))).toBe("Review · Running");
  });
  it("says the name, the model, the state and the age of a sub-agent", () => {
    expect(subRowWords(sub("reviewer", { model: "opus" }), "2m ago")).toBe("reviewer · opus · Working · 2m ago");
    expect(subRowWords(sub("reviewer"))).toBe("reviewer · Working");
  });
});

describe("the jobs on the whole map", () => {
  const map = parseAgentMap(
    treeBody([
      { child_id: "c1", run_id: "r1", session_id: "a", name: "builder", state: "working", model: "opus", age: 10 },
      jobChild("j-run", { age: 20 }),
      jobChild("j-fail", { state: "failed", age: 400, last_at: ago(10 * 60_000) }),
      jobChild("j-old", { state: "completed", age: 9000, last_at: ago(2 * JOB_FOLD_AFTER_MS) }),
    ]),
  )!;
  const model = buildLensModel(map, new Map(), ANA);
  const a = model.byId.get("a")!;
  const rows = new Map([["a", downRows(subRows(map.children), a.jobRows, NOW)]]);
  const options = (over: Partial<GraphOptions> = {}): GraphOptions => ({
    ...NEW_VIEW,
    mode: "all",
    person: "",
    find: "",
    pin: null,
    unit: 1,
    nameOf: (e) => e,
    whole: { folds: OPEN_TREE, subs: rows },
    ...over,
  });
  it("gives each session its job rows from the tree read", () => {
    expect(a.jobRows.map((j) => j.id)).toEqual(["j-run", "j-fail", "j-old"]);
    expect(jobRows(map.jobs!)[0].state).toBe("working");
  });
  it("draws the job rows in the sub-agent column, under the `u:<id>` fold, with the folded job left out", () => {
    const g: Graph = layoutGraph(model, options());
    const jobs = g.nodes.filter((n) => n.kind === "job");
    expect(jobs.map((n) => n.id)).toEqual(["u:a:j-fail", "u:a:j-run"]);
    for (const n of jobs) expect(n.x).toBe(TREE_X.sub);
    const folded = layoutGraph(model, options({ whole: { folds: { base: "open", flip: new Set(["u:a"]) }, subs: rows } }));
    expect(folded.nodes.some((n) => n.kind === "job")).toBe(false);
  });
  it("starts the baton of a waiting card at the right edge of its last row", () => {
    const waiting = parseAgentMap(
      treeBody([jobChild("j1"), jobChild("j2", { age: 99 })], {
        runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "waiting", waiting_on: "ci", waiting_until: ago(-600_000) }],
        sessions: [session("a", { state: "waiting", subagents: subCounts(0) })],
      }),
    )!;
    const m = buildLensModel(waiting, new Map(), ANA);
    const s = m.byId.get("a")!;
    const g = layoutGraph(
      m,
      options({ whole: { folds: OPEN_TREE, subs: new Map([["a", downRows([], s.jobRows, NOW)]]) }, rail: { board: batonBoard(m.sessions, NOW), picked: null } }),
    );
    const batons = g.edges.filter((e) => e.kind === "baton");
    expect(batons.map((e) => e.from)).toEqual(["u:a:j2"]);
  });
  it("gives the phone one line for each child, at most 8, then +N more", () => {
    const many = Array.from({ length: 10 }, (_, i) => job(`j${i}`, { age: i }));
    const tree = wholeTree(model, { person: "" });
    const out = outlineRows(tree, OPEN_TREE, { subs: new Map([["a", many]]) });
    const kids = out.filter((r) => r.id.startsWith("u:a:"));
    expect(kids.filter((r) => r.kind === "job")).toHaveLength(8);
    const rest = kids.find((r) => r.kind === "subrest");
    // 2 jobs past the cap, and the 2 sub-agents of the counts that the read did not send.
    expect(rest && rest.kind === "subrest" ? rest.count : null).toBe(4);
  });
});

describe("the release in the program strip (Flow today, metorite-78)", () => {
  const rel = (id: string, over: Partial<JobRow> = {}) => job(id, { job: "release", ...over });
  it("reads — with no release job", () => {
    expect(releaseFact([]).value).toBeNull();
    expect(releaseFact([{ jobRows: [job("ci")] }]).value).toBeNull();
    expect(releaseFact([{ jobRows: [rel("gone", { jobState: "unknown", state: "idle" })] }]).value).toBeNull();
    expect(factText(releaseFact([]))).toBe("Release —");
  });
  it("says the stage of the newest release", () => {
    expect(factText(releaseFact([{ jobRows: [rel("r")] }]))).toBe("Release running");
    expect(factText(releaseFact([{ jobRows: [rel("r", { jobState: "queued", state: "waiting" })] }]))).toBe("Release queued");
    expect(factText(releaseFact([{ jobRows: [rel("r", { jobState: "failed", state: "failed" })] }]))).toBe("Release failed");
    const fact = releaseFact([
      { jobRows: [rel("old", { age: 900 })] },
      { jobRows: [rel("new", { jobState: "queued", state: "waiting", age: 30 })] },
    ]);
    expect(fact.value).toBe("queued");
    expect(fact.filter).toBeNull();
  });
  it("says done and the UTC time of the end of a passed release", () => {
    const done = rel("r", { jobState: "passed", state: "done", lastAt: "2026-11-29T05:41:09Z" });
    expect(factText(releaseFact([{ jobRows: [done] }]))).toBe("Release done 05:41");
    expect(factText(releaseFact([{ jobRows: [{ ...done, lastAt: null }] }]))).toBe("Release done");
  });
  it("never draws the raw kind or the job name", () => {
    expect(factText(releaseFact([{ jobRows: [rel("release")] }]))).toBe("Release running");
  });
});
