// WS-55 SW-11a — Needs attention (`external_agent_access.md` §12.7).
//
// The runner has no DOM. The rules are called directly, and the list is
// rendered to a string. The server decides every row, every count and
// `can_act`, so these tests hold the words, the order, the acts each row
// offers and the wiring of the page. The R8 half is
// `tests/unit/test_needs_attention_r8.py`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ModeSwitch } from "@/components/ModeSwitch";

import { NeedsAttentionList } from "../components/NeedsAttentionList";
import {
  ACTION_HINT,
  ACTION_LABEL,
  type AttentionPage,
  type AttentionRow,
  CANNOT_ACT,
  CONNECTION_GONE,
  EMPTY_COPY,
  STALLED_QUIET_HINT,
  attentionGroups,
  attentionPage,
  badgeText,
  cappedLine,
  closeRunCopy,
  ownerText,
  resumeBody,
  rowActions,
  rowDetail,
  rowKey,
  runActBlocked,
} from "./needsAttention";

const TASK = "7f1d0b8a-1c2e-4a4b-9d3e-2f6a1b0c9d8e";
const RUN = "0a3c5e7f-9b1d-4f2a-8c6e-4d2b0a8f6c4e";
const BLOCKER = "5e4d3c2b-1a09-4f8e-b7d6-c5b4a3928170";

function row(over: Partial<AttentionRow>): AttentionRow {
  return {
    kind: "stalled",
    task_id: TASK,
    task_number: 12,
    title: "Fix the extruder",
    project_id: "p1",
    project_name: "Ops",
    parent_task_id: null,
    category: "todo",
    archived: false,
    owner: "alice@x.io",
    owner_name: "Alice Archer",
    since: "2026-10-25T08:00:00+00:00",
    age_hours: 3.4,
    run_id: RUN,
    run_status: "in_progress",
    client_via: "mcp:claude.ai:claude-code",
    client_name: "Claude Code",
    reason: "agent_quiet",
    blocker_id: null,
    blocker_number: null,
    blocker_title: null,
    action: "resume",
    actions: ["resume", "close_run"],
    can_act: true,
    yours: false,
    ...over,
  };
}

const stalled = row({});
const dangling = row({
  kind: "dangling",
  task_number: 13,
  reason: "archived",
  run_status: "awaiting",
  action: "close_run",
  actions: ["close_run"],
  age_hours: 50,
});
const blocked = row({
  kind: "blocked",
  task_number: 14,
  title: "Ship the widget",
  run_id: null,
  run_status: null,
  client_via: null,
  client_name: null,
  reason: null,
  blocker_id: BLOCKER,
  blocker_number: 9,
  blocker_title: "Design the bracket",
  action: "open_blocker",
  actions: ["open_blocker"],
  owner: null,
  owner_name: null,
  age_hours: 0.5,
});

// WS-MCP SW-44 — an app project with open tasks and no lead. The row names a
// project, so every task key is null.
const APP = "3c2b1a09-8f7e-4d6c-b5a4-938271605f4e";
const noLead = row({
  kind: "no_lead",
  task_id: null,
  task_number: null,
  title: "CRM",
  project_id: APP,
  project_name: "CRM",
  category: null,
  owner: null,
  owner_name: null,
  run_id: null,
  run_status: null,
  client_via: null,
  client_name: null,
  reason: null,
  open_tasks: 3,
  action: "open_project",
  actions: ["open_project"],
});

function page(rows: AttentionRow[], over: Partial<AttentionPage> = {}): AttentionPage {
  const counts = { stalled: 0, dangling: 0, blocked: 0, no_lead: 0 };
  for (const r of rows) counts[r.kind] += 1;
  return {
    rows,
    counts,
    total: rows.length,
    listed: rows.length,
    offset: 0,
    limit: 200,
    capped: false,
    ...over,
  };
}

describe("the header badge", () => {
  it("shows the count only while something waits", () => {
    expect(badgeText(0)).toBeNull();
    expect(badgeText(null)).toBeNull();
    expect(badgeText(undefined)).toBeNull();
    expect(badgeText(Number.NaN)).toBeNull();
    expect(badgeText(1)).toBe("1 needs attention");
    expect(badgeText(3)).toBe("3 need attention");
  });
});

