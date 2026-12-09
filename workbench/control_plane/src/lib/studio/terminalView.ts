/**
 * The terminal block of a command in the coding trail (STU-CHAT D3 and D4, task 5842).
 *
 * In a Studio build thread, each command shows as one block: `$ <command>`, its output (the last
 * {@link TAIL_LINES} lines, with "Show all"), an exit chip, the duration and Copy. The commands are
 * the check of the screens (the compile), the check of the look (the render check), and each run
 * in the sandbox (`run_command`, a skill script, `compute_run`, a built tool).
 *
 * A sandbox run that installs packages keeps its install lines in view (D4): pip, uv and npm. They
 * come first in a run, so a plain tail of 20 lines hid them.
 *
 * It only re-reads what the step holds. The stream cuts a result at {@link STREAM_CAP} characters
 * (`event_translator.RESULT_CAP`), so "Show all" shows what the stream carried, and a cut says so.
 *
 * Pure of React. Fence: `terminalView.test.ts`.
 */

import type { ToolEvent } from "@/components/MarkdownMessage";
import { parseRunResult, withoutRefMarker } from "@/lib/computeRun";
import { withoutFrame } from "@/lib/readout";
import type { FlowState } from "@/lib/statusAccent";
import { plural, resultObject, resultText, resultWord } from "@/lib/studio/studioSteps";
import { bareToolName, commandOf, describeToolStep, isRunStep, scriptOf, type ToolStep } from "@/lib/toolSteps";

/** The lines a closed block shows: the last ones. */
export const TAIL_LINES = 20;
/** The most install lines that stay in view above the tail. */
export const INSTALL_LINES = 12;
/** The stream keeps this many characters of a result (`event_translator.RESULT_CAP`). */
export const STREAM_CAP = 2000;

export type TermTone = "out" | "err" | "note" | "install";

export interface TermLine {
  text: string;
  tone: TermTone;
}

export interface TerminalView {
  prompt: "$" | ">>>";
  /** The command as it ran. Copy copies it whole. */
  command: string;
  lines: TermLine[];
  /** "openpyxl 3.1.5": each package that the run installed. */
  installed: string[];
  /** The status of the chip: running, ok, failed, or skipped (not checked, or stopped). */
  state: FlowState;
  /** The words of the chip: "exit 0", "2 problems", "Running". */
  word: string;
  durationMs: number | null;
  /** The files that the run saved, by name. */
  files: string[];
  /** True when the stream cut the result, so the block shows only part of it. */
  cut: boolean;
}

/** The tools whose step is a check with a terminal. */
const CHECK_SCREEN = "studio_check_screen";
const CHECK_LOOK = "studio_check_look";

const linesOf = (text: string, tone: TermTone): TermLine[] =>
  text === "" ? [] : text.replace(/\r?\n$/, "").split(/\r?\n/).map((t) => ({ text: t, tone }));

/** The text of the member: no frame line, no `tr_` line. */
const clean = (text: string): string => withoutRefMarker(withoutFrame(text));

// ── Install lines (D4) ─────────────────────────────────────────────────────

/** A line of a package install: pip, uv or npm. */
const INSTALL_LINE = [
  /^Collecting \S/,
  /^\s+Downloading \S/,
  /^\s*Using cached \S/,
  /^Installing collected packages:/,
  /^Successfully installed /,
  /^Requirement already satisfied: /,
  /^Resolved \d+ packages? in /,
  /^(?:Prepared|Installed|Audited) \d+ packages? in /,
  /^ [+~] [A-Za-z0-9._@/-]+==\S+$/,
  /^added \d+ packages?/,
  /^\+ [A-Za-z0-9._@/-]+@\d\S*$/,
];

export function isInstallLine(line: string): boolean {
  return INSTALL_LINE.some((re) => re.test(line));
}

/** "openpyxl 3.1.5" for each package that a line says it installed. */
export function installedPackages(lines: readonly string[]): string[] {
  const out: string[] = [];
  const add = (name: string, version: string) => {
    const item = `${name} ${version}`;
    if (!out.includes(item)) out.push(item);
  };
  for (const line of lines) {
    const pip = /^Successfully installed (.+)$/.exec(line);
    if (pip) {
      for (const part of pip[1].trim().split(/\s+/)) {
        const m = /^(.+?)-(\d[^\s]*)$/.exec(part);
        if (m) add(m[1], m[2]);
      }
      continue;
    }
    const uv = /^ \+ ([A-Za-z0-9._-]+)==(\S+)$/.exec(line);
    if (uv) {
      add(uv[1], uv[2]);
      continue;
    }
    const npm = /^\+ ((?:@[A-Za-z0-9._-]+\/)?[A-Za-z0-9._-]+)@(\d\S*)$/.exec(line);
    if (npm) add(npm[1], npm[2]);
  }
  return out;
}

// ── The shell result of `run_command` and a skill script ───────────────────

/** `run_command — exit 0 in 6.2 s` (`sandbox_tools._format`). */
const SHELL_HEAD = /^[\w .-]+ — (?:exit (-?\d+) in [\d.]+ s|timed out \(exit (-?\d+)\) after [\d.]+ s|(no exit code))$/;
/** `[2 file(s) saved: a.png, b.csv]`. */
const SAVED_LINE = /^\[(\d+) file\(s\) saved: (.*?)( …)?\]$/;

