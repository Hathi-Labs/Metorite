/**
 * The job rows of the Agents view (WS-MCP AMR-6, task 4205): the graph row,
 * the dock list, the foot summary of a card and the phone line. Untrusted text
 * draws as text, and a link draws only when it is http or https.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { type GraphNode } from "../lib/agentGraph";
import { type JobRow, JOB_KINDS, JOB_STATES, JOB_STATE_WORDS, JOB_LENS_STATE } from "../lib/agentDownstream";
import { buildLensModel } from "../lib/agentLenses";
import { session } from "../lib/agentLensesFixtures";
import { parseAgentMap } from "../lib/agentMap";
import { sessionRead } from "../lib/agentSessionReads";
import { AgentDetails } from "./AgentDetails";
import { GraphCard } from "./AgentGraphLens";
import { AgentJobs, JobLine } from "./AgentJobs";
import { SessionCard } from "./AgentSessionCard";

const NOW = Date.parse("2026-11-29T12:00:00Z");
const EVIL = "<img src=x onerror=alert(1)>";

const job = (id: string, over: Partial<JobRow> = {}): JobRow => ({
  id,
  name: id,
  job: "github_action",
  jobState: "running",
  state: "working",
  link: "https://github.com/acme/repo/actions/runs/1",
  age: 120,
  lastAt: new Date(NOW - 60_000).toISOString(),
  ...over,
});

type Data = Parameters<typeof GraphCard>[0]["data"];
const data = (node: GraphNode, over: Partial<Data> = {}) =>
  ({
    node, selected: false, dim: false, nowMs: NOW, nameOf: (e: string) => e, subsOpen: false, namesOnly: false,
    onPick: () => {}, onFold: () => {}, onHover: () => {}, onToggleSubs: () => {}, onRest: () => {},
    onBucket: () => {}, onPickSession: () => {}, onPickId: () => {}, ...over,
  }) as unknown as Data;
const jobNode = (row: JobRow): GraphNode => ({ kind: "job", sessionId: "a", row, id: `u:a:${row.id}`, x: 0, y: 0, w: 230, h: 30 });
const drawJob = (row: JobRow, over: Partial<Data> = {}) => renderToStaticMarkup(createElement(GraphCard, { data: data(jobNode(row), over) }));

/** A tree read with one session `a` that holds 2 sub-agents and 3 jobs. */
const map = (children: unknown[] = []) =>
  parseAgentMap({
    sessions: [
      session("a", {
        subagents: { total: 2, working: 1, failed: 0, done: 1, names: [] },
        jobs: { total: 3, working: 1, failed: 1, done: 1, unknown: 0 },
      }),
    ],
    runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working" }],
    lines: [],
    children,
    count: 1,
    truncated: false,
    viewer: "admin",
    truncated_counts: { sessions: 0, subagents: 0, jobs: 0 },
  })!;

describe("a job row on the whole map", () => {
  it("draws the square, the kind icon, the name, the state word and the link", () => {
    const out = drawJob(job("pr-check"));
    expect(out).toContain('data-agent-graph-sub="job"');
    expect(out).toContain('data-agent-job-kind="github_action"');
    expect(out).toContain(">GitHub Actions · pr-check<");
    expect(out).toContain(">Running<");
    expect(out).toContain('href="https://github.com/acme/repo/actions/runs/1"');
    expect(out).toContain('rel="noopener noreferrer"');
    expect(out).toContain('target="_blank"');
  });
  it("draws each kind and each state with its own word and the square of its lens state", () => {
    for (const k of JOB_KINDS) expect(drawJob(job("j", { job: k }))).toContain(`data-agent-job-kind="${k}"`);
    for (const s of JOB_STATES) {
      const out = drawJob(job("j", { jobState: s, state: JOB_LENS_STATE[s] }));
      expect(out).toContain(`data-agent-job-state="${s}"`);
      expect(out).toContain(`>${JOB_STATE_WORDS[s]}<`);
    }
  });
  it("draws the plain kind, never the raw kind, on the map row, the phone line and the dock (metorite-78)", () => {
    const raw = job("github_action");
    const html = [
      drawJob(raw),
      renderToStaticMarkup(createElement(JobLine, { row: raw, compact: true })),
      renderToStaticMarkup(createElement(AgentJobs, { rows: [raw], nowMs: NOW })),
    ];
    for (const out of html) {
      expect(out).toContain(">GitHub Actions<");
      expect(out).not.toContain(">github_action<");
    }
    expect(renderToStaticMarkup(createElement(AgentJobs, { rows: [job("pr-check", { job: "ci_local" })], nowMs: NOW }))).toContain(
      ">Local CI · pr-check<",
    );
  });
  it("draws no link for a job with none", () => {
    expect(drawJob(job("j", { link: null }))).not.toContain("<a ");
  });
  it("shows the name only under 60 % zoom", () => {
    const out = drawJob(job("pr-check"), { namesOnly: true });
    expect(out).toContain(">GitHub Actions · pr-check<");
    expect(out).not.toContain(">Running<");
    expect(out).not.toContain("<a ");
  });
});

