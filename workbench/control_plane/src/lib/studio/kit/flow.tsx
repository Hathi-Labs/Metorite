/**
 * Timeline and Stepper (STU-CF-R1, task 5547). A Timeline is an activity feed: an icon, who did it,
 * what they did and when. A Stepper shows the steps of a wizard and the step that the member is on.
 */
import type { ReactElement, ReactNode } from "react";

import { kitProps } from "./kitProps";
import type { PartSpec } from "./kitProps";

import Icon from "@/components/Icon";
import { statusAccent } from "@/lib/statusAccent";

import { cx } from "./cx";
import "./utilities";

export interface TimelineItem {
  id: string | number;
  /** The name of an icon. Default "Circle". */
  icon?: string;
  /** A hue by name for the icon bubble. */
  tone?: string;
  who: string;
  what: ReactNode;
  /** A time as words, such as "2 hours ago", or a date. */
  when: string;
  /** More text under the line. */
  detail?: ReactNode;
}

export interface TimelineProps {
  items: TimelineItem[];
  className?: string;
}

export function Timeline({ items, className }: TimelineProps): ReactElement {
  return (
    <ol className={cx("flex flex-col", className)}>
      {items.map((it, i) => {
        const accent = it.tone ? statusAccent({ color: it.tone }) : null;
        return (
          <li key={it.id} className="relative flex gap-3 pb-4 last:pb-0">
            {i < items.length - 1 ? <span aria-hidden className="absolute bottom-0 left-3 top-6 w-px -translate-x-1/2 bg-border" /> : null}
            <span className={cx("relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full", accent ? accent.chip : "bg-secondary text-muted-foreground")}>
              <Icon name={it.icon ?? "Circle"} size={12} />
            </span>
            <div className="min-w-0 flex-1 pt-0.5 text-sm">
              <p className="text-foreground">
                <span className="font-medium">{it.who}</span> <span className="text-muted-foreground">{it.what}</span>
              </p>
              <p className="text-xs text-muted-foreground">{it.when}</p>
              {it.detail ? <div className="mt-1 rounded-lg border border-border bg-card p-2 text-xs text-foreground">{it.detail}</div> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export interface StepDef {
  id: string;
  label: string;
  description?: string;
}

export interface StepperProps {
  /** The steps. Each is `{ id, label, description? }`. `title` works for `label`, and a step with no `id` takes its place (0, 1, 2). */
  steps: (StepDef | { id?: string; label?: string; title?: string; description?: string })[];
  /** The id of the step now shown, or its place in the list (a number). Earlier steps read as done. */
  current: string | number;
  /** A click on a done step. It gets the id, or the place when `current` is a number. Leave it out for a read-only stepper. */
  onStepClick?: (id: any) => void;
  className?: string;
}

const STEPPER: PartSpec = {
  known: ["steps", "current", "onStepClick", "className"],
  aliases: { activeStep: "current", active: "current", onStepChange: "onStepClick", onChange: "onStepClick" },
  hint: "Use steps (an array of {id, label, description?}), current (an id or a place) and onStepClick.",
};

export function Stepper(raw: StepperProps): ReactElement {
  const { steps: given, current, onStepClick: click, className } = kitProps("Stepper", raw, STEPPER);
  const byPlace = typeof current === "number";
  const steps = (Array.isArray(given) ? given : []).map((s, i) => {
    const o = s as { id?: string; label?: string; title?: string; description?: string };
    return { id: o.id ?? String(i), label: o.label ?? o.title ?? o.id ?? String(i + 1), description: o.description };
  });
  const at = Math.max(0, byPlace ? current : steps.findIndex((s) => s.id === current));
  const onStepClick = click && ((id: string) => click(byPlace ? steps.findIndex((s) => s.id === id) : id));
  return (
    <ol className={cx("flex flex-col gap-3 sm:flex-row sm:items-start", className)} aria-label="Steps">
      {steps.map((s, i) => {
        const done = i < at;
        const now = i === at;
        const body = (
          <>
            <span
              className={cx(
                "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-medium tabular-nums",
                done ? "border-primary bg-primary text-primary-foreground" : now ? "border-primary text-primary" : "border-border text-muted-foreground",
              )}
            >
              {done ? <Icon name="Check" size={12} /> : i + 1}
            </span>
            <span className="flex min-w-0 flex-col text-left">
              <span className={cx("truncate text-sm", now ? "font-medium text-foreground" : "text-muted-foreground")}>{s.label}</span>
              {s.description ? <span className="truncate text-xs text-muted-foreground">{s.description}</span> : null}
            </span>
          </>
        );
        return (
          <li key={s.id} aria-current={now ? "step" : undefined} className="flex min-w-0 flex-1 items-center gap-2">
            {done && onStepClick ? (
              <button type="button" onClick={() => onStepClick(s.id)} className="tech-transition flex min-w-0 items-center gap-2 rounded-md hover:opacity-80">
                {body}
              </button>
            ) : (
              <div className="flex min-w-0 items-center gap-2">{body}</div>
            )}
            {i < steps.length - 1 ? <span aria-hidden className={cx("hidden h-px flex-1 sm:block", done ? "bg-primary" : "bg-border")} /> : null}
          </li>
        );
      })}
    </ol>
  );
}
