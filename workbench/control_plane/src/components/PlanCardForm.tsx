"use client";

/**
 * PlanCardForm — the edit form of a plan card (WS-39 EM-5,
 * `project_management_app.md` §13.10.7 rule 4).
 *
 * It draws inside `ConfirmationCard`, in the place of the rows that it edits, and
 * folds by milestone. `lib/planEditCard.ts` owns every rule and builds the answer.
 * This file draws, and holds no rule.
 *
 * - The project that the press writes to is the first line.
 * - Work that exists shows as text with "already here". It can leave the plan, and
 *   nothing on the card changes it.
 * - The owner, the dates and the whole description of a task show under its title,
 *   read-only. A long description folds, and "Show all" opens it.
 * - Enter in a task adds the next row. It never presses the card.
 * - After a remove, the focus goes to the row that took its place, else to the row
 *   before it, else to the add button. It never falls to the page.
 *
 * Fences: `src/lib/planEditCard.test.ts` and `src/components/planCardForm.test.ts`.
 */

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import ShowMore from "@/components/ui/ShowMore";
import {
  DATE_MAX,
  DATE_MIN,
  MAX_CHECKS,
  planFacts,
  samePlan,
  type PlanEditForm,
  type PlanEdits,
  type PlanMilestoneEdit,
  type PlanTaskEdit,
} from "@/lib/planEditCard";

/**
 * The edits of the card. A change of tab unmounts the form, so `onEdits` keeps
 * them for the next mount (`saved`). With no form, the hook holds nothing.
 */
export function usePlanCardEdits(
  form: PlanEditForm | undefined,
  saved: PlanEdits | undefined,
  onEdits?: (edits: PlanEdits) => void,
) {
  const [edits, setEdits] = useState<PlanEdits | null>(() => (form ? (saved ?? form.values) : null));
  const change = (next: PlanEdits) => {
    setEdits(next);
    onEdits?.(next);
  };
  return { edits, change };
}

/** The fold of a description, in px: about five lines. */
const DESCRIPTION_CAP = 88;
const LABEL = "text-[11px] font-medium text-muted-foreground";

/**
 * The control under the focus leaves with its row. *targets* finds the controls
 * that can take the focus after the draw. The returned function names the index
 * that leaves.
 */
function useFocusAfterRemove(targets: () => (HTMLElement | null)[]) {
  const gone = useRef<number | null>(null);
  // A layout effect, because it runs with its own draw. A late effect of the
  // draw BEFORE the remove can see `gone`, and focus the row that then leaves.
  useLayoutEffect(() => {
    if (gone.current === null) return;
    const list = targets();
    list[Math.min(gone.current, list.length - 1)]?.focus();
    gone.current = null;
  });
  return (index: number) => { gone.current = index; };
}

interface ListProps {
  label: string;
  /** What one row is, for the names of its controls: "Task", "Check". */
  noun: string;
  add: string;
  rows: { text: string; fixed?: boolean; facts?: string; description?: string }[];
  onText: (index: number, text: string) => void;
  onRemove: (index: number) => void;
  onAdd: () => void;
  disabled: boolean;
  full?: boolean;
}

/** A list of one-line rows: change, remove, add. */
function RowList({ label, noun, add, rows, onText, onRemove, onAdd, disabled, full = false }: ListProps) {
  const id = useId();
  const box = useRef<HTMLUListElement>(null);
  const grew = useRef(false);
  // A row that the member added takes the focus. The first draw moves none.
  useEffect(() => {
    if (!grew.current) return;
    grew.current = false;
    box.current?.querySelector<HTMLInputElement>("li:last-child input")?.focus();
  }, [rows.length]);
  const more = () => { grew.current = true; onAdd(); };
  const group = useRef<HTMLDivElement>(null);
  const focusAfterRemove = useFocusAfterRemove(() => {
    const found = (what: string) => Array.from(group.current?.querySelectorAll<HTMLElement>(what) ?? []);
    const rowButtons = found("[data-plan-remove]");
    return rowButtons.length ? rowButtons : found(":scope > button");
  });
  return (
    <div ref={group} className="space-y-1" role="group" aria-labelledby={id}>
      <span id={id} className={LABEL}>{label}</span>
      <ul ref={box} className="space-y-1">
        {rows.map((row, i) => (
          <li key={i} className="flex min-w-0 items-start gap-1.5">
            <div className="min-w-0 flex-1">
              {row.fixed ? (
                <p className="break-words py-1.5 text-xs text-foreground">{row.text}</p>
              ) : (
                <Input
                  inputSize="lg"
                  value={row.text}
                  aria-label={`${noun} ${i + 1}`}
                  onChange={(e) => onText(i, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
                    e.preventDefault();
                    if (row.text.trim() && !full) more();
                  }}
                  disabled={disabled}
                  className="w-full"
                />
              )}
              {row.facts && (
                <p className="mt-0.5 break-words text-[11px] text-muted-foreground" data-plan-facts="">{row.facts}</p>
              )}
              {row.description && (
                <ShowMore cap={DESCRIPTION_CAP}>
                  <p className="mt-0.5 whitespace-pre-wrap break-words text-[11px] text-muted-foreground" data-plan-description="">{row.description}</p>
                </ShowMore>
              )}
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              icon="X"
              aria-label={`Remove ${noun.toLowerCase()} ${i + 1}`}
              onClick={() => { focusAfterRemove(i); onRemove(i); }}
              data-plan-remove=""
              disabled={disabled}
            />
          </li>
        ))}
      </ul>
      {!full && (
        <Button variant="text" size="sm" onClick={more} disabled={disabled}>{add}</Button>
      )}
    </div>
  );
}

