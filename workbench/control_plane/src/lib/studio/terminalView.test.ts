/**
 * STU-CHAT D3 and D4 (task 5842): each command of a build turn is one terminal block, with its
 * command, its output, an exit chip and the install lines in view.
 *
 * Mutation: drop the install lines from the head of a long run, or read `exit 1` as passed. A case
 * turns red.
 */
import { describe, expect, it } from "vitest";

import { FLOW_STATES, type FlowState } from "@/lib/statusAccent";

import type { ToolEvent } from "@/components/MarkdownMessage";
import {
  CHECK_ERRORS,
  CHECK_OK,
  CHECK_RUNNING,
  PY_FAILED,
  READ_FILES,
  RUN_INSTALL,
  SAVE_NEW,
} from "@/components/__fixtures__/trailEvents";
import {
  STREAM_CAP,
  TAIL_LINES,
  copyText,
  durationWord,
  installedPackages,
  isInstallLine,
  parseShellResult,
  tailOf,
  termChipOf,
  terminalOf,
} from "@/lib/studio/terminalView";

describe("which steps are a terminal", () => {
  it("a check, a run and a script are; a save and a read are not", () => {
    expect(terminalOf(CHECK_ERRORS)).not.toBeNull();
    expect(terminalOf(RUN_INSTALL)).not.toBeNull();
    expect(terminalOf(PY_FAILED)).not.toBeNull();
    expect(terminalOf(SAVE_NEW)).toBeNull();
    expect(terminalOf(READ_FILES)).toBeNull();
  });
});

describe("the check of the screens", () => {
  it("with problems: each line is an error, and the chip counts them", () => {
    const v = terminalOf(CHECK_ERRORS)!;
    expect(v.command).toBe("check screens");
    expect(v.state).toBe("failed");
    expect(v.word).toBe("2 problems");
    expect(v.lines.map((l) => l.tone)).toEqual(["err", "err"]);
    expect(v.lines[0].text).toContain("Cannot find name 'formatDay'");
    // No frame line of the untrusted data reaches the member.
    expect(v.lines.some((l) => l.text.includes("<<<"))).toBe(false);
    expect(v.durationMs).toBe(1100);
  });

  it("with no problem: Passed", () => {
    const v = terminalOf(CHECK_OK)!;
    expect([v.state, v.word]).toEqual(["ok", "Passed"]);
  });

  it("while it runs: Running, and no line", () => {
    const v = terminalOf(CHECK_RUNNING)!;
    expect([v.state, v.word, v.lines.length]).toEqual(["running", "Running", 0]);
  });
});

describe("a shell run in the sandbox", () => {
  const v = terminalOf(RUN_INSTALL)!;

  it("reads the exit code from the head line, and never shows the head line", () => {
    expect(v.prompt).toBe("$");
    expect(v.command).toBe("pip install openpyxl==3.1.5 && python3 /workspace/.run/import_sales.py");
    expect([v.state, v.word]).toEqual(["ok", "exit 0"]);
    expect(v.lines[0].text).toBe("Collecting openpyxl==3.1.5");
  });

  it("marks the install lines and names each package it installed (D4)", () => {
    expect(v.installed).toEqual(["et-xmlfile 2.0.0", "openpyxl 3.1.5"]);
    expect(v.lines.filter((l) => l.tone === "install").length).toBe(6);
  });

  it("a closed block keeps the install lines above the last 20 lines", () => {
    const t = tailOf(v.lines);
    expect(t.tail.length).toBe(TAIL_LINES);
    expect(t.tail[t.tail.length - 1].text).toBe("Imported 24 rows from sales.xlsx");
    expect(t.head.map((l) => l.text)).toContain("Successfully installed et-xmlfile-2.0.0 openpyxl-3.1.5");
    expect(t.head.length + t.hidden + t.tail.length).toBe(v.lines.length);
  });

  it("a short output shows whole", () => {
    const short = tailOf(v.lines.slice(0, 5));
    expect([short.head.length, short.hidden, short.tail.length]).toEqual([0, 0, 5]);
  });

  it("a non-zero exit and a time-out fail", () => {
    const fail = parseShellResult("run_command — exit 2 in 0.3 s\nno such file");
    expect(fail).toMatchObject({ exit: 2, timedOut: false });
    const slow = terminalOf({ ...RUN_INSTALL, result: "run_command — timed out (exit 124) after 300.0 s\n(no output)" })!;
    expect([slow.state, slow.word, slow.lines.length]).toEqual(["failed", "Timed out", 0]);
    const red = terminalOf({ ...RUN_INSTALL, result: "run_command — exit 2 in 0.3 s\nno such file" })!;
    expect([red.state, red.word]).toEqual(["failed", "exit 2"]);
  });

  it("names the saved files, and keeps the save line out of the output", () => {
    const s = terminalOf({ ...RUN_INSTALL, result: "run_command — exit 0 in 1.0 s\nok\n[2 file(s) saved: chart.png, rows.csv]" })!;
    expect(s.files).toEqual(["chart.png", "rows.csv"]);
    expect(s.lines.map((l) => l.text)).toEqual(["ok"]);
  });

  it("says when the stream cut the result", () => {
    expect(v.cut).toBe(false);
    const long = terminalOf({ ...RUN_INSTALL, result: `run_command — exit 0 in 1.0 s\n${"x".repeat(STREAM_CAP)}` })!;
    expect(long.cut).toBe(true);
  });

  it("Copy holds the command and each line", () => {
    const text = copyText(v);
    expect(text.split("\n")[0]).toBe(`$ ${v.command}`);
    expect(text).toContain("Imported 24 rows from sales.xlsx");
  });
});

