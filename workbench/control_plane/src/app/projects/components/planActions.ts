"use client";

/**
 * The plan writes that the screens share (WS-39 EM-3): apply a plan, say what
 * happened, and take it back from the toast.
 */
import { useToast } from "@/components/ui/Toast";
import { onClear } from "@/lib/dataCache";

import { projectsApi } from "../lib/api";
import { undoToast } from "../lib/planView";

/**
 * *after* reads the screens again once the undo lands. The member can be on
 * another view by then, so the caller passes a function that reads what is on
 * screen at that moment.
 */
export function usePlanUndo(after: () => void) {
  const toast = useToast();
  /** Show *title* with Undo. Undo takes the whole plan back in one server call. */
  return function announce(planId: string, title: string): void {
    toast.show({
      key: `projects:plan:${planId}`,
      variant: "success",
      title,
      action: {
        label: "Undo",
        onClick: () =>
          void projectsApi
            .undoPlan(planId)
            .then((result) => {
              toast.show(undoToast(result));
              after();
            })
            .catch((err: Error) => void toast.show({ variant: "error", title: err.message })),
      },
    });
  };
}

/** A new idempotency key. */
export function planKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `k-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

/**
 * The key of a save that has no answer yet, by the words of its body. It
 * outlives the dialog: a member who closes it after a lost answer and saves
 * the same body again must get the same plan, never a second one.
 */
const unanswered = new Map<string, string>();
onClear(() => unanswered.clear());

export function heldKey(shape: string): string {
  const key = unanswered.get(shape) ?? planKey();
  unanswered.set(shape, key);
  return key;
}

export function answeredKey(shape: string): void {
  unanswered.delete(shape);
}