describe("the page shape", () => {
  it("reads the route's answer, and drops a row it cannot read", () => {
    const got = attentionPage({
      rows: [stalled, { kind: "other", task_id: "x" }, { kind: "blocked" }],
      counts: { stalled: 1 },
      total: 1,
    });
    expect(got.rows).toEqual([stalled]);
    expect(got.counts).toEqual({ stalled: 1, dangling: 0, blocked: 0, no_lead: 0 });
    expect(got.total).toBe(1);
    expect(got.capped).toBe(false);
    expect(attentionPage(null).rows).toEqual([]);
  });

  it("groups the rows by kind, in the server's order, and skips an empty kind", () => {
    const groups = attentionGroups(page([blocked, stalled]));
    expect(groups.map((g) => g.kind)).toEqual(["stalled", "blocked"]);
    expect(groups[0].heading).toBe("Stalled agent runs");
    expect(groups[1].rows).toEqual([blocked]);
  });

  it("says when a kind holds more than the list shows", () => {
    expect(cappedLine(page([stalled]))).toBeNull();
    expect(cappedLine(page([stalled], { total: 250, listed: 200, capped: true }))).toBe(
      "Showing 1 of 250. The oldest come first.",
    );
  });

  it("keys a row by its run or its link, so two rows of one task differ", () => {
    expect(rowKey(stalled)).not.toBe(rowKey(blocked));
    expect(rowKey(blocked)).toContain(BLOCKER);
  });
});

describe("the words of a row", () => {
  it("says why each kind is here, and for how long", () => {
    expect(rowDetail(stalled)).toBe("Claude Code sent nothing for 3 hours.");
    expect(rowDetail(row({ reason: "answer_unread" }))).toBe(
      "Claude Code did not read the answer for 3 hours.",
    );
    expect(rowDetail(dangling)).toBe(
      "The task is archived. The run of Claude Code is still open, quiet for 2 days.",
    );
    expect(rowDetail(row({ kind: "dangling", reason: "cancelled" }))).toContain(
      "The task is cancelled.",
    );
    expect(rowDetail(blocked)).toBe(
      "Blocked by #9 Design the bracket for under an hour. It is in the backlog, and nobody holds it.",
    );
    const many = row({
      ...blocked,
      blockers: [
        { id: "b1", number: 9, title: "Design the bracket" },
        { id: "b2", number: 10, title: "Order steel" },
      ],
      blocker_count: 2,
    });
    const text = rowDetail(many);
    expect(text).toContain("Blocked by 2 tasks");
    expect(text).toContain("Design the bracket");
    expect(text).toContain("Order steel");
  });

  it("says what an early quiet blocking run holds up (EOS-5)", () => {
    const quiet = row({
      reason: "quiet_blocking",
      age_hours: 0.58, // 35 minutes, as the server rounds it
      blocks_open: 3,
      action: "close_run",
      actions: ["close_run"],
      can_resume: false,
    });
    expect(rowDetail(quiet)).toBe(
      "No activity on the run of Claude Code for 35 minutes. It blocks 3 open tasks.",
    );
    // Under 2 hours reads in minutes, and from 2 hours in hours.
    expect(rowDetail({ ...quiet, age_hours: 1.5, blocks_open: 1 })).toBe(
      "No activity on the run of Claude Code for 90 minutes. It blocks 1 open task.",
    );
    expect(rowDetail({ ...quiet, age_hours: 3.4 })).toContain("for 3 hours.");
    // The server offers Close the run only, because Resume refuses a run
    // with no recovery record.
    expect(rowActions(quiet)).toEqual(["close_run"]);
  });

  it("words the stalled hint for a quiet row, and keeps it with none (EOS-5)", () => {
    const hint = (rows: AttentionRow[]) =>
      attentionGroups(
        attentionPage({ rows, counts: { stalled: rows.length }, total: rows.length }),
      )[0].hint;
    // With no quiet row (the flag is off), the text is as before.
    expect(hint([stalled])).toBe(
      "An agent stopped working, and no session came back after one nudge. Resume asks an agent to continue. Close the run frees the task for anyone.",
    );
    const quiet = row({ reason: "quiet_blocking", run_id: "r2" });
    for (const rows of [[quiet], [stalled, quiet]]) {
      expect(hint(rows)).toBe(STALLED_QUIET_HINT);
    }
    expect(STALLED_QUIET_HINT).toContain("may still come back");
    expect(STALLED_QUIET_HINT).toContain("Ask the owner of the run before you close it.");
    expect(STALLED_QUIET_HINT).not.toContain("An agent stopped working");
  });

  it("names the owner, the caller as You, and no owner", () => {
    expect(ownerText(stalled)).toBe("Alice Archer");
    expect(ownerText(row({ yours: true }))).toBe("You");
    expect(ownerText(blocked)).toBe("No owner");
    const labels = new Map([["erin@x.io", "Erin Evans"]]);
    expect(ownerText(row({ owner: "erin@x.io", owner_name: "erin@x.io" }), labels)).toBe(
      "Erin Evans",
    );
  });
});

