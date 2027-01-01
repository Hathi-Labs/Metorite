// Fence of `computeRun.ts` (SBX-UX1): the parse of a run result.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ThinkingContainer from "@/components/ThinkingContainer";
import type { ToolEvent } from "@/components/MarkdownMessage";
import { eventFailed } from "@/lib/toolSteps";
import { parseRunResult, refusalOf, runFailed, withoutRefMarker } from "@/lib/computeRun";

const frame = (n: string, b: string) => `<<<${n} 0123456789abcdef>>>\n${b}\n<<<END ${n} 0123456789abcdef>>>`;
const result = (over: Record<string, unknown> = {}) =>
  JSON.stringify({
    ok: true, exit_code: 0, timed_out: false,
    stdout: frame("COMPUTE STDOUT", "hi"), stderr: frame("COMPUTE STDERR", ""),
    truncated: false, files: [{ name: "a.csv", size: 3, saved_as: "a.csv", shown_in_chat: true }],
    ...over,
  }) + "\n[tr_0123abcd usable as input of compute_run]";

describe("parseRunResult", () => {
  it("drops the frame and the tr_ line", () => {
    const v = parseRunResult(result());
    expect(v?.kind === "output" && v.out.stdout).toBe("hi");
    expect(withoutRefMarker("x\n[tr_0123abcd usable as input of compute_run]")).toBe("x");
  });
  it("gives a file chip no path, so it is never a link that may not open", () => {
    const v = parseRunResult(result());
    expect(v?.kind === "output" && v.out.files).toEqual([{ name: "a.csv", size: 3 }]);
  });
  it("tells failure for each case", () => {
    expect(runFailed(parseRunResult(result()))).toBe(false);
    expect(runFailed(parseRunResult(result({ exit_code: 2 })))).toBe(true);
    expect(runFailed(parseRunResult(result({ timed_out: true, exit_code: null })))).toBe(true);
    expect(runFailed(parseRunResult("compute_run: the daily limit of runs is reached. Try again tomorrow."))).toBe(true);
    expect(refusalOf("hello")).toBeNull();
  });
});

describe("the trail header agrees with the step row", () => {
  const ev = (res: string): ToolEvent => ({ id: "c", name: "compute_run", args: { code: "x" }, status: "done", result: res, startedAt: 1, endedAt: 2 });
  const stopped = "[compute_run: the run was stopped before it ended, probably because it used more than the 1 GB memory limit of its container. Read less data, or fewer columns. This run counts against the daily limit.]";
  it("counts a refusal, an exit, a time-out and a memory stop as failed", () => {
    expect(eventFailed(ev(result()))).toBe(false);
    expect(eventFailed(ev("compute_run: other runs hold the sandbox now, so nothing ran. Try again in a minute."))).toBe(true);
    expect(eventFailed(ev(result({ exit_code: 1 })))).toBe(true);
    expect(eventFailed(ev(result({ timed_out: true, exit_code: null })))).toBe(true);
    expect(eventFailed(ev(result({ exit_code: null, stderr: frame("COMPUTE STDERR", stopped) })))).toBe(true);
  });
  it("draws the failed count in the header", () => {
    const html = (e: ToolEvent) =>
      renderToStaticMarkup(createElement(ThinkingContainer, { toolEvents: [e], progressLines: [], isActive: false }));
    expect(html(ev(result({ exit_code: 1 })))).toContain("1 step didn&#x27;t work");
    expect(html(ev(result()))).not.toContain("1 step didn&#x27;t work");
  });
});
