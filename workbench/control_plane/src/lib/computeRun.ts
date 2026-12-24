/**
 * The mini terminal of a code run (SBX-UX1, task 5509).
 *
 * `compute_run` returns a JSON object: `ok`, `exit_code`, `timed_out`,
 * `stdout`, `stderr`, `truncated` and `files`. Each stream sits in an
 * untrusted frame. A refusal returns one fixed text, and not an object.
 * This module turns either into the lines that the step draws. It is pure,
 * so a test reaches each rule without a DOM.
 *
 * The fixed texts below copy `packages/acb_skills/acb_skills/compute_run.py`
 * and `sandbox_meter.py`. The server owns the words. Fence: `computeRun.test.ts`.
 */

import { withoutFrame } from "@/lib/readout";

/** The tools whose step draws as a terminal when they hold code or output. */
const TERMINAL_TOOLS = /^(build_tool|run_tool|code_task)$/;

/** The line the server adds for the model: `[tr_0123abcd usable as input of compute_run]`. */
const REF_MARKER = /^\s*\[tr_[0-9a-f]{8}[^\]\n]*usable as input of compute_run\]\s*$/;

/** A line that is only a `tr_` ref in brackets. The member never sees it. */
const REF_LINE = /^\s*\[tr_[0-9a-f]{8}\b[^\]\n]*\]\s*$/;

export type RefusalKind =
  | "busy"
  | "daily_limit"
  | "daily_unknown"
  | "not_priced"
  | "meter_off"
  | "no_credits"
  | "queue"
  | "no_member"
  | "run_limit"
  | "not_started"
  | "lost"
  | "failed";

/** The fixed refusals, matched by their start. */
const REFUSALS: ReadonlyArray<{ start: string; kind: RefusalKind }> = [
  { start: "compute_run: other runs hold the sandbox now", kind: "busy" },
  { start: "compute_run: the daily limit of runs is reached", kind: "daily_limit" },
  { start: "compute_run: the daily count is not available now", kind: "daily_unknown" },
  { start: "The sandbox is not priced yet", kind: "not_priced" },
  // The meter off (`meter_off`) and each meter refusal with no named cause
  // share this start (`sandbox_meter.UNAVAILABLE_TEXT` and `BLOCKED_TEXT`).
  { start: "The sandbox could not check credits", kind: "meter_off" },
  { start: "The sandbox runs only for a signed-in member", kind: "no_member" },
  { start: "This run reached its AI credit limit", kind: "run_limit" },
  { start: "The sandbox did not start. Your organization has no AI credits", kind: "no_credits" },
  { start: "The sandbox did not start in time", kind: "queue" },
  { start: "compute_run: the sandbox could not start the run", kind: "not_started" },
  { start: "compute_run: the sandbox gave no answer", kind: "lost" },
  { start: "compute_run: the run failed", kind: "failed" },
];

/** The time limit of one run, in seconds (`compute_run.MAX_TIMEOUT_S`). */
export const RUN_TIME_LIMIT_S = 60;
/** The memory limit of the container (`compute_run.STOPPED`). */
export const RUN_MEMORY_LIMIT = "1 GB";

/** The fixed line of a run that hit the time limit. */
export const TIMEOUT_TEXT = `The run took too long and stopped. A run may last ${RUN_TIME_LIMIT_S} s at most.`;
/** The fixed line of a run that the kernel stopped at the memory limit. */
export const MEMORY_TEXT = `The run was stopped before it ended. It probably used more than the ${RUN_MEMORY_LIMIT} memory limit. Read less data, or fewer columns.`;

/** The server's own memory note, inside stderr. */
const STOPPED_NOTE = /\[compute_run: the run was stopped before it ended[^\]]*\]/;

/** The text with each `tr_` marker line removed. The server strips it too. */
export function withoutRefMarker(text: string): string {
  if (!text) return "";
  return text
    .split(/\r?\n/)
    .filter((line) => !REF_MARKER.test(line) && !REF_LINE.test(line))
    .join("\n")
    .replace(/\s+$/, "");
}

export interface RunFile {
  name: string;
  size: number;
}

export interface RunOutput {
  stdout: string;
  stderr: string;
  exitCode: number | null;
  timedOut: boolean;
  truncated: boolean;
  files: RunFile[];
  /** The fixed notes under the output: time limit, memory limit. */
  notes: string[];
}

export type RunView =
  | { kind: "output"; out: RunOutput }
  | { kind: "refused"; refusal: RefusalKind; text: string }
  | { kind: "text"; text: string };