export interface PlanCardFormProps {
  form: PlanEditForm;
  edits: PlanEdits;
  onChange: (next: PlanEdits) => void;
  disabled?: boolean;
}

const without = <T,>(rows: T[], index: number): T[] => rows.filter((_, i) => i !== index);
const put = <T,>(rows: T[], index: number, row: T): T[] => rows.map((r, i) => (i === index ? row : r));

export default function PlanCardForm({ form, edits, onChange, disabled = false }: PlanCardFormProps) {
  const id = useId();
  const setMilestone = (index: number, next: Partial<PlanMilestoneEdit>) =>
    onChange({ ...edits, milestones: put(edits.milestones, index, { ...edits.milestones[index], ...next }) });
  const tasks = (rows: PlanTaskEdit[], save: (rows: PlanTaskEdit[]) => void, label: string) => (
    <RowList
      label={label}
      noun="Task"
      add="Add a task"
      rows={rows.map((t) => ({ text: t.title, fixed: form.fixed.has(t.key), facts: planFacts(form, edits, t.key), description: form.shown.get(t.key)?.description }))}
      onText={(i, title) => save(put(rows, i, { ...rows[i], title }))}
      onRemove={(i) => save(without(rows, i))}
      onAdd={() => save([...rows, { key: "", title: "" }])}
      disabled={disabled}
    />
  );
  const many = edits.milestones.length > 1;
  const box = useRef<HTMLDivElement>(null);
  // The first control of each milestone: its name, or the control of a milestone that exists.
  const focusAfterRemove = useFocusAfterRemove(() =>
    Array.from(box.current?.querySelectorAll("[data-plan-milestone]") ?? [], (m) => m.querySelector<HTMLElement>("input, button")));
  return (
    <div ref={box} className="space-y-4" data-plan-edit-card="" data-plan-edit-state={samePlan(form.values, edits) ? "original" : "edited"}>
      <p className="break-words text-xs text-muted-foreground" data-plan-project="">
        In <span className="font-medium text-foreground">{form.project}</span>
      </p>
      {edits.milestones.map((m, n) => {
        const field = (name: string) => `${id}-${n}-${name}`;
        return (
          <div key={m.key} role="group" aria-label={`Milestone ${n + 1}`} className={`space-y-2.5 ${n ? "border-t border-border pt-3" : ""}`} data-plan-milestone="">
            <div className="flex min-w-0 items-end gap-1.5">
              <div className="min-w-0 flex-1 space-y-1">
                {form.fixed.has(m.key) ? (
                  <>
                    <span className={LABEL}>Milestone, already here</span>
                    <p className="break-words text-xs text-foreground">{m.name}</p>
                  </>
                ) : (
                  <>
                    <label htmlFor={field("name")} className={LABEL}>Milestone</label>
                    <Input id={field("name")} inputSize="lg" value={m.name} onChange={(e) => setMilestone(n, { name: e.target.value })} disabled={disabled} className="w-full" />
                  </>
                )}
              </div>
              {many && (
                <Button
                  variant="ghost"
                  size="icon-sm"
                  icon="X"
                  aria-label={`Remove milestone ${n + 1} and its tasks from the plan`}
                  onClick={() => { focusAfterRemove(n); onChange({ ...edits, milestones: without(edits.milestones, n) }); }}
                  disabled={disabled}
                />
              )}
            </div>
            {!form.fixed.has(m.key) && (
              <>
                <div className="space-y-1">
                  <label htmlFor={field("date")} className={LABEL}>Date (optional)</label>
                  <Input id={field("date")} type="date" inputSize="lg" min={DATE_MIN} max={DATE_MAX} value={m.date} onChange={(e) => setMilestone(n, { date: e.target.value })} disabled={disabled} className="w-full" />
                </div>
                {form.contract && (
                  <div className="space-y-1">
                    <label htmlFor={field("outcome")} className={LABEL}>Outcome</label>
                    <Input id={field("outcome")} inputSize="lg" value={m.outcome} onChange={(e) => setMilestone(n, { outcome: e.target.value })} disabled={disabled} className="w-full" />
                  </div>
                )}
              </>
            )}
            {tasks(m.tasks, (next) => setMilestone(n, { tasks: next }), "Tasks")}
            {form.contract && !form.fixed.has(m.key) && (
              <RowList
                label="Done when"
                noun="Check"
                add="Add a check"
                rows={m.checks.map((text) => ({ text }))}
                onText={(i, text) => setMilestone(n, { checks: put(m.checks, i, text) })}
                onRemove={(i) => setMilestone(n, { checks: without(m.checks, i) })}
                onAdd={() => setMilestone(n, { checks: [...m.checks, ""] })}
                disabled={disabled}
                full={m.checks.length >= MAX_CHECKS}
              />
            )}
          </div>
        );
      })}
      {(form.values.tasks.length > 0 || edits.tasks.length > 0) && (
        <div className={edits.milestones.length ? "border-t border-border pt-3" : ""}>
          {tasks(edits.tasks, (next) => onChange({ ...edits, tasks: next }), edits.milestones.length ? "Other tasks" : "Tasks")}
        </div>
      )}
    </div>
  );
}
