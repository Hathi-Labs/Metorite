"use client";

/**
 * `SaveMark`: the result of a save, next to its field (`DESIGN_SYSTEM.md`
 * §12 and M7, CRM-U17b-1).
 *
 *     const save = useAction();
 *     <Checkbox … onChange={() => void save.run({ … })} />
 *     <SaveMark action={save} />
 *
 * The states, from `saveMarkView`:
 *
 * - **Nothing** while the mark is idle, and for the first 300 ms of a write
 *   (M2). `useAction` holds that delay.
 * - **"Saving…"** with the spinner, after 300 ms.
 * - **"Saved ✓"**, with **Undo** when the write is reversible. Then the mark
 *   fades out with `--motion-duration` (§4b Confirm). Under reduced motion
 *   the words go at once.
 * - **The reason of a failure**, with **Try again**. It stays until the next
 *   act.
 *
 * The words sit in one `role="status"` region (`aria-live="polite"`), so a
 * screen reader hears each change and the focus stays where it was. The mark
 * keeps one width in every state, so the row beside it never moves (M1).
 * Each state is at least 24 px tall, and so is each button (WCAG 2.5.8
 * target size). That is 24 px at the default density. At compact density
 * the root font is smaller, so `min-h-6` (rem) gives about 21 px. The repo
 * has no px idiom for a floor that ignores density, and the SaveMark buttons
 * sit apart, so the WCAG spacing exception covers them.
 *
 * **The failed state grows with its reason.** The reason wraps inside the
 * width, and Try again goes under it. `failureWords` lets up to 300
 * characters through, so the mark clamps the reason to four lines
 * (`line-clamp-4`): about 88 px with the button at the default density.
 * The `title` and the live region keep the full words, because the clamp
 * hides text only from the eye. A hidden reason is worse than a taller row.
 * So a screen that shows a SaveMark never fixes the row height: it lets the
 * row grow, or it keeps room for a long reason.
 *
 * The text is `text-xs`, a rem step, so it follows the member's density.
 * `text-[11px]` is a px step and would not.
 *
 * **Focus.** Undo and Try again leave the mark after a click, because the
 * mark moves on to "Saving…". When the pressed button had the focus, the
 * click moves the focus to the mark itself (`tabIndex={-1}`), so it does not
 * fall to the page. The mark never takes the focus at any other time, and it
 * is not in the Tab order. The mark is not a control, so it draws no focus
 * ring (`outline-none` and no ring). A ring round an empty box reads as a
 * text field. The Undo and Try again buttons keep the ring of `cc-control`.
 *
 * ⚠️ One action has one label (§10). A failed act offers **"Try again"**,
 * the words that end each failure sentence ("That did not work. Try again.").
 *
 * Fence: `src/components/ui/SaveMark.test.ts`.
 */

import { useRef } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import type { ActionResult, ActionState } from "@/lib/useAction";

/** The label of the button on a failure. One label for one act (§10). */
export const TRY_AGAIN_LABEL = "Try again";
export const SAVING_WORDS = "Saving…";
export const SAVED_WORDS = "Saved ✓";
export const UNDO_LABEL = "Undo";

/**
 * Should a click move the focus to the mark? Only when the pressed button
 * had it, so the mark never takes the focus from somewhere else.
 */
export function keepsFocus(button: unknown, active: unknown): boolean {
  return button != null && button === active;
}

/** One width for every state (M1). The caller may pass another width class. */
export const SAVE_MARK_WIDTH = "w-48";

export type SaveMarkKind = "none" | "saving" | "saved" | "failed";

export interface SaveMarkView {
  kind: SaveMarkKind;
  text: string;
  /** False while the mark fades out, or before 300 ms. */
  visible: boolean;
  /** The one button the mark offers now. */
  button: "undo" | "retry" | null;
  tone: "muted" | "success" | "danger";
}

export type SaveMarkInput = Pick<ActionState, "phase" | "pending" | "error" | "saved" | "canUndo">;

