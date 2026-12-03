/**
 * The work path in the details dock (WS-MCP AMR-11, task 4229). The dock draws
 * one path of the picked task. The current step is a chip, a stuck step takes
 * the AMR-9 tone, a handoff stands inline, untrusted text draws as text, and
 * the phone reads a vertical list.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { toneChip } from "../lib/agentBaton";
import { buildLensModel } from "../lib/agentLenses";
import { session } from "../lib/agentLensesFixtures";
import { parseAgentMap } from "../lib/agentMap";
import { sessionRead } from "../lib/agentSessionReads";
import { AgentDetails } from "./AgentDetails";
import { AgentWorkPath, PATH_LIST_CLASS } from "./AgentWorkPath";
import { workPath } from "../lib/agentWorkPath";

const NOW = Date.parse("2026-11-29T22:00:00Z");
const EVIL = "<img src=x onerror=alert(1)>";
const PR = "https://github.com/acme/repo/pull/2971";

const stages = (ci: Record<string, unknown> = { state: "passed", link: PR, since: "2026-11-29T15:20:00Z" }) => [
  { stage: "build", state: "passed", since: "2026-11-29T14:10:00Z", link: PR, detail: null },
  { stage: "verify", state: "pending", since: "2026-11-29T14:30:00Z", link: null, detail: "claimed", record: "v2" },
  { stage: "review", state: "pending", since: "2026-11-29T15:00:00Z", link: null, detail: "claimed" },
  { stage: "ci", link: null, detail: null, ...ci },
  { stage: "merge", state: "pending", since: null, link: null, detail: null },
  { stage: "release", state: "pending", since: null, link: null, detail: "no release record" },
  { stage: "live", state: "pending", since: null, link: null, detail: "no release record" },
];

const answer = (over: { ci?: Record<string, unknown>; stage?: string; name?: string; handoffs?: unknown[] } = {}) =>
  parseAgentMap({
    sessions: [session("a", { name: over.name ?? "lane-amr5", role: "builder" }), session("b", { name: EVIL })],
    runs: [{
      run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working", age: 3600,
      stages: stages(over.ci), stage: over.stage ?? "merge", waiting_on_person: false, waiting_since: null,
    }],
    lines: [],
    children: [
      { child_id: "v1", run_id: "r1", session_id: "a", name: EVIL, state: "completed", model: "verif <b>x</b>", age: 900 },
      { child_id: "v2", run_id: "r1", session_id: "a", name: "verifier", state: "completed", model: EVIL, age: 800 },
    ],
    handoffs: over.handoffs ?? [],
    count: 1, truncated: false, viewer: "admin",
  })!;

const dock = (map: ReturnType<typeof answer>) =>
  renderToStaticMarkup(
    createElement(AgentDetails, {
      model: buildLensModel(map, new Map(), { email: "ana@x.test" }),
      selection: { kind: "session", id: "a" },
      onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW,
      read: sessionRead(map, "a"),
    }),
  );

describe("the work path in the dock", () => {
  it("draws the path of the picked task, in order, with the current step marked", () => {
    const out = dock(answer());
    expect(out).toContain('data-agent-work-path=""');
    const order = [...out.matchAll(/data-agent-path-step="(\w+)"/g)].map((m) => m[1]);
    expect(order).toEqual(["claimed", "built", "verified", "reviewed", "pr", "ci", "queue", "merged", "released", "live"]);
    expect(out.match(/aria-current="step"/g)).toHaveLength(1);
    expect(out).toMatch(/data-agent-path-step="queue" data-agent-path-status="current"/);
    expect(out).toMatch(/data-agent-path-step="live" data-agent-path-status="no-data"/);
    expect(out).toContain("PR 2971");
    expect(out).toContain("builder");
    // The reader hears the role too (F4).
    expect(out).toMatch(/aria-label="Claimed \(lane-amr5, builder\)/);
  });

  it("reads a Released stage that is not tracked as no data (F5)", () => {
    const map = answer({ stage: "release" });
    map.runs[0].stages = map.runs[0].stages?.map((s) =>
      s.stage === "live" ? { ...s, state: "na", detail: "not tracked yet" } : s,
    );
    expect(dock(map)).toMatch(/data-agent-path-step="live" data-agent-path-status="no-data"/);
  });

  it("draws a stuck step in the AMR-9 tone", () => {
    const out = renderToStaticMarkup(
      createElement(AgentWorkPath, {
        path: workPath({
          run: answer({ ci: { state: "failed", link: PR, since: "2026-11-29T15:20:00Z" }, stage: "ci" }).runs[0],
          holder: { name: "lane", role: null }, children: [], jobs: [], handoffs: [],
          nodeName: () => null, personName: (e) => e, nowMs: NOW,
        }),
        nowMs: NOW,
      }),
    );
    expect(out).toMatch(/data-agent-path-step="ci" data-agent-path-status="current" data-agent-path-tone="failed"/);
    expect(out).toContain(toneChip("failed"));
    expect(out).toContain("CI failed");
  });

  it("draws a handoff inline, with the giver and the taker, as text", () => {
    const out = dock(answer({
      handoffs: [{ kind: "handed_to", from: "a", to: "b", taker: "agent", person: null, at: "2026-11-29T15:10:00Z", task_id: "t1" }],
    }));
    expect(out).toContain('data-agent-path-handoff=""');
    expect(out).toContain("Handed from lane-amr5 to &lt;img src=x onerror=alert(1)&gt;");
    const flat = [...out.matchAll(/data-agent-path-(?:step="(\w+)"|handoff="")/g)].map((m) => m[1] ?? "handoff");
    // The pull request opened at 14:10, the last step before the 15:10 handoff.
    expect(flat.indexOf("handoff")).toBe(flat.indexOf("pr") + 1);
  });

  it("never draws a name or a model as markup", () => {
    const out = dock(answer({ name: EVIL }));
    expect(out).not.toMatch(/<img src=x/);
    expect(out).not.toContain("<b>x</b>");
    expect(out).toContain("&lt;img src=x onerror=alert(1)&gt;");
  });

  it("draws a link only when it is http or https, in a new tab", () => {
    const map = answer({ ci: { state: "passed", link: "javascript:alert(1)", since: null } });
    const out = dock(map);
    expect(out).not.toContain("javascript:");
    const links = [...out.matchAll(/<a [^>]*data-agent-path-link=""[^>]*>/g)].map((m) => m[0]);
    expect(links.length).toBeGreaterThan(0);
    for (const a of links) {
      expect(a).toMatch(/href="https:\/\//);
      expect(a).toContain('rel="noopener noreferrer"');
      expect(a).toContain('target="_blank"');
    }
  });

  it("reads a vertical list on a phone and one row from md", () => {
    const out = dock(answer());
    expect(out).toContain(`<ol class="${PATH_LIST_CLASS}"`);
    expect(PATH_LIST_CLASS.split(" ")).toEqual(expect.arrayContaining(["flex-col", "md:flex-row", "md:flex-wrap"]));
    expect(PATH_LIST_CLASS.split(" ")).not.toContain("flex-row");
    // The arrows between the steps show only from md.
    expect(out).toMatch(/class="[^"]*hidden[^"]*md:inline[^"]*"/);
  });

  it("draws no path when the read gives no stages", () => {
    const map = parseAgentMap({
      sessions: [session("a")], runs: [{ run_id: "r1", session_id: "a", task_id: "t1", title: "T", state: "working" }],
      lines: [], children: [], count: 1, truncated: false, viewer: "admin",
    })!;
    expect(dock(map)).not.toContain("data-agent-work-path");
  });

  it("adds no colour of its own: each tone comes from statusAccent through agentBaton", () => {
    const source = readFileSync(new URL("./AgentWorkPath.tsx", import.meta.url), "utf-8");
    expect(source).not.toMatch(/\b(?:bg|text|border)-(?:red|green|amber|blue|yellow|gray)-\d/);
    expect(source).not.toMatch(/#[0-9a-f]{3,6}\b/i);
  });
});
