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

/** The part of a step on the canvas that this file reads. */
type CanvasStep = { id: string; data: Record<string, unknown> };

/** The value of the box, or what is wrong with it. No value and no problem: the box is empty. */
export function readSample(text: unknown): { value?: unknown; problem: string | null } {
  if (typeof text !== "string" || text.trim() === "") return { problem: null };
  let value: unknown;
  try {
    value = JSON.parse(text, (_key, part) => {
      // A number such as 1e999 reads as Infinity, and a save would write null.
      if (typeof part === "number" && !Number.isFinite(part)) throw new Error("too large");
      return part;
    });
  } catch {
    return {
      problem: "This is not complete JSON, so it is not saved. Check the quotes, the commas and the brackets, or press Clear.",
    };
  }
  if (new TextEncoder().encode(JSON.stringify(value)).length > MAX_SAMPLE_BYTES) {
    return { problem: "This is larger than 64 KiB, so it is not saved. Make it shorter, or press Clear." };
  }
  return { value, problem: null };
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
 * canvas wins for each step that keeps its id and its type.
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

