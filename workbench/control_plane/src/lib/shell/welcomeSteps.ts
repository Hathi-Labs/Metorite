/**
 * The rules of the first sign-in dialog that need no React
 * (`components/WelcomeDialog.tsx`, `navigation_shell.md` §8.4). Pure, so
 * each rule is an assertion. Fence: `welcomeSteps.test.ts`.
 *
 * One small store joins them (WS-62 CF-2): whether the dialog is open NOW,
 * so the chat-first landing and the nudge can wait for it to close. Two
 * first sign-in dialogs write it, each under its own name: this dialog
 * ("welcome") and the THEME-1 question "Light or dark?" ("mode",
 * `lib/theme/modeQuestion.ts`). It reads open while either holds it.
 */

import { useSyncExternalStore } from "react";

import { setGuideHold } from "./guide";

/**
 * Whether the question dialog shows.
 *
 * ⚠️ Never while access resolves. Step 2 lists the apps the member holds,
 * and before access resolves that list is empty, so "Done" would save
 * `pins: []` and hide every app.
 */
export function layoutQuestionOpen(a: {
  navOn: boolean;
  asking: boolean;
  reopened: boolean;
  step: "ask" | "apps" | "invite";
  accessLoading: boolean;
}): boolean {
  return a.navOn && !a.accessLoading && (a.asking || a.reopened) && (a.step === "ask" || a.step === "apps");
}

/**
 * Whether step 2, "Choose the apps for your sidebar", is skipped (WS-62
 * CF-2, `chat_first_surface.md` §4.7). A phone has no sidebar, so with the
 * chat-first flag on the answer to step 1 writes the preset's default stars
 * and the dialog closes. Step 1 stays: it picks the brief's order too. A
 * desktop, or the flag off, keeps step 2 as before.
 */
export function skipsAppsStep(a: { chatFirst: boolean; phone: boolean }): boolean {
  return a.chatFirst && a.phone;
}

/**
 * The address with the founder's `?welcome=` mark taken out (OB-0). Every
 * other part of the address stays. The dialog writes it with
 * `history.replaceState`, which needs no server round trip. A
 * `router.replace` waited on one, so on a slow server no way out closed the
 * dialog.
 */
export function withoutWelcome(href: string, param = "welcome"): string {
  const url = new URL(href);
  url.searchParams.delete(param);
  return `${url.pathname}${url.search}${url.hash}`;
}

// ── Is the dialog open now? ──────────────────────────────────────────────────

/** Who holds the signal open. Each first sign-in dialog writes its own name. */
export type WelcomeHolder = "welcome" | "mode";

const _holders = new Set<WelcomeHolder>();
let _welcomeOpen = false;
const _welcomeListeners = new Set<() => void>();

/**
 * A dialog reports its open state here, on every change. `who` names the
 * dialog. The signal is open while any dialog holds it.
 */
export function setWelcomeOpen(holds: boolean, who: WelcomeHolder = "welcome"): void {
  if (holds) _holders.add(who);
  else _holders.delete(who);
  const open = _holders.size > 0;
  if (_welcomeOpen === open) return;
  _welcomeOpen = open;
  // The guide waits while the dialog is open and starts when it closes (GD-4).
  setGuideHold(open);
  _welcomeListeners.forEach((l) => l());
}

/** Read once, outside React. */
export function welcomeOpen(): boolean {
  return _welcomeOpen;
}

function subscribeWelcome(listener: () => void): () => void {
  _welcomeListeners.add(listener);
  return () => {
    _welcomeListeners.delete(listener);
  };
}
const getWelcome = () => _welcomeOpen;
const getServerWelcome = () => false;

/** Whether the first sign-in dialog, or the founder's welcome, is open now. */
export function useWelcomeOpen(): boolean {
  return useSyncExternalStore(subscribeWelcome, getWelcome, getServerWelcome);
}

/** Tests only. */
export function __resetWelcomeForTests(): void {
  _welcomeOpen = false;
  _holders.clear();
  _welcomeListeners.clear();
}