describe("untrusted text never draws as HTML", () => {
  it("escapes the job name on the map row, the phone line and the dock", () => {
    const row = job(EVIL);
    const html = [
      drawJob(row),
      renderToStaticMarkup(createElement(JobLine, { row, nowMs: NOW })),
      renderToStaticMarkup(createElement(AgentJobs, { rows: [row], nowMs: NOW })),
    ].join("");
    expect(html).toContain("&lt;img src=x");
    expect(html).not.toMatch(/<img src=x/);
  });
  it("never puts a script link in an href, from the read to the dock", () => {
    const m = map([
      {
        child_id: "j1", run_id: "r1", session_id: "a", name: EVIL, state: "working", age: 5,
        job_kind: "ci_local", link: "javascript:alert(1)",
      },
    ]);
    const model = buildLensModel(m, new Map(), { email: "ana@x.test" });
    const out = renderToStaticMarkup(
      createElement(AgentDetails, {
        model, selection: { kind: "session", id: "a" }, onSelect: () => {}, onOpenTask: () => {},
        nameOf: (e: string) => e, nowMs: NOW,
      }),
    );
    expect(out).toContain('data-agent-detail-job="running"');
    expect(out).not.toContain("javascript:");
    expect(out).not.toMatch(/<img src=x/);
  });
});

describe("the details dock lists the full child tree", () => {
  it("lists every job of the session, the folded ones too, the most urgent first", () => {
    const m = map([
      { child_id: "j-old", run_id: "r1", session_id: "a", name: "old pass", state: "completed", age: 99_000,
        last_at: new Date(NOW - 5 * 3_600_000).toISOString(), job_kind: "github_action", link: null },
      { child_id: "j-fail", run_id: "r1", session_id: "a", name: "box ci", state: "failed", age: 600, job_kind: "ci_local", link: null },
      { child_id: "j-run", run_id: "r1", session_id: "a", name: "release", state: "working", age: 60, job_kind: "release", link: null },
    ]);
    const model = buildLensModel(m, new Map(), { email: "ana@x.test" });
    const out = renderToStaticMarkup(
      createElement(AgentDetails, {
        model, selection: { kind: "session", id: "a" }, onSelect: () => {}, onOpenTask: () => {},
        nameOf: (e: string) => e, nowMs: NOW,
      }),
    );
    const order = [...out.matchAll(/data-agent-detail-job="(\w+)"/g)].map((x) => x[1]);
    expect(order).toEqual(["failed", "running", "passed"]);
    expect(out).toContain("3 jobs · 1 job running · 1 failed");
  });
  it("says a queued job is queued in the dock, as the map row does (Opus review P2)", () => {
    const m = map([
      { child_id: "j-q", run_id: "r1", session_id: "a", name: "pr-check", state: "queued", age: 5, job_kind: "github_action", link: null },
      { child_id: "j-r", run_id: "r1", session_id: "a", name: "box", state: "working", age: 9, job_kind: "ci_local", link: null },
    ]);
    const model = buildLensModel(m, new Map(), { email: "ana@x.test" });
    // `session=` says working for the queued job. The tree row wins.
    const read = parseAgentMap({
      sessions: [session("a")],
      runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working" }],
      lines: [], count: 1, truncated: false, viewer: "admin",
      children: [
        { child_id: "j-q", run_id: "r1", session_id: "a", name: "pr-check", state: "working", age: 5, job_kind: "github_action", link: null },
        { child_id: "j-r", run_id: "r1", session_id: "a", name: "box", state: "working", age: 9, job_kind: "ci_local", link: null },
      ],
    })!;
    const out = renderToStaticMarkup(
      createElement(AgentDetails, {
        model, selection: { kind: "session", id: "a" }, onSelect: () => {}, onOpenTask: () => {},
        nameOf: (e: string) => e, nowMs: NOW,
        read: sessionRead(read, "a"),
      }),
    );
    expect(out).toContain('data-agent-detail-job="queued"');
    expect(out).toContain("2 jobs · 1 job running · 1 queued");
    expect(out).not.toContain("2 jobs running");
  });
  /** The `session=` read of session `a`: each open job says working, queued or not. */
  const sessionReadOf = (ids: string[]) =>
    sessionRead(
      parseAgentMap({
        sessions: [session("a")],
        runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working" }],
        lines: [], count: 1, truncated: false, viewer: "admin",
        children: ids.map((id, i) => ({
          child_id: id, run_id: "r1", session_id: "a", name: id, state: "working", age: 5 + i, job_kind: "github_action", link: null,
        })),
      })!,
      "a",
    );
  const dock = (m: ReturnType<typeof map>, ids: string[]) =>
    renderToStaticMarkup(
      createElement(AgentDetails, {
        model: buildLensModel(m, new Map(), { email: "ana@x.test" }), selection: { kind: "session", id: "a" },
        onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW, read: sessionReadOf(ids),
      }),
    );
  it("says Open, never Running, for a job that only `session=` holds under Active (F1)", () => {
    // Active reads the plain map, which holds no job row.
    const active = parseAgentMap({
      sessions: [session("a", { jobs: { total: 1, working: 1, failed: 0, done: 0, unknown: 0 } })],
      runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working" }],
      lines: [], children: [], count: 1, truncated: false, viewer: "admin",
    })!;
    expect(active.jobs).toEqual([]);
    const out = dock(active, ["j-q"]);
    expect(out).toContain('data-agent-detail-job="open"');
    expect(out).toContain(">Open<");
    expect(out).toContain("1 job · 1 job open");
    expect(out).not.toContain(">Running<");
    expect(out).not.toContain("running");
  });
  it("says Open for a job that the caps of the tree left out under All (F1)", () => {
    const m = map([
      { child_id: "j-r", run_id: "r1", session_id: "a", name: "box", state: "working", age: 9, job_kind: "ci_local", link: null },
    ]);
    const out = dock(m, ["j-r", "j-cut"]);
    const states = [...out.matchAll(/data-agent-detail-job="(\w+)"/g)].map((x) => x[1]).sort();
    expect(states).toEqual(["open", "running"]);
    expect(out).toContain("2 jobs · 1 job running · 1 open");
  });
  it("draws no job section for a session with no job", () => {
    expect(renderToStaticMarkup(createElement(AgentJobs, { rows: [], nowMs: NOW }))).toBe("");
  });
});

