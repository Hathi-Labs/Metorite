"use client";

/**
 * "What do you want to know?", the first step of a new report (WS-39 EM-13c,
 * `projects_reports.md` §6.11).
 *
 * Each row is a template of the server (`GET /projects/reports/templates`), with
 * its own question. This file holds no copy of the catalogue. A question that
 * cannot be asked yet is not here: the gallery shows it under "Coming later".
 */
import { radioKeyTarget } from "@/components/onboarding/ModeQuestion";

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
  // One tab stop: the checked row, or the first row before a choice. The arrow
  // keys move ONLY the focus, and Space or Enter chooses. A choice can drop the
  // project or the person, so a row on the way must not choose.
  const stop = Math.max(0, questions.findIndex((t) => t.key === value));
  const onKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    const to = radioKeyTarget(e.key, index, questions.length);
    if (to === null) return;
    e.preventDefault();
    e.currentTarget.parentElement?.querySelectorAll<HTMLElement>('[role="radio"]')[to]?.focus();
  };
  return (
    <div role="radiogroup" aria-label="What do you want to know?" className="space-y-1">
      {questions.map((t, i) => {
        const on = t.key === value;
        return (
          <button
            key={t.key}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={i === stop ? 0 : -1}
            // A second click must not take back the changes of the member.
            onClick={() => (on ? undefined : onChoose(t))}
            onKeyDown={(e) => onKeyDown(e, i)}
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
