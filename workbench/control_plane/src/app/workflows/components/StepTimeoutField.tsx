"use client";

/**
 * The time limit of one step (FO-W3, `project-docs/specs/workflows_app.md`
 * §16.4). The gateway serves the ceiling of each step type in
 * `catalog.step_timeouts`, so this file holds no copy of the numbers. A type
 * with no ceiling there takes no limit, and then nothing shows.
 *
 * An empty field removes the setting, and the step uses the ceiling. The
 * gateway refuses a wrong value at publish. The words here only say it sooner.
 */

export const STEP_TIMEOUT_KEY = "timeout_seconds";

/** What is wrong with a stored limit, or null. */
export function stepTimeoutProblem(value: unknown, max: number): string | null {
  if (value === undefined || value === null) return null;
  if (typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= max) {
    return null;
  }
  return `Use a whole number from 1 to ${max}.`;
}

/** The value to store for the text of the field. Empty removes the setting. */
export function stepTimeoutValue(raw: string): number | string | undefined {
  const text = raw.trim();
  if (text === "") return undefined;
  const n = Number(text);
  return Number.isFinite(n) ? n : text;
}

export default function StepTimeoutField({
  value,
  max,
  onChange,
}: {
  value: unknown;
  max: number | undefined;
  onChange: (v: number | string | undefined) => void;
}) {
  if (!max) return null;
  const problem = stepTimeoutProblem(value, max);
  return (
    <label className="block">
      <span className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">
        Stop this step after (seconds)
      </span>
      <input
        type="number"
        min={1}
        max={max}
        step={1}
        value={value === undefined || value === null ? "" : String(value)}
        onChange={(e) => onChange(stepTimeoutValue(e.target.value))}
        placeholder={String(max)}
        aria-invalid={problem !== null}
        aria-describedby="step-timeout-help"
        className="mt-1 w-full rounded-lg border border-input bg-background px-2.5 py-1.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
      />
      <span
        id="step-timeout-help"
        className={`mt-1 block text-[10px] ${problem ? "text-destructive" : "text-muted-foreground"}`}
      >
        {problem ??
          `The run fails when the step takes longer. Leave it empty for the limit of ${max} seconds.`}
      </span>
    </label>
  );
}
