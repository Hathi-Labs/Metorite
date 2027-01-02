"use client";

/**
 * The one "are you sure?" dialog, for Projects and My Tasks.
 *
 * Before it, Projects asked with `window.confirm` (the browser's own box, in
 * the browser's font, with no theme) and My Tasks drew a hand-rolled
 * full-screen overlay with no focus trap. One act, two looks, and two sets
 * of words. This is built on `Modal`, so it has the scrim, the focus trap,
 * Escape and focus return that `DESIGN_SYSTEM.md` §4a names.
 *
 * **The caller owns the words, and they must be true.** This component says
 * nothing about what a delete does. Each app computes its copy in a pure
 * function with a test (`app/tasks/lib/removal.ts` `removalCopy`,
 * `app/projects/lib/deleteCopy.ts`), because only the app knows whether its
 * delete can be undone.
 *
 * Focus opens on the confirm button, so Enter confirms and Escape cancels.
 * That keeps the keys My Tasks' dialog had.
 *
 * **A question is not always a warning** (D-PM-38, Subtasks S5). The subtask
 * prompt asks "Complete them too?", and its SAFE answer is the one the owner
 * made the default. So a caller can name the cancel button
 * (`cancelLabel`), open with focus on the cancel button (`defaultFocus`),
 * and put the EMPHASIS on the cancel button (`emphasis="cancel"`): it is then
 * the solid primary button and the confirm button is the outline one. The
 * visual weight follows the owner's default, not the act. Escape and the
 * close button always mean cancel.
 *
 * Fence: `ConfirmDialog.test.ts`.
 */

import { useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import type { ModalProps } from "@/components/ui/Modal";

export interface ConfirmDialogProps {
  open: boolean;
  title: string;
  /**
   * The task's title, quoted under the heading when there is one. It wraps and
   * is never cut, so a long name with no space shows whole at 390px (J2b-4b).
   */
  subject?: string | null;
  /** What the act does, as it really happens. */
  body: string;
  /** A second fact, drawn in a quiet box. */
  note?: string | null;
  confirmLabel: string;
  /** The cancel button's words. Escape and the close button mean it too. */
  cancelLabel?: string;
  /** `destructive` for a delete. `primary` for a question with no loss. */
  confirmVariant?: "destructive" | "primary";
  /** Which button has focus when the dialog opens, so Enter means it. */
  defaultFocus?: "confirm" | "cancel";
  /**
   * Which button is the solid one. `cancel` makes the cancel button the
   * primary action and draws the confirm button as secondary, whatever
   * `confirmVariant` says: for a question whose default is "no".
   */
  emphasis?: "confirm" | "cancel";
  /**
   * One control that shapes the answer, drawn under the words: the archive
   * dialog's "Include N subtasks" box (D-PM-38, S5). Not a second form.
   */
  children?: React.ReactNode;
  /** A Lucide name for the heading and the confirm button. */
  icon?: string;
  /** `md` for a question with a list, such as what a permanent delete takes. */
  size?: ModalProps["size"];
  busy?: boolean;
  /** The dialog still reads a fact that the answer needs. Only the confirm button waits. */
  confirmDisabled?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  /**
   * Where focus goes on close, when the act removes the control that opened the
   * dialog. `Modal`'s own prop: an empty ref means the opener, as without it.
   */
  finalFocus?: ModalProps["finalFocus"];
}

export default function ConfirmDialog({
  open,
  title,
  subject,
  body,
  note,
  confirmLabel,
  cancelLabel = "Cancel",
  confirmVariant = "destructive",
  defaultFocus = "confirm",
  emphasis = "confirm",
  children,
  icon = "Trash2",
  size = "sm",
  busy = false,
  confirmDisabled = false,
  onConfirm,
  onCancel,
  finalFocus,
}: ConfirmDialogProps) {
  const footer = useRef<HTMLDivElement>(null);
  // Hold the words while the dialog closes. The caller clears its pending
  // state on confirm, so its copy turns into "Remove 0 tasks" (or another
  // case's text) in the same render that starts the close animation. The
  // dialog shows the last words it had while open. Set during render, the
  // adjust-state-on-a-prop-change pattern, like `Modal`'s opener capture.
  const live = { title, subject, body, note, confirmLabel, cancelLabel, icon };
  const [held, setHeld] = useState(live);
  if (open && JSON.stringify(held) !== JSON.stringify(live)) setHeld(live);
  const words = open ? live : held;
  const cancelVariant = emphasis === "cancel" ? "primary" : "secondary";
  const confirmAs = emphasis === "cancel" ? "secondary" : confirmVariant;
  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={words.title}
      icon={words.icon}
      size={size}
      // A confirmation paints above every overlay, including My Tasks'
      // hand-rolled `z-[80]` focus view it is often raised from (`LAYERS`).
      layer="alert"
      closeLabel={words.cancelLabel}
      finalFocus={finalFocus}
      initialFocus={() =>
        footer.current?.querySelector<HTMLElement>(
          defaultFocus === "cancel" ? "[data-cancel]" : "[data-confirm]",
        ) ?? true
      }
    >
      {/* A low screen scrolls the words, never the buttons (OB-16c). */}
      <div className="min-h-0 space-y-2 overflow-y-auto px-3 py-3">
        {words.subject ? (
          <p className="max-h-24 overflow-y-auto break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">
            &ldquo;{words.subject}&rdquo;
          </p>
        ) : null}
        <p className="whitespace-pre-line break-words text-xs text-foreground [overflow-wrap:anywhere]">{words.body}</p>
        {words.note ? (
          <p className="flex items-start gap-1.5 rounded-md border border-border bg-secondary/50 glass:border-transparent glass:rounded-lg px-2.5 py-2 text-[11px] text-muted-foreground">
            <Icon name="Info" className="mt-0.5 h-3 w-3 shrink-0" />
            <span>{words.note}</span>
          </p>
        ) : null}
        {children}
      </div>
      <div
        ref={footer}
        className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-3 py-2"
      >
        <Button
          variant={cancelVariant}
          size="sm"
          onClick={onCancel}
          disabled={busy}
          data-cancel=""
        >
          {words.cancelLabel}
        </Button>
        <Button
          variant={confirmAs}
          size="sm"
          icon={words.icon}
          loading={busy}
          disabled={confirmDisabled}
          onClick={onConfirm}
          data-confirm=""
        >
          {words.confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}