interface ShellOutput {
  exit: number | null;
  timedOut: boolean;
  lines: TermLine[];
  files: string[];
}

/** The parts of a shell result, or null when it has no head line. */
export function parseShellResult(text: string): ShellOutput | null {
  const all = clean(text).replace(/\r?\n$/, "").split(/\r?\n/);
  const head = SHELL_HEAD.exec(all[0] ?? "");
  if (!head) return null;
  const exit = head[1] ?? head[2];
  const lines: TermLine[] = [];
  const files: string[] = [];
  for (const line of all.slice(1)) {
    const saved = SAVED_LINE.exec(line);
    if (saved) {
      files.push(...saved[2].split(", ").filter(Boolean));
      continue;
    }
    if (line === "(no output)") continue;
    // The broker's own note: `[the sandbox stopped the run]`.
    lines.push({ text: line, tone: /^\[.*\]$/.test(line) ? "note" : "out" });
  }
  return { exit: exit === undefined ? null : Number(exit), timedOut: head[2] !== undefined, lines, files };
}

// ── The view of a step ─────────────────────────────────────────────────────

const durationOf = (e: Pick<ToolEvent, "startedAt" | "endedAt">): number | null =>
  e.startedAt !== undefined && e.endedAt !== undefined ? Math.max(0, e.endedAt - e.startedAt) : null;

const exitWord = (code: number | null): string => (code === null ? "no exit code" : `exit ${code}`);

/** Did the stream cut the result? It keeps {@link STREAM_CAP} characters and adds no mark. */
const streamCut = (result: string | undefined): boolean => (result ?? "").length >= STREAM_CAP;

/** The terminal of a check of the screens: `$ check screens`. */
function checkScreenView(event: ToolEvent, step: ToolStep): TerminalView {
  const check = step.check ?? { lines: [], state: "unchecked" as const };
  const base = { prompt: "$" as const, command: "check screens", installed: [], durationMs: durationOf(event), files: [], cut: false };
  if (step.status === "running") return { ...base, lines: [], state: "running", word: "Running" };
  if (step.status === "failed") {
    return { ...base, lines: linesOf(check.lines.join("\n"), "err"), state: "failed", word: "Could not run" };
  }
  if (check.state === "ok") return { ...base, lines: linesOf(check.lines.join("\n"), "out"), state: "ok", word: "Passed" };
  if (check.state === "errors") {
    const problems = check.lines.filter((l) => !/^and \d+ more lines?$/.test(l)).length;
    return {
      ...base,
      lines: check.lines.map((t) => ({ text: t, tone: /^and \d+ more lines?$/.test(t) ? "note" as const : "err" as const })),
      state: "failed",
      word: problems > 0 ? plural(problems, "problem") : "Problems",
    };
  }
  return { ...base, lines: linesOf(check.lines.join("\n"), "note"), state: "skipped", word: "Not checked" };
}

/** The terminal of a check of the look: `$ check look`. */
function checkLookView(event: ToolEvent, step: ToolStep): TerminalView {
  const base = { prompt: "$" as const, command: "check look", installed: [], durationMs: durationOf(event), files: [], cut: false };
  if (step.status === "running") return { ...base, lines: [], state: "running", word: "Running" };
  const look = resultWord(event.result, "look");
  const text = resultText(event.result, "lines");
  const evidence = text ? linesOf(clean(text).trim(), look === "failed" ? "err" : "out") : [];
  if (look === "passed") return { ...base, lines: evidence.length ? evidence : [{ text: "the page passed each check", tone: "out" }], state: "ok", word: "Passed" };
  if (look === "failed") {
    const failed = resultObject(event.result)?.failed;
    const n = Array.isArray(failed) ? failed.length : evidence.length;
    return { ...base, lines: evidence, state: "failed", word: n > 0 ? plural(n, "problem") : "Problems" };
  }
  if (look === "unchecked") {
    const note = resultText(event.result, "note");
    return { ...base, lines: note ? [{ text: note, tone: "note" }] : [], state: "skipped", word: "Not checked" };
  }
  const reason = resultText(event.result, "error") ?? resultText(event.result, "note") ?? clean(event.result ?? "").split(/\r?\n/, 1)[0];
  return { ...base, lines: reason ? [{ text: reason, tone: "err" }] : [], state: "failed", word: "Could not run" };
}

