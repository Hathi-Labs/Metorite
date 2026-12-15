/**
 * When the "Light or dark?" dialog opens (THEME-1, task 4966).
 *
 * The rule: ask only a member who never answered. Each of these counts as an
 * answer, and stops the question:
 *
 * - the server copy of the appearance has a mode (PKG-20);
 * - the "asked" marker of the email is in this browser
 *   (`MODE_ASKED_PREFIX` in `storage.ts`). It holds the answer, and a
 *   sign-out keeps it;
 * - the account has a saved mode in this browser. The saved mode holds only
 *   an answer of the member or a server copy, never a default (`scope.ts`).
 *
 * The question waits for the one server read (`startAppearanceSync`). The
 * read settles with a copy, with no copy, or with a 404 (the feature is off).
 * A failed read asks nothing in this page. So a close of the dialog can never
 * come before the read, and never writes over a saved server copy.
 *
 * Only a member who joined after the cut-over gets it (`defaultMode.ts`),
 * and only with the design refresh flag on. A founder answers on the sign-up
 * form, and that answer sets the marker, so a founder never sees it.
 * The Aroh form does not ask (task 6341). At the create, it records the mode
 * that the form shows as the founder's answer and sets the marker.
 *
 * Three states. `ThemeProvider` HOLDS the question at the bind when the
 * member may get it, then opens it or lets it go after the read.
 * `ModeQuestion` draws it and closes it. Held or open, it counts in the one
 * first sign-in signal (`setWelcomeOpen` in `lib/shell/welcomeSteps.ts`). So
 * the chat-first landing, the nudge and the guide wait, and nothing stacks
 * over it. `WelcomeDialog` waits too.
 *
 * Fence: `defaultMode.test.ts` ("the question").
 */

import { useSyncExternalStore } from "react";

import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { setWelcomeOpen } from "@/lib/shell/welcomeSteps";

import { asksModeQuestion } from "./defaultMode";
import { ownsScope } from "./scope";
import { markModeAsked, modeAskedHere, themeStorage } from "./storage";
import type { AppearanceRead } from "./syncAppearance";
import type { ThemeMode } from "./types";

type State = "closed" | "held" | "open";

let state: State = "closed";
/** The email that the question asks, while it is held or open. */
let asked: string | null = null;
const listeners = new Set<() => void>();

function set(next: State, email: string | null = asked): void {
  asked = next === "closed" ? null : email;
  if (state === next) return;
  state = next;
  setWelcomeOpen(next !== "closed", "mode");
  listeners.forEach((l) => l());
}

const emailOf = (email: string | null | undefined) => (email ?? "").trim().toLowerCase() || null;

/** The facts of the member that the decision reads. */
export type ModeAskFacts = {
  email: string | null | undefined;
  organizationId: string | null | undefined;
  joinedAt: string | null | undefined;
  /** The design refresh flag. Absent, the build's flag. */
  refresh?: boolean;
};

/**
 * True when the member may get the question, from what this browser knows
 * before the server read: the flag, the join date, the marker and the saved
 * mode. The read can still say no.
 */
export function mayAskModeQuestion(f: ModeAskFacts): boolean {
  const refresh = f.refresh ?? DESIGN_REFRESH;
  if (!asksModeQuestion(f.joinedAt, refresh)) return false;
  if (!ownsScope(f.email, f.organizationId)) return false;
  if (modeAskedHere(f.email)) return false;
  return themeStorage.getMode() === null;
}

/**
 * The longest hold. A read that hangs must not hold the first sign-in
 * dialog, the landing and the guide for ever. After it, this page asks
 * nothing, and the next load asks again.
 */
export const MODE_HOLD_MS = 10_000;

let holdTimer: ReturnType<typeof setTimeout> | null = null;

/**
 * At the bind: hold the question while the server read is out, when the
 * member may get it. Nothing opens yet. Only a held question can open.
 */
export function holdModeQuestion(f: ModeAskFacts): void {
  if (state !== "closed" || !mayAskModeQuestion(f)) return;
  set("held", emailOf(f.email));
  if (holdTimer) clearTimeout(holdTimer);
  holdTimer = setTimeout(() => {
    holdTimer = null;
    if (state === "held") set("closed");
  }, MODE_HOLD_MS);
}

/**
 * After the server read. A server copy with a mode is an answer. When the
 * browser has no saved mode, it saves the copy and shows it through
 * `setMode`. Otherwise it opens a HELD question for a member who never
 * answered. A failed read (`read` null) opens nothing, and nor does a
 * question that is not held. Returns true when the question is open.
 */
export function settleModeQuestion(
  f: ModeAskFacts,
  read: AppearanceRead | null,
  setMode: (mode: ThemeMode) => void,
): boolean {
  const refresh = f.refresh ?? DESIGN_REFRESH;
  const decide = (): boolean => {
    if (!refresh || !read || !ownsScope(f.email, f.organizationId)) return false;
    if (read.mode !== null) {
      // An answer from another device or an earlier page. The page shows a
      // default that is not saved, so the copy may still need to show.
      if (read.applied && themeStorage.getMode() === null) {
        themeStorage.setMode(read.mode);
        setMode(read.mode);
      }
      return false;
    }
    return mayAskModeQuestion({ ...f, refresh });
  };
  const ask = decide() && state !== "closed";
  if (ask) set("open", emailOf(f.email));
  else if (state === "held") set("closed");
  return ask;
}

/** The member answered `mode`, or closed the dialog on it. Record it in this browser. */
export function answerModeQuestion(mode: ThemeMode): void {
  if (asked) markModeAsked(asked, mode);
  set("closed");
}

/** Read once, outside React: is the dialog open? */
export function modeQuestionOpen(): boolean {
  return state === "open";
}

/** Read once, outside React: is the question held or open? */
export function modeQuestionPending(): boolean {
  return state !== "closed";
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Whether the dialog is open now. */
export function useModeQuestionOpen(): boolean {
  return useSyncExternalStore(subscribe, () => state === "open", () => false);
}

/** Whether the question is held or open now. `WelcomeDialog` waits for both. */
export function useModeQuestionPending(): boolean {
  return useSyncExternalStore(subscribe, () => state !== "closed", () => false);
}

/** Tests only. */
export function __resetModeQuestionForTests(): void {
  if (holdTimer) clearTimeout(holdTimer);
  holdTimer = null;
  state = "closed";
  asked = null;
  setWelcomeOpen(false, "mode");
  listeners.clear();
}
