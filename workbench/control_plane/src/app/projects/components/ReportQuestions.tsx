"use client";

/**
 * "What do you want to know?", the first step of a new report (WS-39 EM-13c,
 * `projects_reports.md` §6.11).
 *
 * Each row is a template of the server (`GET /projects/reports/templates`), with
 * its own question. This file holds no copy of the catalogue. A question that
 * cannot be asked yet is not here: the gallery shows it under "Coming later".
 */
import type { ReportTemplate } from "../lib/api";

export function ReportQuestions({
  questions,
  value,
  onChoose,
}: {
  questions: readonly ReportTemplate[];
  /** The key of the chosen template, or `null`. */
  value: string | null;
  onChoose: (template: ReportTemplate) => void;
}) {
  return (
    <div role="radiogroup" aria-label="What do you want to know?" className="space-y-1">
      {questions.map((t) => {
        const on = t.key === value;
        return (
          <button
            key={t.key}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => onChoose(t)}
            className={`cc-link tech-transition flex w-full min-w-0 items-start gap-2 rounded-md px-2 py-1.5 text-left ${
              on ? "bg-primary/10" : "hover:bg-muted"
            }`}
          >
            <span
              aria-hidden
              className={`mt-1 size-3 shrink-0 rounded-full border ${
                on ? "border-primary bg-primary" : "border-muted-foreground"
              }`}
            />
            <span className="min-w-0 flex-1">
              <span className="block text-sm break-words text-foreground">{t.question}</span>
              <span className="block text-xs break-words text-muted-foreground">{t.name}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
