"use client";

/**
 * "Put in a milestone" (WS-39 EM-3, §13.10.6). The picker lists the open
 * milestones of the project and "New milestone from these". One press moves the
 * tasks, and the toast gives Undo.
 *
 * A subtask of a normal task is named and left out. A task of another milestone
 * moves, and the toast names the milestone that it left.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { SkeletonRows } from "@/components/ui/Skeleton";

import { type PlanMilestone, type TaskRow, projectsApi } from "../lib/api";
import { eligibleTasks, movedText, pickable, progressText } from "../lib/planView";
import type { ExistingTask } from "./MilestoneDialog";
import { answeredPlan, heldKey, replayText, usePlanUndo } from "./planActions";
import { usePlanRead } from "./usePlanRead";

export type PutTask = Pick<TaskRow, "id" | "title" | "parent_task_id" | "parent" | "project_id" | "milestone">;

export function PutInMilestoneDialog({
  tasks,
  phone,
  onClose,
  onDone,
  onUndone,
  onNew,
}: {
  tasks: readonly PutTask[];
  phone: boolean;
  onClose: () => void;
  onDone: () => void;
  /** Read the screens again after an undo. It keeps the member's selection. */
  onUndone: () => void;
  onNew: (projectId: string, tasks: ExistingTask[]) => void;
}) {
  const projects = [...new Set(tasks.map((t) => t.project_id))];
  const projectId = projects.length === 1 ? projects[0] : null;
  const plan = usePlanRead(projectId);
  const read = plan.data?.on ? plan.data.plan : null;
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const announce = usePlanUndo(onUndone);
  /** A move is in flight: nothing closes the dialog. */
  const close = () => {
    if (!busy) onClose();
  };
  // With no answer the app does not know the milestones, so it judges no task.
  const unread = !read && (Boolean(plan.error) || plan.data?.on === false);

  const eligible = eligibleTasks(tasks, new Set((read?.milestones ?? []).map((m) => m.id)));
  const offered = read && projectId ? pickable(read.milestones, projectId) : [];
  const chosen = tasks.filter((t) => eligible.ids.includes(t.id));

  const put = async (milestone: PlanMilestone) => {
    if (!projectId || busy) return;
    const body = {
      project_id: projectId,
      milestones: [{ milestone_id: milestone.id, tasks: eligible.ids.map((task_id) => ({ task_id })) }],
    };
    const shape = JSON.stringify(body);
    setBusy(milestone.id);
    setError(null);
    try {
      const result = await projectsApi.applyPlan({ ...body, idempotency_key: heldKey(shape) });
      answeredPlan();
      const said = result.replayed ? replayText(milestone.title) : movedText(result, milestone.title);
      // No Undo can give an archived milestone its task back (EM-7).
      const lost = chosen.length > 0 && chosen.every((t) => t.milestone?.archived);
      announce(
        result.plan_id,
        lost ? `${said} The old milestone is archived, so there is no Undo.` : said,
        !lost,
      );
      onDone();
      onClose();
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(null);
    }
  };

  const one = tasks.length === 1;
  return (
    <Modal
      open
      onClose={close}
      title="Put in a milestone"
      description={
        one
          ? "A task sits in one milestone. A second choice replaces the first."
          : "Each task sits in one milestone. A second choice replaces the first."
      }
      icon="Diamond"
      size="md"
      placement={phone ? "sheet" : "center"}
      className="max-h-[85vh]"
    >
      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3 text-xs">
        {projectId === null ? (
          <p className="text-muted-foreground">
            These tasks are in different projects. Choose tasks of one project.
          </p>
        ) : unread ? (
          <div role="alert" className="space-y-2 text-destructive" data-plan-unread="">
            <p>Could not read the milestones. {plan.error}</p>
            <Button variant="secondary" size="sm" icon="RefreshCw" onClick={plan.refresh}>
              Try again
            </Button>
          </div>
        ) : !read ? (
          <SkeletonRows count={3} label="Loading milestones" />
        ) : (
          <>
            {eligible.left.length ? (
              <ul className="space-y-1 rounded-lg border border-border bg-muted p-2" data-left-out="">
                {eligible.left.map((row) => (
                  <li key={row.id} className="[overflow-wrap:anywhere]">
                    <span className="font-medium text-foreground">{row.title}</span>
                    <span className="text-muted-foreground"> stays. {row.reason}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            {chosen.length === 0 ? (
              <p className="text-muted-foreground">No task here can go into a milestone.</p>
            ) : (
              <>
                {offered.length ? (
                  <ul className="rounded-lg border border-border">
                    {offered.map((m) => (
                      <li key={m.id} className="border-b border-border last:border-0">
                        <Button
                          variant="ghost"
                          layout="flex w-full items-center gap-2 text-left"
                          className="px-3 py-2"
                          data-pick-milestone={m.title}
                          loading={busy === m.id}
                          disabled={busy !== null}
                          onClick={() => void put(m)}
                        >
                          <Icon name="Diamond" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
                          <span className="min-w-0 flex-1 truncate text-xs text-foreground">{m.title}</span>
                          <span className="shrink-0 text-[11px] font-normal text-muted-foreground">
                            {progressText(m)}
                          </span>
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-muted-foreground">No open milestone in this project.</p>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  icon="Plus"
                  disabled={busy !== null}
                  data-new-from-these=""
                  onClick={() =>
                    onNew(
                      projectId,
                      chosen.map((t) => ({ id: t.id, title: t.title })),
                    )
                  }
                >
                  New milestone from these
                </Button>
              </>
            )}
          </>
        )}
        {error ? (
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
        ) : null}
      </div>
      <div className="flex shrink-0 justify-end gap-2 border-t border-border px-3 py-2">
        <Button variant="secondary" size="sm" onClick={close} disabled={busy !== null}>
          Cancel
        </Button>
      </div>
    </Modal>
  );
}
