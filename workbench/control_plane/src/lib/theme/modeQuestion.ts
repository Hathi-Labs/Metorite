/**
 * Is the "Light or dark?" question open now (THEME-1, task 4966)?
 *
 * `ThemeProvider` opens it at the first sign-in of a new member who has no
 * saved mode and no sign-up answer. That is an invited member, because a
 * founder answers on the sign-up form. `ModeQuestion` draws it and closes
 * it. `WelcomeDialog` waits while it is open, so two dialogs never stack.
 */

import { useSyncExternalStore } from "react";

let open = false;
const listeners = new Set<() => void>();

function set(next: boolean): void {
  if (open === next) return;
  open = next;
  listeners.forEach((l) => l());
}

/** Ask the question. */
export function openModeQuestion(): void {
  set(true);
}

/** The member answered or closed it. */
export function closeModeQuestion(): void {
  set(false);
}

/** Read once, outside React. */
export function modeQuestionOpen(): boolean {
  return open;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Whether the question is open now. */
export function useModeQuestionOpen(): boolean {
  return useSyncExternalStore(subscribe, () => open, () => false);
}

/** Tests only. */
export function __resetModeQuestionForTests(): void {
  open = false;
  listeners.clear();
}
