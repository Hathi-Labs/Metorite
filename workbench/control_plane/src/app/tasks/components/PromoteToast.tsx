"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

import { taskDeepLink } from "@/app/projects/lib/card";
import { useToast } from "@/components/ui/Toast";

import { KEPT_WORDS } from "../lib/captureLine";
import { onPromoteUnload, promoteBlocksUnload, promotePendingToast } from "../lib/promote";
import { useTaskStore } from "../lib/taskStore";

/**
 * The promote toast (my_tasks_cutover.md §5 S6g). The bridge between the
 * store's one deferred promote and THE confirmation channel (`useToast`).
 *
 * Both promote doors and the capture chip schedule through
 * `schedulePromote`, so this is the only place a promote speaks, and the
 * words come from `lib/promote.ts`. Three states, one toast key:
 *
 * 1. **waiting** — "Moving to {project}…" with **Undo**. Nothing is sent yet.
 * 2. **sending** — the same line, with no Undo. The request is in flight.
 * 3. **done** — "Moved to {project}" with **Open board**. No Undo, because
 *    D62 refuses a move back into my tree.
 *
 * A failure speaks through `SyncFailureToast`; this only takes its own toast
 * down.
 */
export function PromoteToast() {
  const pending = useTaskStore((s) => s.pendingPromote);
  const notice = useTaskStore((s) => s.promoteNotice);
  const undoPromote = useTaskStore((s) => s.undoPromote);
  const clearNotice = useTaskStore((s) => s.clearPromoteNotice);
  const toast = useToast();
  const router = useRouter();

  // PF-4 — a second filing sends the first one at once, and this component then
  // sees only the second. So the first toast loses its Undo here, because its
  // request is on its way.
  const last = useRef<typeof pending>(null);
  useEffect(() => {
    const before = last.current;
    last.current = pending;
    if (!before || before.sending || !pending || before.key === pending.key) return;
    if (!useTaskStore.getState().sendingIds.has(before.id)) return;
    toast.show({
      key: before.key,
      variant: "loading",
      title: (before.filing?.waiting ?? promotePendingToast(before.projectName)).title,
    });
  }, [pending, toast]);

  useEffect(() => {
    if (!pending) return;
    toast.show({
      key: pending.key,
      variant: "loading",
      ...(pending.filing ? pending.filing.waiting : promotePendingToast(pending.projectName)),
      ...(pending.sending ? {} : { action: { label: "Undo", onClick: () => undoPromote(pending.key) } }),
    });
  }, [pending, toast, undoPromote]);

  // S6g repair P2-b — a waiting promote lives only in this page. Ask before
  // the tab closes, because a close inside the window drops the move.
  // A filing loses nothing: the capture is saved, and the task stays in To sort.
  const blocks = !pending?.filing && promoteBlocksUnload(pending);
  useEffect(() => {
    if (!blocks) return;
    window.addEventListener("beforeunload", onPromoteUnload);
    return () => window.removeEventListener("beforeunload", onPromoteUnload);
  }, [blocks]);

  useEffect(() => {
    if (!notice) return;
    if ("failed" in notice) {
      toast.dismiss(notice.key);
    } else if ("kept" in notice) {
      toast.show({ key: notice.key, title: notice.title ?? KEPT_WORDS });
    } else {
      const { taskId } = notice;
      toast.show({
        key: notice.key,
        variant: "success",
        title: notice.title,
        description: notice.description,
        // The id survives the move (D53.4: same row), so the deep link holds
        // whether or not the task is still in my list. A batch has no one board.
        ...(taskId ? { action: { label: "Open board", onClick: () => router.push(taskDeepLink({ id: taskId })) } } : {}),
      });
    }
    clearNotice();
  }, [notice, toast, router, clearNotice]);

  return null;
}