describe("the foot summary of a card", () => {
  const model = buildLensModel(map(), new Map(), { email: "ana@x.test" });
  const a = model.byId.get("a")!;
  it("says the sub-agents and the jobs from the job counts of the summary, as open jobs", () => {
    const out = renderToStaticMarkup(createElement(SessionCard, { session: a, nowMs: NOW, onOpen: () => {}, onMap: true }));
    expect(out).toContain('title="2 subagents · 1 working · 1 job open · 1 failed"');
    expect(out).toContain("data-agent-job-count");
    expect(out).toContain("data-agent-job-failed");
  });
  it("keeps the full words in the title and a job count with no word, so the foot never clips it (capture 09)", () => {
    const rows = buildLensModel(
      map([
        { child_id: "j1", run_id: "r1", session_id: "a", name: "pr-check", state: "working", age: 5, job_kind: "github_action", link: null },
      ]),
      new Map(),
      { email: "ana@x.test" },
    ).byId.get("a")!;
    const full = "2 subagents · 1 working · 1 job running · 1 failed";
    const chip = renderToStaticMarkup(createElement(SessionCard, { session: rows, nowMs: NOW, onOpen: () => {}, onMap: true }));
    expect(chip).toContain(`title="${full}"`);
    const button = renderToStaticMarkup(
      createElement(SessionCard, { session: rows, nowMs: NOW, onOpen: () => {}, onToggleSubs: () => {}, onMap: true, jobsUnfold: true }),
    );
    expect(button).toContain(`title="${full}"`);
    // The short form: the open count is a bare number that does not shrink.
    expect(chip).toMatch(/data-agent-job-count=""[^>]*>.*?<span data-agent-job-open="">1<\/span>/);
    expect(chip).toMatch(/class="inline-flex shrink-0[^"]*" data-agent-job-count=""/);
    expect(chip).not.toMatch(/>1 running</);
  });
  it("opens the rows of a card with jobs and no sub-agent on the whole map only", () => {
    const jobsOnly = buildLensModel(
      parseAgentMap({
        sessions: [session("b", { jobs: { total: 1, working: 1, failed: 0, done: 0, unknown: 0 } })],
        runs: [{ run_id: "r2", session_id: "b", task_id: "t2", title: "T", state: "working" }],
        lines: [], count: 1, truncated: false, viewer: "admin",
        children: [{ child_id: "j1", run_id: "r2", session_id: "b", name: "ci", state: "working", age: 5, job_kind: "ci_local", link: null }],
        truncated_counts: { sessions: 0, subagents: 0, jobs: 0 },
      })!,
      new Map(),
      { email: "ana@x.test" },
    ).byId.get("b")!;
    const card = (jobsUnfold: boolean) =>
      renderToStaticMarkup(
        createElement(SessionCard, { session: jobsOnly, nowMs: NOW, onOpen: () => {}, onToggleSubs: () => {}, onMap: true, jobsUnfold }),
      );
    expect(card(true)).toContain("data-agent-sub-toggle");
    expect(card(true)).toContain('aria-label="Show 1 job running of b"');
    // Active: the jobs are a fact of the foot, and the rows do not open.
    expect(card(false)).not.toContain("data-agent-sub-toggle");
    expect(card(false)).toContain('title="1 job running"');
  });
});