describe("the acts of a row", () => {
  it("offers Resume first and Close the run second on a stalled row", () => {
    expect(rowActions(stalled)).toEqual(["resume", "close_run"]);
    expect(rowActions(dangling)).toEqual(["close_run"]);
    expect(rowActions(blocked)).toEqual(["open_blocker"]);
  });

  it("offers no run act that the server refuses, and says who can act", () => {
    const refused = row({ can_act: false });
    expect(rowActions(refused)).toEqual([]);
    expect(runActBlocked(refused)).toBe(true);
    // Opening a blocker is a read, so it never needs the right.
    expect(rowActions(row({ ...blocked, can_act: false }))).toEqual(["open_blocker"]);
    expect(runActBlocked(blocked)).toBe(false);
  });

  it("offers Close the run only when the run's connection is gone", () => {
    // The server already sends `actions: ["close_run"]`. The rule also holds
    // when an older answer still lists Resume.
    const gone = row({ connection_gone: true, can_resume: false });
    expect(rowActions(gone)).toEqual(["close_run"]);
    expect(rowActions(row({ connection_gone: true, actions: ["close_run"] }))).toEqual([
      "close_run",
    ]);
  });

  it("says which act keeps the task and which frees it", () => {
    // READY-4: the agent that goes on can be a new one.
    expect(`${ACTION_HINT.resume} ${STALLED_QUIET_HINT}`).not.toContain("same agent client");
    expect(ACTION_HINT.resume).toContain("keeps the task");
    expect(ACTION_HINT.close_run).toContain("free the task for anyone");
    expect(ACTION_HINT.close_run).toContain("moves to its lane");
  });

  it("asks before it closes a run, and says that the assignees stay and the task moves to its lane", () => {
    const copy = closeRunCopy(dangling);
    expect(copy.title).toBe("Close this agent run?");
    expect(copy.body).toContain("Claude Code");
    expect(copy.body).toContain("The assignees stay. The task moves to its lane");
    expect(copy.confirm).toBe(ACTION_LABEL.close_run);
  });

  it("sends the key it is given, and a fresh one when it is given none", () => {
    expect(resumeBody("k1")).toEqual({ idempotency_key: "k1" });
    const a = resumeBody().idempotency_key;
    const b = resumeBody().idempotency_key;
    expect(a).not.toBe(b);
  });
});

describe("the list", () => {
  const noop = () => {};
  const html = (p: AttentionPage | null, error: string | null = null) =>
    renderToStaticMarkup(
      createElement(NeedsAttentionList, {
        page: p,
        error,
        onOpenTask: noop,
        onBack: noop,
        onChanged: noop,
      }),
    );

  it("draws each kind as a section, each row as a task link with its acts", () => {
    const out = html(page([stalled, dangling, blocked]));
    expect(out).toContain("Stalled agent runs");
    expect(out).toContain("Agent runs on closed tasks");
    expect(out).toContain("Blocked by parked work");
    expect(out.indexOf("Stalled agent runs")).toBeLessThan(out.indexOf("Blocked by parked work"));
    expect(out).toContain(`href="/projects?task=${TASK}"`);
    expect(out).toContain(`href="/projects?task=${BLOCKER}"`);
    expect(out).toContain(">Resume<");
    expect(out).toContain(">Close the run<");
    expect(out).toContain("Open the blocker");
    expect(out).toContain("Back to the board");
    expect(out).toContain("Owner: Alice Archer · Ops");
  });

  it("draws Close the run alone, and says why, when the connection is gone", () => {
    const out = html(page([row({ connection_gone: true, can_resume: false })]));
    expect(out).not.toContain(">Resume<");
    expect(out).toContain(">Close the run<");
    expect(out).toContain(CONNECTION_GONE.split("so it ")[0].replace("'", "&#x27;"));
  });

  it("puts what each act does in its tooltip", () => {
    const out = html(page([stalled]));
    expect(out).toContain(`title="${ACTION_HINT.resume}"`);
    expect(out).toContain(`title="${ACTION_HINT.close_run}"`);
  });

  it("draws no button for a run act the caller may not take", () => {
    const out = html(page([row({ can_act: false })]));
    expect(out).not.toContain(">Resume<");
    expect(out).not.toContain(">Close the run<");
    // The markup escapes the apostrophe, so the check reads the words after it.
    expect(out).toContain(CANNOT_ACT.split("member, ")[1]);
  });

  it("says what is empty, and loads with a skeleton", () => {
    expect(html(page([]))).toContain(EMPTY_COPY.message);
    expect(html(null)).toContain("Loading the list");
    expect(html(null, "Could not read the list.")).toContain("Could not read the list.");
  });
});

