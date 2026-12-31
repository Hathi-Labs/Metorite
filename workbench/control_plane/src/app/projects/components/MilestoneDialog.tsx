"use client";

/**
 * The New milestone dialog (WS-39 EM-3, §13.10.6). Name, Date and Tasks. "More"
 * holds the tasks that exist, the outcome and "Done when". A name is enough.
 *
 * It saves through the one plan door (`POST /projects/plan/apply`), so the app
 * and the chat cannot differ. It builds on `Modal`, a sheet on a phone.
 */
import { useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useCachedResource } from "@/lib/useCachedResource";

import { projectsApi, projectsKey } from "../lib/api";
import {
  DATE_LINE,
  type DraftErrors,
  EMPTY_MILESTONE,
  MAX_CHECKS,
  MILESTONE_LINE,
  type MilestoneDraft,
  draftErrors,
  milestoneBody,
  openLooseTasks,
  serverField,
} from "../lib/planView";
import { answeredPlan, heldKey, replayText, usePlanUndo } from "./planActions";

export interface ExistingTask {
  id: string;
  title: string;
}

function FieldError({ text }: { text?: string }) {
  return text ? (
    <p role="alert" className="text-xs text-destructive">
      {text}
    </p>
  ) : null;
}

/** A list of one-line fields with a remove button on each, and one Add. */
function Lines({
  values,
  onChange,
  noun,
  placeholder,
  addLabel,
  max,
}: {
  values: string[];
  onChange: (next: string[]) => void;
  noun: string;
  placeholder: string;
  addLabel: string;
  max: number;
}) {
  const list = useRef<HTMLDivElement | null>(null);
  const add = () => {
    onChange([...values, ""]);
    // The new row takes the caret.
    requestAnimationFrame(() => {
      const inputs = list.current?.querySelectorAll("input");
      inputs?.[inputs.length - 1]?.focus();
    });
  };
  return (
    <div ref={list} className="space-y-1.5">
      {values.map((value, i) => (
        <div key={i} className="flex items-center gap-1">
          <Input
            inputSize="md"
            className="min-w-0 flex-1"
            value={value}
            aria-label={`${noun} ${i + 1}`}
            placeholder={placeholder}
            onChange={(e) => onChange(values.map((v, at) => (at === i ? e.target.value : v)))}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              e.preventDefault();
              if (value.trim() && values.length < max) add();
            }}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            icon="X"
            aria-label={`Remove ${noun.toLowerCase()} ${i + 1}`}
            onClick={() => onChange(values.filter((_, at) => at !== i))}
          />
        </div>
      ))}
      {values.length < max ? (
        <Button type="button" variant="text" size="sm" icon="Plus" onClick={add}>
          {addLabel}
        </Button>
      ) : null}
    </div>
  );
}