/** The terminal of a run: a Python script, a shell command, a skill script, a built tool. */
function runView(event: ToolEvent, step: ToolStep): TerminalView {
  const python = step.terminal === "python";
  const command = (python || step.terminal ? scriptOf(event.args) : null) ?? commandOf(event.args, event.name);
  const base = {
    prompt: (python ? ">>>" : "$") as "$" | ">>>",
    command,
    durationMs: durationOf(event),
    cut: streamCut(event.result),
  };
  const withInstalls = (lines: TermLine[]) => {
    const marked = lines.map((l) => (l.tone === "out" && isInstallLine(l.text) ? { ...l, tone: "install" as const } : l));
    return { lines: marked, installed: installedPackages(lines.map((l) => l.text)) };
  };

  if (step.status === "running") {
    // Partial output streams only from a runtime that sends it (`tool_partial`). Mira's tools send none yet.
    const partial = event.result ? linesOf(clean(event.result), "out") : [];
    return { ...base, ...withInstalls(partial), state: "running", word: "Running", files: [] };
  }

  if (python || bareToolName(event.name) === "compute_run") {
    const view = parseRunResult(event.result);
    if (view?.kind === "refused") {
      return { ...base, lines: linesOf(view.text, "err"), installed: [], state: "failed", word: "Refused", files: [] };
    }
    if (view?.kind === "output") {
      const { out } = view;
      const lines = [...linesOf(out.stdout, "out"), ...linesOf(out.stderr, "err"), ...out.notes.map((n) => ({ text: n, tone: "note" as const }))];
      const failed = step.status === "failed" || out.timedOut || out.notes.length > 0 || (out.exitCode !== null && out.exitCode !== 0);
      return {
        ...base,
        ...withInstalls(lines),
        state: failed ? "failed" : "ok",
        word: out.timedOut ? "Timed out" : exitWord(out.exitCode),
        files: out.files.map((f) => f.name),
        cut: base.cut || out.truncated,
      };
    }
    const text = view?.kind === "text" ? view.text : "";
    return { ...base, ...withInstalls(linesOf(clean(text), "out")), state: step.status === "failed" ? "failed" : "ok", word: step.status === "failed" ? "Failed" : "Done", files: [] };
  }

  const shell = event.result ? parseShellResult(event.result) : null;
  if (shell) {
    const failed = shell.timedOut || (shell.exit !== null && shell.exit !== 0) || step.status === "failed";
    return {
      ...base,
      ...withInstalls(shell.lines),
      state: failed ? "failed" : "ok",
      word: shell.timedOut ? "Timed out" : exitWord(shell.exit),
      files: shell.files,
    };
  }
  const text = clean(event.result ?? "");
  const lines = linesOf(text, step.status === "failed" ? "err" : "out");
  return { ...base, ...withInstalls(lines), state: step.status === "failed" ? "failed" : "ok", word: step.status === "failed" ? "Failed" : "Done", files: [] };
}

/**
 * The terminal block of a step, or null when the step is no command. Pass the step from
 * `describeToolStep` when the caller has it.
 */
export function terminalOf(event: ToolEvent, step: ToolStep = describeToolStep(event)): TerminalView | null {
  const name = bareToolName(event.name);
  if (name === CHECK_SCREEN && step.check) return checkScreenView(event, step);
  if (name === CHECK_LOOK) return checkLookView(event, step);
  if (isRunStep(event.name) || step.terminal) return runView(event, step);
  return null;
}

/**
 * What a closed block shows: the install lines that the tail would hide (D4), the count of the
 * lines between, and the last {@link TAIL_LINES} lines.
 */
export function tailOf(lines: readonly TermLine[], n = TAIL_LINES): { head: TermLine[]; hidden: number; tail: TermLine[] } {
  if (lines.length <= n) return { head: [], hidden: 0, tail: [...lines] };
  const start = lines.length - n;
  const head = lines.slice(0, start).filter((l) => l.tone === "install").slice(0, INSTALL_LINES);
  return { head, hidden: start - head.length, tail: lines.slice(start) };
}

/**
 * A flow state (`statusAccent.FLOW_STATES`, the one vocabulary of a run) as ink of the black block.
 * The block is black in both modes, so a mode token such as `text-destructive` goes dark on it in
 * light mode. Each state takes the `--term-*` ink of its hue, and `contrast.test.ts` measures each
 * ink on `--term-bg`. `terminalView.test.ts` holds each state to the hue of `FLOW_STATES`.
 *
 * ⚠️ It lives here and not in `statusAccent.ts`: the Studio kit reads that file, and the frame
 * stylesheet of a screen may hold no `--term-*` utility (`frameRuntime.test.ts`). It is keyed by the
 * state and never by a colour name, so it is no second palette (`sharedTaskUi.test.ts`).
 */
const TERM_INK: Record<FlowState, string> = {
  idle: "border-term-muted/40 text-term-muted",
  queued: "border-term-muted/40 text-term-muted",
  running: "border-term-running/50 text-term-running",
  ok: "border-term-success/50 text-term-success",
  failed: "border-term-error/50 text-term-error",
  skipped: "border-term-muted/40 text-term-muted",
  waiting: "border-term-command/50 text-term-command",
};

/** The exit chip of a terminal block: its border and its ink, for a flow state. */
export function termChipOf(state: FlowState): string {
  return TERM_INK[state];
}

/** The text that Copy puts on the clipboard: the command, then each line of output. */
export function copyText(view: TerminalView): string {
  const command = view.prompt === ">>>" ? view.command : `$ ${view.command}`;
  return [command, ...view.lines.map((l) => l.text)].join("\n");
}

/** "1.4 s", or "820 ms" under a second. */
export function durationWord(ms: number | null): string | null {
  if (ms === null) return null;
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}