describe("the page wires the lens", () => {
  const src = readFileSync(join(__dirname, "../page.tsx"), "utf8");

  it("reads the list for the project on screen, and again after an act", () => {
    expect(src).toContain("attentionApi");
    expect(src).toMatch(/\.list\(attentionProject\)/);
    expect(src).toMatch(/onChanged=\{\(\) => setAttentionVersion\(/);
  });

  it("opens the lens from the one toggle, and a view pick closes it", () => {
    // HDR-1 (§9e.3 rule 7): the badge and the toggle are one control.
    expect(src).not.toContain("data-attention-badge");
    expect(src).toContain("data-attention-toggle");
    // The desktop switch picks through `pickMode`, which leaves the lens.
    expect(src).toMatch(/const pickMode = \(next: ViewMode\) => \{\s*setAttentionFor\(null\);/);
    expect(src).toMatch(/layout="toolbar"\s*onPick=\{pickMode\}/);
  });

  it("closes the lens from the phone's view sheet too (fix round)", () => {
    const sheet = src.slice(src.indexOf('layout="sheet"'));
    const pick = sheet.slice(0, sheet.indexOf("setSheet(null)"));
    expect(pick).toContain("setAttentionFor(null)");
  });

  it("selects no view mode while the lens is on, on both switches", () => {
    expect(src).toMatch(/const shownMode: ViewMode \| null = attentionLens \|\| agentsLens \? null : mode;/);
    expect(src.match(/mode=\{shownMode\}/g)?.length).toBe(2);
    const html = renderToStaticMarkup(
      createElement(ModeSwitch<"board" | "list">, {
        modes: [{ id: "board", icon: "Kanban" }, { id: "list", icon: "List" }],
        mode: null,
        onPick: () => {},
      }),
    );
    expect(html).not.toContain('aria-pressed="true"');
  });

  it("keeps the lens off the view modes", () => {
    const commands = readFileSync(join(__dirname, "commands.ts"), "utf8");
    expect(commands).not.toContain("attention");
  });
});

describe("the app project with no lead (SW-44)", () => {
  const noop = () => {};
  const html = (p: AttentionPage) =>
    renderToStaticMarkup(
      createElement(NeedsAttentionList, {
        page: p,
        error: null,
        onOpenTask: noop,
        onOpenProject: noop,
        onBack: noop,
        onChanged: noop,
      }),
    );

  it("reads a project row with no task, and drops one with no project", () => {
    const got = attentionPage({
      rows: [noLead, { kind: "no_lead", task_id: null }],
      counts: { no_lead: 1 },
      total: 1,
    });
    expect(got.rows).toEqual([noLead]);
    expect(got.counts.no_lead).toBe(1);
  });

  it("draws the kind last, with its heading and its own key", () => {
    const groups = attentionGroups(page([noLead, blocked]));
    expect(groups.map((g) => g.kind)).toEqual(["blocked", "no_lead"]);
    expect(groups[1].heading).toBe("App projects with no lead");
    expect(rowKey(noLead)).toBe(`no_lead:${APP}`);
  });

  it("names the project and its open tasks", () => {
    expect(rowDetail(noLead)).toBe("3 open tasks, and no lead.");
    expect(rowDetail(row({ ...noLead, open_tasks: 1 }))).toBe("1 open task, and no lead.");
  });

  it("offers Open project only, and no write", () => {
    expect(rowActions(noLead)).toEqual(["open_project"]);
    expect(rowActions(row({ ...noLead, can_act: false }))).toEqual(["open_project"]);
    expect(runActBlocked(noLead)).toBe(false);
    expect(ACTION_LABEL.open_project).toBe("Open project");
  });

  it("links the title and the act to the project, and draws no owner line", () => {
    const out = html(page([noLead]));
    expect(out).toContain("App projects with no lead");
    expect(out).toContain(`href="/projects?project=${APP}"`);
    expect(out).toContain(">CRM<");
    expect(out).toContain("Open project");
    expect(out).toContain("3 open tasks, and no lead.");
    expect(out).not.toContain("Owner:");
    expect(out).not.toContain("?task=");
    expect(out).not.toContain(">Resume<");
    expect(out).not.toContain(">Close the run<");
  });

  it("the page opens the project of the row", () => {
    const src = readFileSync(join(__dirname, "../page.tsx"), "utf8");
    expect(src).toMatch(/onOpenProject=\{\(id\) => \{/);
  });
});