export function MilestoneDialog({
  projectId,
  phone,
  initial = [],
  onClose,
  onCreated,
  onUndone,
}: {
  projectId: string;
  phone: boolean;
  /** Tasks the member chose before, such as "New milestone from these". */
  initial?: readonly ExistingTask[];
  onClose: () => void;
  onCreated: () => void;
  /** Read the screens again after an undo. It keeps the member's selection. */
  onUndone: () => void;
}) {
  const [draft, setDraft] = useState<MilestoneDraft>({
    ...EMPTY_MILESTONE,
    existing: initial.map((t) => t.id),
  });
  const [more, setMore] = useState(initial.length > 0);
  const [errors, setErrors] = useState<DraftErrors>({});
  const [busy, setBusy] = useState(false);
  const nameRef = useRef<HTMLInputElement | null>(null);
  const announce = usePlanUndo(onUndone);
  /** A save is in flight: nothing closes the dialog. */
  const close = () => {
    if (!busy) onClose();
  };

  // Read only when "More" opens: it can take several pages.
  const existing = useCachedResource(
    more ? projectsKey(`nodes/${projectId}/plan-loose`) : null,
    () => openLooseTasks((cursor) => projectsApi.projectPlan(projectId, cursor), projectId),
  );
  const loose = existing.data?.tasks ?? [];
  const listed: ExistingTask[] = [
    ...initial,
    ...loose.filter((t) => !initial.some((i) => i.id === t.id)),
  ];
  // A chosen task stays on screen when a new read drops it from the list.
  const [names, setNames] = useState<Record<string, string>>({});
  const choices: ExistingTask[] = [
    ...listed,
    ...draft.existing
      .filter((id) => !listed.some((t) => t.id === id))
      .map((id) => ({ id, title: names[id] ?? "A task" })),
  ];

  const patch = (next: Partial<MilestoneDraft>, field: keyof DraftErrors) => {
    setDraft((current) => ({ ...current, ...next }));
    setErrors((current) => ({ ...current, [field]: undefined, form: undefined }));
  };

  const submit = async () => {
    if (busy) return;
    const found = draftErrors(draft);
    setErrors(found);
    if (Object.values(found).some(Boolean)) {
      if (found.name) nameRef.current?.focus();
      return;
    }
    const shape = JSON.stringify(milestoneBody(projectId, "", draft));
    // The same body again sends the same key, so a retry saves once.
    const key = heldKey(shape);
    setBusy(true);
    try {
      const result = await projectsApi.applyPlan(milestoneBody(projectId, key, draft));
      answeredPlan();
      const name = draft.name.trim();
      announce(result.plan_id, result.replayed ? replayText(name) : `Created “${name}”.`);
      onCreated();
      onClose();
    } catch (err) {
      const message = String((err as Error).message);
      const code = (err as { detail?: { error?: string } }).detail?.error;
      const field = serverField(message, code);
      if (field === "outcome" || field === "checks") setMore(true);
      setErrors({ [field]: message });
    } finally {
      setBusy(false);
    }
  };

  const toggle = ({ id, title }: ExistingTask) => {
    setNames((held) => ({ ...held, [id]: title }));
    patch(
      {
        existing: draft.existing.includes(id)
          ? draft.existing.filter((x) => x !== id)
          : [...draft.existing, id],
      },
      "tasks",
    );
  };

  return (
    <Modal
      open
      onClose={close}
      title="New milestone"
      description={MILESTONE_LINE}
      icon="Diamond"
      size="lg"
      placement={phone ? "sheet" : "center"}
      initialFocus={nameRef}
      className="max-h-[90vh]"
    >
      <form
        className="flex min-h-0 flex-1 flex-col"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-xs">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block space-y-1">
              <span className="block font-medium text-foreground">Name</span>
              <Input
                ref={nameRef}
                inputSize="md"
                className="w-full"
                value={draft.name}
                placeholder="For example: Online booking works"
                aria-invalid={Boolean(errors.name)}
                onChange={(e) => patch({ name: e.target.value }, "name")}
              />
              <FieldError text={errors.name} />
            </label>
            <label className="block space-y-1">
              <span className="block font-medium text-foreground">
                Date <span className="font-normal text-muted-foreground">{DATE_LINE}</span>
              </span>
              <Input
                type="date"
                inputSize="md"
                className="w-full"
                value={draft.date}
                aria-invalid={Boolean(errors.date)}
                onChange={(e) => patch({ date: e.target.value }, "date")}
              />
              <FieldError text={errors.date} />
            </label>
          </div>

          <fieldset className="space-y-1">
            <legend className="mb-1 font-medium text-foreground">
              Tasks <span className="font-normal text-muted-foreground">Optional. You can add more later.</span>
            </legend>
            <Lines
              values={draft.tasks}
              onChange={(tasks) => patch({ tasks }, "tasks")}
              noun="Task"
              placeholder="A new task"
              addLabel="Add a task"
              max={100}
            />
            <FieldError text={errors.tasks} />
          </fieldset>

          <div className="border-t border-border pt-2">
            <Button
              type="button"
              variant="text"
              size="sm"
              icon={more ? "ChevronDown" : "ChevronRight"}
              aria-expanded={more}
              data-milestone-more=""
              onClick={() => setMore((v) => !v)}
            >
              More: tasks you already have, outcome, checks
            </Button>
          </div>

          {more ? (
            <div className="space-y-3">
              {existing.loading ? <SkeletonRows count={2} label="Loading your tasks" /> : null}
              {!existing.data && existing.error ? (
                <p role="alert" className="flex flex-wrap items-center gap-2 text-destructive">
                  Could not read your tasks. {existing.error}
                  <Button type="button" variant="secondary" size="sm" icon="RefreshCw" onClick={existing.refresh}>
                    Try again
                  </Button>
                </p>
              ) : null}
              {existing.data?.cut ? (
                <p className="text-muted-foreground" data-list-cut="">
                  This list is cut. It does not hold every open task. Add the others after you create it.
                </p>
              ) : null}
              {choices.length ? (
                <fieldset className="space-y-1">
                  <legend className="mb-1 font-medium text-foreground">Tasks you already have</legend>
                  <ul className="max-h-40 overflow-y-auto rounded-lg border border-border">
                    {choices.map((task) => (
                      <li key={task.id} className="border-b border-border last:border-0">
                        <label className="flex cursor-pointer items-center gap-2 px-3 py-2 hover:bg-muted">
                          <Checkbox
                            checked={draft.existing.includes(task.id)}
                            onChange={() => toggle(task)}
                          />
                          <span className="min-w-0 flex-1 text-foreground [overflow-wrap:anywhere]">
                            {task.title}
                          </span>
                        </label>
                      </li>
                    ))}
                  </ul>
                </fieldset>
              ) : null}
              <label className="block space-y-1">
                <span className="block font-medium text-foreground">
                  Outcome <span className="font-normal text-muted-foreground">What is true when you reach it?</span>
                </span>
                <Input
                  inputSize="md"
                  className="w-full"
                  value={draft.outcome}
                  placeholder="For example: a customer books a visit without a phone call"
                  aria-invalid={Boolean(errors.outcome)}
                  onChange={(e) => patch({ outcome: e.target.value }, "outcome")}
                />
                <FieldError text={errors.outcome} />
              </label>
              <fieldset className="space-y-1">
                <legend className="mb-1 font-medium text-foreground">
                  Done when <span className="font-normal text-muted-foreground">How will you check it?</span>
                </legend>
                <Lines
                  values={draft.checks}
                  onChange={(checks) => patch({ checks }, "checks")}
                  noun="Check"
                  placeholder="For example: it works on a phone"
                  addLabel="Add a check"
                  max={MAX_CHECKS}
                />
                <FieldError text={errors.checks} />
              </fieldset>
            </div>
          ) : null}
          {errors.form ? (
            <p role="alert" className="flex items-center gap-1 text-xs text-destructive">
              <Icon name="CircleAlert" className="h-3.5 w-3.5 shrink-0" />
              {errors.form}
            </p>
          ) : null}
        </div>
        <div className="flex shrink-0 justify-end gap-2 border-t border-border px-3 py-2">
          <Button type="button" variant="secondary" size="sm" onClick={close} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" size="sm" icon="Diamond" loading={busy}>
            Create milestone
          </Button>
        </div>
      </form>
    </Modal>
  );
}
