"use client";

/**
 * My Tasks · the ONE subtask question, hosted once (D-PM-38 decisions 2 and
 * 4, Subtasks S5).
 *
 * The store sets `subtaskPrompt` when a gesture would complete or archive a
 * task that has subtasks: the tick, Mark done, a drag or a status pick into
 * Done, and Archive (one task, or the bulk bar). This draws the question the
 * Projects app draws, from the same shared components:
 *
 * - complete: "3 subtasks are still open. Complete them too?" [Only this
 *   task] is focused, and Escape means it. The parent completes either way.
 * - archive: the archive dialog with "Include N subtasks" TICKED. Cancel
 *   archives nothing.
 *
 * Mounted ONCE, in `AppShell`, beside `FocusSession`. The store is global:
 * Focus Mode and the Calendar complete and archive tasks too, and a prompt
 * with no host would swallow the gesture (review of #493). Outside every
 * row, so a click inside it never reaches a card's own click handler.
 */

import { useEffect, useState } from "react";

import { CompleteSubtasksDialog, IncludeSubtasksBox } from "@/components/SubtaskCascade";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { CASCADE_DEFAULTS } from "@/lib/subtaskCascade";

import { useTaskStore } from "../lib/taskStore";
import { isRepeatPress, type Press } from "./InboxDoneButton";

const PRESS_EVENTS = ["pointerdown", "mousedown", "pointerup", "mouseup", "click"];
const TOUCH_EVENTS = ["touchstart", "touchend"];

/**
 * MW-1. The second press of a double click, or of a double tap, lands on the
 * question that the first one opened. It would answer it unseen: the backdrop
 * means "Only this task", and at 390 px a button can be under the finger. So
 * while a question is open, a press on the SAME spot, at once, goes nowhere.
 * A press elsewhere, and the keyboard, work at once.
 *
 * It listens on the capture phase, so it runs before the dialog does.
 * Returns the function that removes it.
 */
export function installPressGate(target: EventTarget, asking: () => boolean): () => void {
  let opener: Press | null = null;
  let swallow = false;
  const gate = (e: Event) => {
    const p = e as PointerEvent;
    if (e.type === "pointerdown") {
      const press = { x: p.clientX, y: p.clientY, at: e.timeStamp };
      swallow = asking() && isRepeatPress(opener, press);
      if (!swallow) opener = press;
    }
    // A keyboard click reports a `detail` of 0.
    if (!swallow || (e.type === "click" && p.detail === 0)) return;
    // A passive listener must not cancel. The compatibility click is held above.
    if (e.cancelable && !TOUCH_EVENTS.includes(e.type)) e.preventDefault();
    e.stopImmediatePropagation();
  };
  // Passive for touch, so that a scroll on a phone never waits for this gate.
  const listeners: [string, AddEventListenerOptions][] = [
    ...PRESS_EVENTS.map((type): [string, AddEventListenerOptions] => [type, { capture: true }]),
    ...TOUCH_EVENTS.map((type): [string, AddEventListenerOptions] => [type, { capture: true, passive: true }]),
  ];
  for (const [type, options] of listeners) target.addEventListener(type, gate, options);
  return () => {
    for (const [type, options] of listeners) target.removeEventListener(type, gate, options);
  };
}

export function SubtaskPromptHost() {
  const prompt = useTaskStore((s) => s.subtaskPrompt);
  const answer = useTaskStore((s) => s.answerSubtaskPrompt);
  const cancel = useTaskStore((s) => s.cancelSubtaskPrompt);
  useEffect(
    () => installPressGate(window, () => useTaskStore.getState().subtaskPrompt?.kind === "complete"),
    [],
  );
  const archiving = prompt?.kind === "archive";
  // Keyed on the question, so each archive dialog opens with the box ticked.
  const key = prompt ? `${prompt.kind}:${prompt.ids.join(",")}` : "none";
  return (
    <>
      <CompleteSubtasksDialog
        open={prompt?.kind === "complete" ? prompt.count : 0}
        subject={prompt?.title}
        note={prompt?.kind === "complete" ? prompt.summary : undefined}
        onAnswer={answer}
      />
      <ArchiveWithSubtasks
        key={key}
        open={archiving}
        count={archiving ? (prompt?.count ?? 0) : 0}
        tasks={prompt?.ids.length ?? 0}
        title={prompt?.title}
        onConfirm={answer}
        onCancel={cancel}
      />
    </>
  );
}

function ArchiveWithSubtasks({
  open,
  count,
  tasks,
  title,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  count: number;
  tasks: number;
  title?: string;
  onConfirm: (includeSubtasks: boolean) => void;
  onCancel: () => void;
}) {
  const [withSubtasks, setWithSubtasks] = useState<boolean>(CASCADE_DEFAULTS.archive);
  return (
    <ConfirmDialog
      open={open}
      title={tasks > 1 ? `Archive ${tasks} tasks?` : "Archive this task?"}
      subject={title}
      body="It leaves every board, list and search. You can restore it from the archive."
      confirmLabel="Archive"
      confirmVariant="primary"
      icon="Archive"
      onCancel={onCancel}
      onConfirm={() => onConfirm(withSubtasks)}
    >
      <IncludeSubtasksBox count={count} checked={withSubtasks} onChange={setWithSubtasks} />
    </ConfirmDialog>
  );
}
