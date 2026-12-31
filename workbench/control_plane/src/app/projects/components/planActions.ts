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
  /**
   * Show *title* with Undo. Undo takes the whole plan back in one server call.
   * With *undo* false the toast has no action, because nothing could come back.
   */
  return function announce(planId: string, title: string, undo = true): void {
    toast.show({
      key: `projects:plan:${planId}`,
      variant: "success",
      title,
      action: !undo ? undefined : {
        label: "Undo",
        onClick: () =>
          void projectsApi
            .undoPlan(planId)
            .then((result) => {
              answeredPlan();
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

/** How long a key waits for its answer. After that, a save is a new one. */
export const KEY_LIFE_MS = 5 * 60 * 1000;

/**
 * The key of a save that has no answer yet, by the words of its body. It
 * outlives the dialog: a member who closes it after a lost answer and saves
 * the same body again must get the same plan, never a second one. A key that
 * stays too long replays an old plan and writes nothing, so it lives a few
 * minutes, and any plan that the server answers drops every key.
 */
const unanswered = new Map<string, { key: string; at: number }>();
onClear(() => unanswered.clear());

export function heldKey(shape: string, now = Date.now()): string {
  const held = unanswered.get(shape);
  if (held && now - held.at < KEY_LIFE_MS) return held.key;
  const key = planKey();
  unanswered.set(shape, { key, at: now });
  return key;
}

export function answeredPlan(): void {
  unanswered.clear();
}

/** The words of an answer that replays a plan saved before this press. */
export function replayText(name: string): string {
  return `“${name}” was saved before. This press changed nothing new.`;
}
