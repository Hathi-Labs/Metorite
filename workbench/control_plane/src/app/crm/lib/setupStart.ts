// ── The decisions of the start panel and the Next steps (CRM-SET SET-2) ────
//
// Pure, so `__tests__/setupStart.test.tsx` holds each rule without a browser.
// The panel is a card in the page, never a modal and never a wizard. The setup
// itself is a chat, so every entry point opens the ONE assistant through
// `openAssistant` (AGENTS.md rule 10) with the same first message.

import { openAssistant } from "@/lib/shell/assistant";

import { IMPROVE_ASK, SETUP_ASK, type NextStep, type NextStepId } from "./moduleHelp";

/**
 * Does the start panel show? It needs the flag (`setup_chat` of `GET /crm/mode`),
 * a Native CRM, an admin (the apply route needs one), an empty CRM, and a member
 * who has not closed it. An answer that is still unread counts as "no", so the
 * panel never flashes in and out. An org off the flag sees nothing new.
 */
export function startPanelShown(a: {
  flag: boolean;
  mode: string | null;
  isAdmin: boolean;
  /** Total records, or `null` while the count is unread. */
  records: number | null;
  /** `crm_start_closed_at` of the member's layout, or `null` when never closed. */
  closedAt: string | null | undefined;
  /** True once the layout read answered. */
  known: boolean;
}): boolean {
  if (!a.flag || a.mode !== "native" || !a.isAdmin || !a.known) return false;
  if (a.closedAt) return false;
  return a.records === 0;
}

/**
 * Does the Next steps region show on CRM Home? It follows the same flag and the
 * same admin rule, and it shows while the CRM is still new (under ten records).
 * Each card goes away when the member puts it away.
 */
export function nextStepsShown(a: {
  flag: boolean;
  mode: string | null;
  isAdmin: boolean;
  /** Total records, or `null` while the count is unread. */
  records: number | null;
  /** True while the start panel shows. The setup comes first, and Next steps come after it. */
  panelOpen?: boolean;
}): boolean {
  if (!a.flag || a.mode !== "native" || !a.isAdmin || a.records === null || a.panelOpen) return false;
  return a.records < NEXT_STEPS_BELOW;
}

/** A CRM with this many records or more is no longer new, so "my first lead" would be wrong. */
export const NEXT_STEPS_BELOW = 10;

/** Open the ONE setup thread: a fresh chat in the assistant dock, with the first message. */
export function openSetupThread(): number | null {
  return openAssistant({ text: SETUP_ASK, fresh: true });
}

/** "Ask Mira to improve my setup": a fresh chat with the improve ask, never the first-setup ask. */
export function openImproveThread(): number | null {
  return openAssistant({ text: IMPROVE_ASK, fresh: true });
}

/** Ask the assistant for one next step. It joins the chat that is open. */
export function openNextStep(step: NextStep): number | null {
  return openAssistant({ text: step.ask });
}

// ── The cards that a member put away ───────────────────────────────────────
//
// A Next steps card is a hint, so the browser keeps its dismissal, per member
// and organization. The start panel is the one that waits on the server
// (`closeCrmStart`), because it decides what a new member sees first.

const STEPS_KEY = "metorite:crm-next-steps-away:";

export function awayKey(scope: string): string {
  return `${STEPS_KEY}${scope}`;
}

export function readAway(scope: string | null | undefined, store?: Pick<Storage, "getItem"> | null): NextStepId[] {
  if (!scope) return [];
  try {
    const s = store ?? (typeof window === "undefined" ? null : window.localStorage);
    const raw = s?.getItem(awayKey(scope));
    const list: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list.filter((x): x is NextStepId => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function writeAway(scope: string | null | undefined, ids: NextStepId[], store?: Pick<Storage, "setItem"> | null): void {
  if (!scope) return;
  try {
    const s = store ?? (typeof window === "undefined" ? null : window.localStorage);
    s?.setItem(awayKey(scope), JSON.stringify(ids));
  } catch {
    /* storage is off: the card shows again next visit */
  }
}

/** The cards that still show. */
export function visibleSteps(all: NextStep[], away: readonly NextStepId[]): NextStep[] {
  return all.filter((s) => !away.includes(s.id));
}
