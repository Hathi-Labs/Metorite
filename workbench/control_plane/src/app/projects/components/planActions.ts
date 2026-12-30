"use client";

/**
 * The plan writes that the screens share (WS-39 EM-3): apply a plan, say what
 * happened, and take it back from the toast.
 */
import { useToast } from "@/components/ui/Toast";

import { projectsApi } from "../lib/api";
import { undoLeftText } from "../lib/planView";

export function usePlanUndo() {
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
              const left = undoLeftText(result);
              toast.show(
                left
                  ? { variant: "error", title: left }
                  : { variant: "success", title: "Undone." },
              );
            })
            .catch((err: Error) => void toast.show({ variant: "error", title: err.message })),
      },
    });
  };
}

/** A key for one press. A retry of the same body sends the same key. */
export function planKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `k-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}
