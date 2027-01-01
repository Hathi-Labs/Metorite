/**
 * The question before this browser changes its account (task 7249).
 *
 * A switch and a sign-out load another page, so typed text that is not saved goes
 * away. Each act asks here FIRST, before its cover and before any request:
 *
 * - "Stay": the act does not run. The account and the text stay as they are.
 * - "Leave": the act runs, and the browser does not ask a second time
 *   (`leaveAgreed`, which `useLeaveGuard` reads).
 *
 * A form says that it holds unsaved text with `onUnsaved`. `useLeaveGuard` does that
 * for each form that uses it. `components/AccountLeaveQuestion.tsx` draws the one
 * dialog, and the shell mounts it.
 *
 * ⚠️ **A fault here never blocks a sign-out.** With no dialog on the page, and after
 * a form whose check throws, the act runs. The browser's own question
 * (`beforeunload`) is then the backstop.
 *
 * Fence: `accountQuestion.test.ts`.
 */

import { accountHasLeft } from "@/lib/accountLeave";

const forms = new Set<() => boolean>();
const listeners = new Set<() => void>();
/** The dialogs on the page. More than one only during a remount. */
let hosts = 0;
let waiting: ((leave: boolean) => void) | null = null;
/** When the member chose "Leave", or null. */
let agreedAt: number | null = null;
/**
 * How long a "Leave" counts. An act that never answers, such as a sign-out with no
 * network, keeps the page here with its text, so the browser must ask again. After the
 * page left its account it counts until the page is gone, because nothing can stay then.
 */
export const LEAVE_MS = 10_000;

const tell = () => {
  for (const listener of [...listeners]) listener();
};

/** A form that can hold unsaved text. *check* is true while it does. Returns the unsubscribe. */
export function onUnsaved(check: () => boolean): () => void {
  forms.add(check);
  return () => {
    forms.delete(check);
  };
}

/** True when a form on this page holds text that is not saved. */
export function hasUnsaved(): boolean {
  return [...forms].some((check) => {
    try {
      return check();
    } catch {
      return false; // a fault must not hold the member on this account
    }
  });
}

/** The member chose "Leave" just now, so the page asks nothing more on its way out. */
export function leaveAgreed(): boolean {
  return agreedAt !== null && (accountHasLeft() || Date.now() - agreedAt < LEAVE_MS);
}

/** The act did not take the page away, so the next one asks again. */
export function takeBackLeave(): void {
  agreedAt = null;
}

/**
 * True when the member may leave the account. A second ask during the question answers
 * false. After a "Leave" there is no second question, because the first act goes on and
 * "Stay" could not stop it.
 */
export function askToLeave(): Promise<boolean> {
  if (waiting) return Promise.resolve(false);
  if (leaveAgreed() || hosts === 0 || !hasUnsaved()) return Promise.resolve(true);
  return new Promise((resolve) => {
    waiting = resolve;
    tell();
  });
}

/** The answer of the member. */
export function answerLeave(leave: boolean): void {
  const resolve = waiting;
  if (!resolve) return;
  waiting = null;
  agreedAt = leave ? Date.now() : null;
  tell();
  resolve(leave);
}

/**
 * Ask, then run *act*. False when the member stays, and then nothing ran. An act that
 * answers false or throws did not take the page away, so the next one asks again.
 */
export async function leaveFirst(act: () => Promise<unknown>): Promise<boolean> {
  if (!(await askToLeave())) return false;
  try {
    if ((await act()) === false) takeBackLeave();
    return true;
  } catch (e) {
    takeBackLeave();
    throw e;
  }
}

/** For the dialog: is the question open? */
export const questionOpen = (): boolean => waiting !== null;

export function onQuestion(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The dialog is on the page. Its unmount answers "Stay", so no act waits for ever. */
export function mountQuestion(): () => void {
  hosts += 1;
  return () => {
    hosts -= 1;
    if (hosts === 0) answerLeave(false);
  };
}