function asRecord(v: unknown): Record<string, unknown> | null {
  return typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function streamText(v: unknown): string {
  return typeof v === "string" ? withoutRefMarker(withoutFrame(v)).replace(/^\n+/, "") : "";
}

function filesOf(v: unknown): RunFile[] {
  if (!Array.isArray(v)) return [];
  const out: RunFile[] = [];
  for (const item of v) {
    const f = asRecord(item);
    if (!f || typeof f.name !== "string" || !f.name) continue;
    // No path: `saved_as` is the last segment only, and `write_artifact` may
    // put the file in the chat's own folder. The step draws a plain chip.
    out.push({ name: f.name, size: typeof f.size === "number" ? f.size : 0 });
  }
  return out;
}

/** The refusal that a result text is, or null. */
export function refusalOf(result: string | undefined): { refusal: RefusalKind; text: string } | null {
  const text = withoutRefMarker(withoutFrame(result ?? "")).trim();
  if (!text) return null;
  const hit = REFUSALS.find((r) => text.startsWith(r.start));
  return hit ? { refusal: hit.kind, text } : null;
}

/**
 * The view of a run result. A refusal gives its fixed text. A JSON object
 * gives the streams, the exit code and the files. Any other text shows as it
 * is, with the frame and the `tr_` line taken out.
 */
export function parseRunResult(result: string | undefined): RunView | null {
  if (!result || !result.trim()) return null;
  const clean = withoutRefMarker(result);
  const refused = refusalOf(clean);
  if (refused) return { kind: "refused", ...refused };
  const trimmed = clean.trim();
  if (trimmed.startsWith("{")) {
    try {
      const obj = asRecord(JSON.parse(trimmed));
      if (obj && ("stdout" in obj || "stderr" in obj || "exit_code" in obj)) {
        const timedOut = obj.timed_out === true;
        let stderr = streamText(obj.stderr);
        const notes: string[] = [];
        const stopped = STOPPED_NOTE.exec(stderr);
        if (stopped) {
          stderr = stderr.replace(stopped[0], "").trim();
          notes.push(MEMORY_TEXT);
        }
        if (timedOut) notes.push(TIMEOUT_TEXT);
        return {
          kind: "output",
          out: {
            stdout: streamText(obj.stdout),
            stderr,
            exitCode: typeof obj.exit_code === "number" ? obj.exit_code : null,
            timedOut,
            truncated: obj.truncated === true,
            files: filesOf(obj.files),
            notes,
          },
        };
      }
    } catch {
      // Not JSON: show the text.
    }
  }
  return { kind: "text", text: withoutFrame(clean) };
}

/** Is a run failed? A refusal, a time-out, a stop or a non-zero exit. */
export function runFailed(view: RunView | null): boolean {
  if (!view) return false;
  if (view.kind === "refused") return true;
  if (view.kind === "text") return false;
  const { exitCode, timedOut, notes } = view.out;
  return timedOut || notes.length > 0 || (exitCode !== null && exitCode !== 0);
}

/** Is this tool a code run that draws as a mini terminal? */
export function isComputeRunTool(bare: string): boolean {
  return bare === "compute_run";
}

/** A tool that draws the same terminal when its call holds code or output. */
export function isTerminalCodeTool(bare: string): boolean {
  return TERMINAL_TOOLS.test(bare);
}

/** The whole seconds a running step has run, never negative. */
export function elapsedSeconds(startedAt: number | undefined, now: number): number {
  if (!startedAt) return 0;
  return Math.max(0, Math.floor((now - startedAt) / 1000));
}

/** The live line of a running step: "Running a Python script… 12 s". */
export function runningLine(startedAt: number | undefined, now: number, what = "a Python script"): string {
  return `Running ${what}… ${elapsedSeconds(startedAt, now)} s`;
}

/** Python words that the script view marks. */
export const PYTHON_KEYWORDS: ReadonlySet<string> = new Set([
  "import", "from", "as", "def", "class", "return", "if", "elif", "else", "for", "while",
  "in", "not", "and", "or", "is", "with", "try", "except", "finally", "raise", "lambda",
  "yield", "pass", "break", "continue", "None", "True", "False", "print", "open",
]);

export interface PyToken {
  text: string;
  cls: "comment" | "string" | "keyword" | "number" | "plain";
}

/** Split one line of Python into marked tokens. It keeps every character. */
export function tokenizePython(line: string): PyToken[] {
  const out: PyToken[] = [];
  const re = /(#.*$)|("(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z_0-9]*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line)) !== null) {
    if (m.index > last) out.push({ text: line.slice(last, m.index), cls: "plain" });
    if (m[1]) out.push({ text: m[1], cls: "comment" });
    else if (m[2]) out.push({ text: m[2], cls: "string" });
    else if (m[3]) out.push({ text: m[3], cls: "number" });
    else out.push({ text: m[4], cls: PYTHON_KEYWORDS.has(m[4]) ? "keyword" : "plain" });
    last = m.index + m[0].length;
  }
  if (last < line.length) out.push({ text: line.slice(last), cls: "plain" });
  return out;
}
