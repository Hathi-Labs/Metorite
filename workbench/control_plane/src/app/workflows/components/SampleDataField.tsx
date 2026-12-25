"use client";

/**
 * The sample data of one step (FO-61b, `project-docs/specs/workflows_app.md`
 * §16.5). The gateway serves the step types that take it in
 * `catalog.sample_data_types`, so this file holds no copy of the list. The box
 * keeps each text as the member typed it. `readSample` says what is wrong with
 * it, and the page saves nothing while a box holds a wrong text.
 */

import Button from "@/components/ui/Button";
import { readSample, sampleExample } from "../lib/sampleData";
import type { NodeType } from "../lib/types";

export default function SampleDataField({
  type,
  text,
  offered,
  onChange,
}: {
  type: NodeType;
  text: string;
  /** False for a step that runs in a safe test: it makes its own data. */
  offered: boolean;
  onChange: (text: string) => void;
}) {
  if (!offered) return null;
  const { problem } = readSample(text);
  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <label
          htmlFor="step-sample-data"
          className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide"
        >
          Sample data for a safe test
        </label>
        {text !== "" && (
          <Button variant="ghost" size="none" radius="keep" layout="" onClick={() => onChange("")} aria-label="Clear the sample data" className="rounded-md px-1.5 py-1 text-[10px]">
            Clear
          </Button>
        )}
      </div>
      <textarea
        id="step-sample-data"
        value={text}
        onChange={(e) => onChange(e.target.value)}
        rows={4}
        spellCheck={false}
        placeholder={sampleExample(type)}
        aria-invalid={problem !== null}
        aria-describedby="step-sample-data-help"
        className="mt-1 w-full rounded-lg border border-input bg-background px-2.5 py-1.5 font-mono text-[11px] text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
      />
      <span
        id="step-sample-data-help"
        className={`mt-1 block text-[10px] ${problem ? "text-destructive" : "text-muted-foreground"}`}
      >
        {problem ??
          `A safe test does not run this step. It gives this data to the next step in its place. A real run ignores it. Write it as JSON, such as ${sampleExample(type)}.`}
      </span>
    </div>
  );
}