describe("a Python script", () => {
  it("shows stderr as errors and fails on exit 1", () => {
    const v = terminalOf(PY_FAILED)!;
    expect(v.prompt).toBe(">>>");
    expect(v.command).toContain("pd.read_csv");
    expect([v.state, v.word]).toEqual(["failed", "exit 1"]);
    expect(v.lines.every((l) => l.tone === "err")).toBe(true);
    expect(copyText(v).startsWith("import pandas")).toBe(true);
  });

  it("a refusal of the sandbox reads Refused", () => {
    const v = terminalOf({ ...PY_FAILED, result: "compute_run: other runs hold the sandbox now. Try again." })!;
    expect([v.state, v.word]).toEqual(["failed", "Refused"]);
  });
});

describe("the check of the look", () => {
  const look = (result: unknown): ToolEvent => ({
    id: "look", name: "studio_check_look", args: { package_id: "p" }, status: "done", result: JSON.stringify(result),
  });
  it("failed: each evidence line, and the count of failed checks", () => {
    const v = terminalOf(look({ ok: false, errors: [], look: "failed", failed: ["L1", "L4"], lines: "<<<STUDIO LOOK 0123456789abcdef>>>\nL1 a button sits off the page\nL4 two titles\n<<<END STUDIO LOOK 0123456789abcdef>>>" }))!;
    expect(v.command).toBe("check look");
    expect([v.state, v.word]).toEqual(["failed", "2 problems"]);
    expect(v.lines.map((l) => l.text)).toEqual(["L1 a button sits off the page", "L4 two titles"]);
  });
  it("unchecked: Not checked, with its note", () => {
    const v = terminalOf(look({ ok: false, errors: [], look: "unchecked", note: "Open the app to measure it." }))!;
    expect([v.state, v.word, v.lines[0].text]).toEqual(["skipped", "Not checked", "Open the app to measure it."]);
  });
});

describe("install lines of pip, uv and npm", () => {
  it("each tool's lines are install lines, and the packages read", () => {
    const lines = ["Resolved 3 packages in 120ms", " + httpx==0.27.0", "added 12 packages in 2s", "+ dayjs@1.11.13", "hello"];
    expect(lines.map(isInstallLine)).toEqual([true, true, true, true, false]);
    expect(installedPackages(lines)).toEqual(["httpx 0.27.0", "dayjs 1.11.13"]);
  });
});

describe("the duration", () => {
  it("in ms under a second, else in seconds", () => {
    expect(durationWord(820)).toBe("820 ms");
    expect(durationWord(6200)).toBe("6.2 s");
    expect(durationWord(null)).toBeNull();
  });
});

describe("the exit chip on the black block", () => {
  const states = Object.keys(FLOW_STATES) as FlowState[];

  it.each(states)("%s takes a --term-* ink, never a mode token", (state) => {
    const cls = termChipOf(state);
    expect(cls).toMatch(/\btext-term-[a-z]+\b/);
    expect(cls).toMatch(/\bborder-term-[a-z]+\/\d+\b/);
    // A mode token flips with the mode, and the red went dark on black in light mode.
    expect(cls).not.toMatch(/\b(?:text|border)-(?:destructive|success|warning|info|primary|muted-foreground)\b/);
  });

  it("each state takes the terminal ink of its hue in FLOW_STATES", () => {
    const inkOfHue = new Map([["gray", "muted"], ["red", "error"], ["amber", "command"], ["green", "success"], ["blue", "running"]]);
    for (const state of states) {
      expect(termChipOf(state), state).toContain(`text-term-${inkOfHue.get(FLOW_STATES[state].hue)}`);
    }
  });

  it("red and green stay apart, so a failed run never reads as a passed one", () => {
    expect(termChipOf("failed")).toContain("text-term-error");
    expect(termChipOf("ok")).toContain("text-term-success");
    expect(termChipOf("running")).toContain("text-term-running");
  });
});
