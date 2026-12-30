"use client";

import { useEffect } from "react";

import { projectsApi } from "@/app/projects/lib/api";
import { FINISHED_WORDS } from "@/app/tasks/lib/viewTitles";
import { useToast } from "@/components/ui/Toast";
import { addedNotice, onFinishedHome, reopenProjects, runStateChanged } from "@/lib/finishedProject";

/**
 * The one message after a member adds a task to a finished project
 * (`project_management_app.md` §9.8.5, task 7122). Mounted once in the root
 * layout, because the board, My tasks, To sort and the calendar all add tasks.
 * Renders nothing. The words and the rules are in `lib/finishedProject.ts`.
 */
export function FinishedProjectToast() {
  const toast = useToast();
  useEffect(
    () =>
      onFinishedHome((home, count) => {
        const key = "finished-project-add";
        // The task is on no list now, and a list can still hold its row.
        void runStateChanged().catch(() => {});
        toast.show({
          key,
          title: addedNotice(home, count),
          timeout: 10_000,
          // No button when a finished parent is hidden: this member cannot
          // bring the task back.
          action: home.reopen.length
            ? {
                label: FINISHED_WORDS.reopen,
                onClick: () =>
                  void toast
                    .promise(
                      reopenProjects(home.reopen, (id) =>
                        projectsApi.patchProject(id, { status: "active" }),
                      ),
                      {
                        key,
                        loading: "Reopening the project…",
                        success: `${home.name} is open again.`,
                        error: "Couldn't reopen the project",
                      },
                    )
                    .catch(() => {}),
              }
            : undefined,
        });
      }),
    [toast],
  );
  return null;
}
