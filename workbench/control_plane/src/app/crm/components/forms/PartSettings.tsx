"use client";

/**
 * The left side of Design with the steps on (CRM-M10 WF-3b, task 6090): the list of the questions, or the
 * settings of the one part that the member picked on the page or in this list. The keyboard cannot pick in
 * the frame, so the list is the way there for it. Escape shows the list again.
 */

import { useEffect, useRef } from "react";

import Button from "@/components/ui/Button";
import { TYPE_LABELS } from "../../lib/forms/editorState";
import { ruleWords } from "../../lib/forms/kit";
import type { PagePick } from "../../lib/forms/pagePick";
import type { FormField } from "../../lib/forms/types";

export const ALL_PARTS = "All settings";
export const QUESTIONS_NOTE = "What the visitor fills in. Click one to change it.";

/** The words over the settings of a part. */
export function pickTitle(pick: PagePick, fields: readonly FormField[]): string {
  if (pick.kind === "question") return `Question ${fields.findIndex((f) => f.key === pick.key) + 1} of ${fields.length}`;
  return { words: "The words of the page", look: "The look", page: "The parts of the page", consent: "Consent and limits" }[pick.kind];
}

/** The control that takes the focus after a pick. Null: the title does. */
export function focusOf(pick: PagePick): string | null {
  if (pick.kind === "question") return "label";
  return pick.kind === "words" ? pick.part : null;
}

export default function PartSettings({ pick, title, onBack, children }: { pick: PagePick; title: string; onBack: () => void; children: React.ReactNode }) {
  const root = useRef<HTMLElement>(null);
  // Each pick is a new object, so a second click on the same part moves the focus again.
  useEffect(() => {
    const want = focusOf(pick);
    // On a touch screen the focus of a box raises the keyboard over the settings. The title takes it there.
    const touch = window.matchMedia?.("(pointer: coarse)").matches;
    const box = want && !touch ? root.current?.querySelector<HTMLElement>(`[data-pick-focus="${want}"]`) : null;
    (box ?? root.current?.querySelector<HTMLElement>("[data-pick-title]"))?.focus();
  }, [pick]);
  return (
    <section ref={root} aria-label={title} className="space-y-3" data-forms-pick={pick.kind}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Button variant="secondary" size="sm" icon="ArrowLeft" title="Escape does this too" onClick={onBack}>
          {ALL_PARTS}
        </Button>
        <h3 tabIndex={-1} data-pick-title="" className="min-w-0 text-sm font-semibold text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring">{title}</h3>
      </div>
      {children}
    </section>
  );
}

/** The questions in the order of the page, one short row for each. */
export function QuestionList({
  fields,
  issuesOf,
  onPick,
  onMove,
  onRemove,
}: {
  fields: readonly FormField[];
  issuesOf: (key: string) => string[];
  onPick: (key: string) => void;
  onMove: (key: string, dir: -1 | 1) => void;
  onRemove: (key: string) => void;
}) {
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-background" aria-label="The questions, in order">
      {fields.map((f, i) => {
        const name = f.label.trim() || `Question ${i + 1}`;
        const issues = issuesOf(f.key);
        return (
          <li key={f.key} data-forms-question={f.key} className="py-1 pr-2 pl-1">
            <div className="flex items-center gap-1">
              <Button
                variant="ghost"
                size="none"
                radius="keep"
                layout="flex min-w-0 flex-1 flex-col items-start text-left"
                className="rounded-md px-2 py-1.5"
                onClick={() => onPick(f.key)}
              >
                <span className="max-w-full break-words text-sm font-medium text-foreground">{name}</span>
                <span className="text-xs text-muted-foreground">
                  {TYPE_LABELS[f.type]}
                  {f.required ? " · Required" : ""}
                </span>
                {f.show_if ? <span className="max-w-full break-words text-xs text-muted-foreground">{ruleWords(f, fields)}</span> : null}
              </Button>
              <Button variant="ghost" size="icon-sm" icon="ArrowUp" aria-label={`Move ${name} up`} disabled={i === 0} onClick={() => onMove(f.key, -1)} />
              <Button variant="ghost" size="icon-sm" icon="ArrowDown" aria-label={`Move ${name} down`} disabled={i === fields.length - 1} onClick={() => onMove(f.key, 1)} />
              <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove ${name}`} onClick={() => onRemove(f.key)} />
            </div>
            {issues.map((m) => (
              <p key={m} className="px-2 pb-1 text-xs text-destructive" role="alert">{m}</p>
            ))}
          </li>
        );
      })}
    </ul>
  );
}