/** The state of the mark. Pure, so a test reaches every rule with no DOM. */
export function saveMarkView(s: SaveMarkInput): SaveMarkView {
  if (s.phase === "failed") {
    return { kind: "failed", text: s.error ?? "", visible: true, button: "retry", tone: "danger" };
  }
  if (s.phase === "running") {
    return s.pending
      ? { kind: "saving", text: SAVING_WORDS, visible: true, button: null, tone: "muted" }
      : { kind: "none", text: "", visible: false, button: null, tone: "muted" };
  }
  if (s.phase === "done") {
    return { kind: "saved", text: SAVED_WORDS, visible: true, button: s.canUndo ? "undo" : null, tone: "success" };
  }
  // Idle after a save: the words stay in place at no opacity, so they fade.
  if (s.saved) return { kind: "saved", text: SAVED_WORDS, visible: false, button: null, tone: "success" };
  return { kind: "none", text: "", visible: false, button: null, tone: "muted" };
}

const TONE: Record<SaveMarkView["tone"], string> = {
  muted: "text-muted-foreground",
  success: "text-success",
  danger: "text-destructive",
};

/** The fade reads the §4 motion tokens, and only under no reduced motion. */
const FADE =
  "motion-safe:transition-opacity motion-safe:duration-[var(--motion-duration)] motion-safe:ease-[var(--motion-easing)]";

export interface SaveMarkProps {
  action: SaveMarkInput & {
    undoLabel?: string | null;
    undo?: () => Promise<ActionResult<unknown>> | void;
    /** Null: the same act would be refused again, so no "Try again" shows. */
    retry?: (() => Promise<ActionResult<unknown>> | void) | null;
  };
  /** Layout only. A width class here replaces `SAVE_MARK_WIDTH`. */
  className?: string;
}

export default function SaveMark({ action, className }: SaveMarkProps) {
  const view = saveMarkView(action);
  const markRef = useRef<HTMLSpanElement>(null);
  const press = (event: React.MouseEvent<HTMLButtonElement>, act?: (() => unknown) | null) => {
    const button = event.currentTarget;
    const hadFocus = keepsFocus(button, button.ownerDocument.activeElement);
    void act?.();
    if (hadFocus) markRef.current?.focus();
  };
  const width = className && /(?:^|\s)w-/.test(className) ? "" : SAVE_MARK_WIDTH;
  return (
    <span
      ref={markRef}
      tabIndex={-1}
      data-save-mark={view.kind}
      className={`inline-flex min-h-6 max-w-full shrink-0 flex-wrap items-center gap-x-1.5 text-xs outline-none ${width} ${className ?? ""}`}
    >
      <span
        role="status"
        aria-live="polite"
        className={`inline-flex min-w-0 items-center gap-1 break-words ${TONE[view.tone]} ${FADE} ${view.visible ? "opacity-100" : "opacity-0"}`}
      >
        {view.visible && view.kind === "saving" ? <Icon name="Loader2" size={12} className="animate-spin" /> : null}
        <span
          aria-hidden={view.visible ? undefined : true}
          title={view.kind === "failed" ? view.text : undefined}
          className={view.kind === "failed" ? "line-clamp-4" : undefined}
        >
          {view.text}
        </span>
      </span>
      {view.button === "undo" ? (
        <Button
          type="button"
          variant="text"
          size="none"
          layout="inline-flex items-center"
          className="min-h-6 shrink-0 text-xs underline"
          title={action.undoLabel ? `Undo ${action.undoLabel}` : undefined}
          onClick={(event) => press(event, action.undo)}
        >
          {UNDO_LABEL}
        </Button>
      ) : null}
      {view.button === "retry" && action.retry !== null ? (
        <Button
          type="button"
          variant="text"
          size="none"
          layout="inline-flex items-center"
          className="min-h-6 shrink-0 text-xs underline"
          onClick={(event) => press(event, action.retry)}
        >
          {TRY_AGAIN_LABEL}
        </Button>
      ) : null}
    </span>
  );
}
