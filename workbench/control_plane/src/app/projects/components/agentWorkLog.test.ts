/**
 * The work log on the task card (SRV-5d, task 7396, `metorite_forge.md` §23.5):
 * the words of each step, plain text, the gap line and the folded view. The
 * reads of the real panel are in `agentRunPanelStates.test.ts`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { readWorkLog, sendsNoSteps, type WorkLogLine, type WorkLogRow, workLogItems, foldedItems } from "../lib/workLog";
import { AgentWorkLog } from "./AgentWorkLog";

const row = (seq: number, lines: WorkLogLine[], start_id = "s-1"): WorkLogRow => ({ start_id, seq, lines });
const step = (k: string, n: number, failed = 0): WorkLogLine => ({ at: "2026-12-31T10:00:00Z", k, n, failed });
const said = (text: string): WorkLogLine => ({ at: "2026-12-31T10:00:00Z", said: text });
const draw = (rows: WorkLogRow[], failed = false) =>
  renderToStaticMarkup(createElement(AgentWorkLog, { rows, failed, onRetry: () => undefined }));
/** The words that a reader sees. */
const words = (html: string) => html.replace(/<[^>]+>/g, "");

describe("the words of a step (§23.5 B)", () => {
  it.each([
    ["read", "Read 1 file", "Read 3 files"],
    ["change", "Changed 1 file", "Changed 3 files"],
    ["search", "Searched 1 time", "Searched 3 times"],
    ["test", "Ran tests", "Ran tests 3 times"],
    ["git", "Used git 1 time", "Used git 3 times"],
    ["command", "Ran 1 command", "Ran 3 commands"],
    ["web", "Read 1 web page", "Read 3 web pages"],
    ["metorite", "Used Metorite 1 time", "Used Metorite 3 times"],
    ["agent", "Started 1 sub-agent", "Started 3 sub-agents"],
    ["other", "Used 1 other tool", "Used 3 other tools"],
  ])("draws %s for one and for more", (kind, one, many) => {
    expect(words(draw([row(0, [step(kind, 1)])]))).toBe(`Work log${one}`);
    expect(words(draw([row(0, [step(kind, 3)])]))).toBe(`Work log${many}`);
  });

  it("adds the count of the steps that failed", () => {
    expect(words(draw([row(0, [step("command", 5, 2)])]))).toBe("Work logRan 5 commands, 2 failed");
    expect(words(draw([row(0, [step("test", 1, 1)])]))).toBe("Work logRan tests, 1 failed");
  });

  it("draws no line for a kind that it does not know", () => {
    expect(draw([row(0, [step("constructor", 1), step("teleport", 2)])])).toBe("");
  });
});

describe("what the agent said is plain text (§23.5 E)", () => {
  // Mutation caught: the line goes through `MarkdownBody` or as HTML.
  it("draws no tag, no link and no markdown", () => {
    const html = draw([row(0, [said('<img src=x onerror="a()"> [here](https://evil.example) **bold** https://x.example')])]);
    expect(html).toContain("&lt;img src=x onerror=&quot;a()&quot;&gt; [here](https://evil.example) **bold** https://x.example");
    expect(html).not.toMatch(/<(a|img|strong|em)\b/);
    expect(html).not.toContain("href=");
  });
});

describe("a gap in the numbers of the batches", () => {
  const MISSING = "Some lines are missing.";

  it("says that lines are missing, between the two batches", () => {
    const text = words(draw([row(0, [said("first")]), row(2, [said("third")])]));
    expect(text).toBe(`Work logfirst${MISSING}third`);
  });

  // The server keeps the newest batches, and another order counts anew.
  it("says nothing for a first batch, a next number or another order", () => {
    for (const rows of [
      [row(7, [said("a")])],
      [row(0, [said("a")]), row(1, [said("b")])],
      [row(5, [said("a")], "s-1"), row(0, [said("b")], "s-2")],
      // A higher number of another order is no gap either.
      [row(0, [said("a")], "s-1"), row(3, [said("b")], "s-2")],
      [row(0, [said("a")]), row(1, []), row(2, [said("b")])],
    ]) {
      expect(draw(rows)).not.toContain(MISSING);
    }
  });

  it("stays in view when the log is folded", () => {
    const rows = [row(0, [said("old")]), row(2, Array.from({ length: 6 }, (_, i) => said(`line ${i}`)))];
    const html = draw(rows);
    expect(html).toContain(MISSING);
    expect(html).not.toContain(">old<");
    expect(foldedItems(workLogItems(rows)).map((i) => i.kind)).toEqual(["gap", "said", "said", "said", "said", "said"]);
  });
});

describe("a coding tool that sends no steps (§23.5 A)", () => {
  const NONE = "This coding tool sends no steps.";

  it("says it for each tool but Claude Code, and for no key", () => {
    expect([null, "claude", "codex", "gemini", "custom"].map(sendsNoSteps)).toEqual([false, false, true, true, true]);
  });

  it("says it with no line, and below the lines that there are", () => {
    const bare = createElement(AgentWorkLog, { rows: [], failed: false, noSteps: true, onRetry: () => undefined });
    expect(words(renderToStaticMarkup(bare))).toBe(`Work log${NONE}`);
    const both = createElement(AgentWorkLog, { rows: [row(0, [said("a")])], failed: false, noSteps: true, onRetry: () => undefined });
    expect(words(renderToStaticMarkup(both))).toBe(`Work loga${NONE}`);
    expect(draw([row(0, [said("a")])])).not.toContain(NONE);
  });
});

describe("the block", () => {
  it("shows the newest 5 lines, and a button for all of them", () => {
    const html = draw([row(0, Array.from({ length: 8 }, (_, i) => said(`line ${i}`)))]);
    expect(html.match(/data-work-log-line/g)).toHaveLength(5);
    expect(html).toContain("line 7");
    expect(html).not.toContain(">line 2<");
    expect(html).toContain("Show all 8 lines");
  });

  it("draws nothing with no line", () => {
    expect(draw([])).toBe("");
    expect(draw([row(0, [])])).toBe("");
  });

  it("says that the read failed, only while it has no line", () => {
    expect(words(draw([], true))).toBe("The work log did not load.Try again");
    expect(draw([row(0, [said("a")])], true)).not.toContain("did not load");
  });

  it("reads only an answer of the log", () => {
    expect(readWorkLog({ run: {}, activities: [] })).toBeNull();
    expect(readWorkLog(null)).toBeNull();
    expect(readWorkLog({ on: false, rows: [], next: null, more: false })?.on).toBe(false);
  });
});
