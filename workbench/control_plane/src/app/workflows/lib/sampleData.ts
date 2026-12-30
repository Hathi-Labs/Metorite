/**
 * The sample data of a step for a safe test (FO-61b,
 * `project-docs/specs/workflows_app.md` §16.5).
 *
 * The draft graph holds it in `data.pin`, never inside `config`. The key decides
 * and never the value: `null`, `0`, `false` and `""` are sample data too.
 *
 * On the canvas a step holds the TEXT of the box, `sampleText`, and no second
 * copy. So a text that is not JSON stays in the box when the member opens
 * another step, and a save reads the same text that the member sees.
 * Fence: `sampleData.test.ts`.
 */
import type { NodeType, WorkflowNodeData } from "./types";

/** `graph.MAX_PIN_BYTES` in the gateway, which refuses a larger one too. */
export const MAX_SAMPLE_BYTES = 64 * 1024;
/** `graph.MAX_PIN_DEPTH` in the gateway. */
export const MAX_SAMPLE_LEVELS = 40;

/** The part of a step on the canvas that this file reads. */
type CanvasStep = { id: string; data: Record<string, unknown> };

/** How many characters longer Python writes a number: `1e-07` for `1e-7`, and `1e-05` for `0.00001`. */
function extraInPython(n: number): number {
  if (n === 0 || Math.abs(n) >= 1e-4) return 0;
  return n.toExponential().replace(/e-(\d)$/, "e-0$1").length - String(n).length;
}

/**
 * What the gateway refuses in a value (`_pin_value_problem` in `engine/graph.py`),
 * with the same levels and the same count of bytes. The walk uses no recursion.
 */
function valueProblem(value: unknown): string | null {
  const stack: [unknown, number][] = [[value, 1]];
  let extra = 0;
  for (let top = stack.pop(); top; top = stack.pop()) {
    const [part, level] = top;
    if (level > MAX_SAMPLE_LEVELS) return `This has more than ${MAX_SAMPLE_LEVELS} levels`;
    if (typeof part === "number") {
      // JavaScript rounds such a number, and it reads 1e999 as Infinity.
      if (!Number.isFinite(part) || (Number.isInteger(part) && !Number.isSafeInteger(part))) {
        return "This has a number that is too long to stay exact. Put that number in quotes";
      }
      extra += extraInPython(part);
    } else if (typeof part === "string") {
      if (/[\0\u{D800}-\u{DFFF}]/u.test(part)) return "This has a character that cannot be saved";
    } else if (part !== null && typeof part === "object") {
      const inside = Array.isArray(part) ? part : Object.entries(part).flat();
      for (const each of inside) stack.push([each, level + 1]);
    }
  }
  return new TextEncoder().encode(JSON.stringify(value)).length + extra > MAX_SAMPLE_BYTES ? "This is larger than 64 KiB. Make it shorter" : null;
}

/** The value of the box, or what is wrong with it. No value and no problem: the box is empty. */
export function readSample(text: unknown): { value?: unknown; problem: string | null } {
  if (typeof text !== "string" || text.trim() === "") return { problem: null };
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return {
      problem: "This is not complete JSON, so it is not saved. Check the quotes, the commas and the brackets, or press Clear.",
    };
  }
  const wrong = valueProblem(value);
  return wrong ? { problem: `${wrong}, or press Clear. It is not saved.` } : { value, problem: null };
}

/** The text of the box for a stored step. */
export function sampleTextOf(data: WorkflowNodeData | undefined): string {
  return data?.pin === undefined ? "" : JSON.stringify(data.pin, null, 2);
}

/** The part of the stored `data` that holds the sample data. Nothing for an empty box. */
export function pinOf(text: unknown): { pin?: unknown } {
  const { value } = readSample(text);
  return value === undefined ? {} : { pin: value };
}

/** The words that stop a save, or null. They name the step. */
export function sampleSaveProblem(steps: CanvasStep[]): string | null {
  const bad = steps.find((s) => readSample(s.data.sampleText).problem);
  return bad
    ? `Nothing is saved. The sample data of the step "${String(bad.data.label ?? bad.id)}" needs a change. Open the step to correct it or to clear it.`
    : null;
}

/**
 * The steps of a Copilot answer with the boxes of the canvas. The server puts
 * back the SAVED sample data, and the canvas can hold a later text. So the
 * canvas wins for each step that keeps its id and its type. An undo passes the
 * steps of before the answer too, and the last entry of a step wins.
 */
export function keepSampleText<T extends CanvasStep>(next: T[], canvas: CanvasStep[]): T[] {
  const now = new Map(canvas.map((s) => [`${s.data.nodeType}:${s.id}`, s.data.sampleText]));
  return next.map((s) => {
    const key = `${s.data.nodeType}:${s.id}`;
    return now.has(key) ? { ...s, data: { ...s.data, sampleText: now.get(key) } } : s;
  });
}

/** One short example for a step type. The AI step gives `result`. */
export function sampleExample(type: NodeType): string {
  if (type === "agent") return '{"result": "A new patient"}';
  if (type === "approval") return '{"approved": true}';
  return '{"name": "Asha"}';
}

