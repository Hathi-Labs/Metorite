"use client";

import { useEffect, useMemo, useState } from "react";
import { useTaskStore } from "@/app/tasks/lib/taskStore";
import { CalendarView } from "./CalendarView";
import { TaskFocusModal } from "@/app/tasks/components/TaskFocusModal";
import { SchedulePopup } from "@/app/tasks/components/SchedulePopup";
import { DeleteConfirmModal } from "@/app/tasks/components/DeleteConfirmModal";
import { UndoToast } from "@/app/tasks/components/UndoToast";
import { useLiveRefresh } from "@/lib/liveRefresh";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { useAssistantFacts } from "@/lib/shell/assistant";
import { calendarAssistantFacts } from "./lib/assistantFacts";
import { SyncFailureToast } from "@/app/tasks/components/SyncFailureToast";
import { JoinedToast } from "@/app/tasks/components/JoinedToast";
import { DESIGN_REFRESH } from "@/lib/designRefresh";

/**
 * Calendar — the Personal Center app for *when* your work happens.
 *
 * Spec: `project-docs/specs/calendar_focus_os.md` §10 · decision **D54**
 * (`work_plan.md` §3) · board **WS-39 slice S2**.
 *
 * **This is a lens, not a system.** D53 makes one task store the store of
 * record and gives it three surfaces: **Projects** answers "what is the company
 * doing", **Tasks** answers "what am I doing next", and this one answers "when
 * am I doing it". None is a copy of another, so a block dragged here moves the
 * same row a project manager is looking at.
 *
 * ⚠️ **The calendar has no store of its own** — measured 2026-08-24 and
 * recorded as D54.5, because two specs said otherwise. A time-blocks table and
 * `calendar_accounts` **do not exist**; scheduling is fields on the task row
 * (the member's `pm_task_personal` overlay, D53), and the only
 * calendar-owned tables are `calendar_day_state` and `calendar_rollover_log`,
 * plus the planning half of `user_settings` (which the Tasks app shares). That
 * is why this page imports the task store rather than owning one, and why
 * those three tables survive the task-store retirement (D53.6). They carried
 * the old `gtd` prefix until 2026-09-22.
 *
 * **Why it imports from `@/app/tasks/lib/`.** That is the shared task store,
 * and sharing it is the point — a second copy would be the CLAUDE.md §5
 * defect and would re-introduce exactly the sync this whole change removes.
 * The import direction is deliberately one-way and fenced: this app may read
 * `tasks/lib` and the store-driven overlays, and **Tasks may not import
 * anything from here** (`calendarBoundary.test.ts`). When WS-39 **S3a**
 * re-points the store at `pm_tasks`, the store moves once and both apps follow
 * it — which is why promoting it now, ahead of that rewrite, would be work
 * done twice.
 *
 * **The overlays are mounted here on purpose.** They are store-driven and the
 * calendar raises all four: `openFocus` → TaskFocusModal, `openSchedule` →
 * SchedulePopup, `requestDelete` → DeleteConfirmModal, `quickDispose` →
 * UndoToast. Before this app existed they were mounted by `/tasks` and the
 * calendar borrowed them; a standalone route that omitted them would answer a
 * right-click with silence. (`FocusSession` is NOT here — `AppShell` mounts it
 * globally, so a focus session survives navigating away.)
 */
export default function CalendarPage() {
  const hydrate = useTaskStore((s) => s.hydrate);

  // Same hydration the Tasks app performs. Both surfaces read one store, so
  // arriving directly at /calendar must not depend on having visited /tasks
  // first — that is the bug a shared store makes easy to write.
  useEffect(() => {
    void hydrate();
  }, [hydrate]);

  // Task #124: the assistant scheduled, moved or completed a task. Calendar
  // reads the one task store, so it re-reads the list now. `reloadItems` is
  // quiet and keeps the real rows when the read fails.
  const reloadItems = useTaskStore((s) => s.reloadItems);
  useLiveRefresh(() => void reloadItems(), "calendar");

  // TC-1 (D172.4): the one assistant knows the open card. Calendar published
  // no facts before, so "this task" meant nothing here.
  const [chatOn] = useState(() => shellChatOn());
  const focusedItemId = useTaskStore((s) => s.focusedItemId);
  const items = useTaskStore((s) => s.items);
  const assistantFacts = useMemo(() => {
    if (!chatOn) return null;
    const open = focusedItemId ? items.find((i) => i.id === focusedItemId) : undefined;
    return calendarAssistantFacts({ openTask: open ? { id: open.id, title: open.title } : null });
  }, [chatOn, focusedItemId, items]);
  useAssistantFacts(assistantFacts);

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-background" {...(DESIGN_REFRESH ? { "data-design-refresh": "calendar" } : {})}>
      <CalendarView />
      <TaskFocusModal />
      <SchedulePopup />
      <DeleteConfirmModal />
      <UndoToast />
      <SyncFailureToast />
      <JoinedToast />
    </div>
  );
}
