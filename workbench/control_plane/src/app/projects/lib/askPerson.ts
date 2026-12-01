/**
 * The form "Wait on someone" (WS-AP AP-9a, `waiting_on_me.md` §6.2 and §6.5).
 *
 * The pure rules live here, and `components/WaitOnSomeone.tsx` draws them. The
 * send goes through the ONE ask route (`POST /projects/tasks/{id}/asks`) and
 * the withdraw through `POST /projects/asks/{id}/withdraw`. Nobody who asks is
 * named in the body: the session is the asker (R5).
 *
 * Each refusal of §6.5 has its text here. The text says what happened and what
 * to do next.
 */

import { productName } from "@/lib/brand";

/** The server's `QUESTION_MAX`. */
export const QUESTION_MAX = 140;
/** The server's `LABEL_MAX`. */
export const CHOICE_MAX = 80;
export const CHOICES_MIN = 2;
export const CHOICES_LIMIT = 3;

export const ASK_COPY = {
  heading: "Wait on someone",
  who: "Who",
  need: "Need",
  needHint: "140 characters at most.",
  choices: "Choices (optional, 2 or 3)",
  addChoice: "Add a choice",
  due: "By when (optional)",
  send: "Send",
  cancel: "Cancel",
  withdraw: "Withdraw",
  personal: "Move it to a project to ask someone",
  move: "Move to project…",
} as const;

export interface AskDraft {
  addressee: string;
  question: string;
  /** Free text of each choice. Blank rows are dropped. */
  choices: readonly string[];
  /** `YYYY-MM-DD` from a date input, or an empty string. */
  due: string;
}

export const EMPTY_DRAFT: AskDraft = { addressee: "", question: "", choices: [], due: "" };

/** The end of a day in the member's own zone, as a moment with a zone. */
export function dueAt(day: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day.trim());
  if (!m) return null;
  const end = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 23, 59, 0);
  return Number.isNaN(end.getTime()) ? null : end.toISOString();
}

/** The choices that carry text. */
export function keptChoices(choices: readonly string[]): string[] {
  return choices.map((c) => c.trim()).filter(Boolean);
}

/** The reason the draft cannot send yet, or `null` when it can. */
export function draftProblem(draft: AskDraft): string | null {
  if (!draft.addressee.trim().includes("@")) return "Pick the person to ask.";
  if (draft.addressee.trim().startsWith("agent:")) return "Pick a person. An agent takes no ask.";
  const q = draft.question.trim();
  if (!q) return "Write what you need.";
  if (q.length > QUESTION_MAX) return `Keep the need to ${QUESTION_MAX} characters.`;
  const kept = keptChoices(draft.choices);
  if (kept.length === 1) return `Give ${CHOICES_MIN} or ${CHOICES_LIMIT} choices, or none.`;
  if (kept.length > CHOICES_LIMIT) return `Give ${CHOICES_MIN} or ${CHOICES_LIMIT} choices, or none.`;
  if (kept.some((c) => c.length > CHOICE_MAX)) return `Keep each choice to ${CHOICE_MAX} characters.`;
  if (draft.due.trim() && dueAt(draft.due) === null) return "The date is not valid.";
  return null;
}

export interface AskBody {
  addressee: string;
  question: string;
  choices?: { key: string; label: string }[];
  due_at?: string;
}

/** The body of the one ask route. Nobody who asks is named in it. */
export function askBody(draft: AskDraft): AskBody {
  const body: AskBody = {
    addressee: draft.addressee.trim(),
    question: draft.question.trim(),
  };
  const kept = keptChoices(draft.choices);
  if (kept.length >= CHOICES_MIN) {
    body.choices = kept.map((label, i) => ({ key: `c${i + 1}`, label }));
  }
  const due = dueAt(draft.due);
  if (due) body.due_at = due;
  return body;
}

/** The code and the message of a refusal, from the gateway's `detail`. */
export function refusalOf(detail: unknown): { code: string; message: string } {
  if (detail && typeof detail === "object") {
    const rec = detail as { error?: unknown; message?: unknown };
    return {
      code: typeof rec.error === "string" ? rec.error : "",
      message: typeof rec.message === "string" ? rec.message : "",
    };
  }
  return { code: "", message: typeof detail === "string" ? detail : "" };
}

/** The text of each refusal of §6.5, and the next step. */
export function askFailure(status: number | undefined, detail: unknown): string {
  const { code, message } = refusalOf(detail);
  if (status === 422 && code === "addressee_cannot_open") {
    return "This person cannot open the task. Share the project with them first.";
  }
  if (status === 422 && code === "self_ask") return "You cannot ask yourself. Pick someone else.";
  if (status === 409 && code === "ask_open") {
    return "You already wait on this person here. Wait for the answer, or withdraw the ask first.";
  }
  if (status === 429) return "You asked enough people today. Try again tomorrow.";
  if (status === 422 && code === "bad_due") return "Pick a day that is ahead, and not too far away.";
  if (status === 422 && code === "bad_choices") {
    return `Give ${CHOICES_MIN} or ${CHOICES_LIMIT} choices, or none.`;
  }
  if (status === 403) return `A person asks a person. Send this ask from ${productName()}, not from an agent.`;
  if (status === 404) return "This task is not open to you now. Reload the page.";
  if (status === 422 && message) return message;
  return "Could not send the ask. Your text is still here. Try again.";
}

/** The failure copy of a withdraw. */
export function withdrawFailure(status: number | undefined, detail: unknown): { text: string; reload: boolean } {
  if (status === 409) {
    return { text: "This ask has an answer or is closed. The card shows it now.", reload: true };
  }
  if (status === 404) {
    return { text: "This ask is not yours, or it no longer exists.", reload: true };
  }
  void detail;
  return { text: "Could not withdraw the ask. Try again.", reload: false };
}

/**
 * The form and its button draw only when the person ask is on for the org
 * (`asks` is a list) AND the host wired the form (it passes `waitRequest`).
 * My Tasks passes nothing, so a personal task there never offers a form whose
 * refusal gives the wrong next step.
 */
export function canOfferAsk(asks: readonly unknown[] | null, waitRequest: number | undefined): boolean {
  return asks !== null && waitRequest !== undefined;
}

/** A withdraw cannot be undone, so it asks first (DESIGN_SYSTEM M5). */
export function withdrawConfirm(name: string): { title: string; body: string } {
  const who = name || "this person";
  return {
    title: "Withdraw this ask?",
    body: `${who} stops seeing it. This cannot be undone. Ask again if you still need an answer.`,
  };
}

/** The part of an element that the focus rules read. A test passes a fake. */
export interface Focusable {
  isConnected: boolean;
  focus: (options?: FocusOptions) => void;
  tagName?: string;
}

/**
 * AP-9c (P1-4): the control that opened the form, or `null`. The page body
 * opens nothing, so it is never the opener. An element that cannot take the
 * focus back is not one either.
 */
export function openerOf(el: unknown): Focusable | null {
  if (!el || typeof (el as Partial<Focusable>).focus !== "function") return null;
  const tag = String((el as Partial<Focusable>).tagName ?? "").toUpperCase();
  if (tag === "BODY" || tag === "HTML") return null;
  return el as Focusable;
}

/**
 * AP-9c repair (F2): a second `W` while the form is open keeps the first
 * opener. Only a closed form takes a new one.
 */
export function keepOpener(formOpen: boolean, current: Focusable | null, from: unknown): Focusable | null {
  return formOpen && current ? current : openerOf(from);
}

/** The parts of an element and a document that `openerReachable` reads. */
export interface Placed {
  getBoundingClientRect: () => { left: number; top: number; width: number; height: number };
  contains: (other: unknown) => boolean;
}

/**
 * AP-9c repair: true when a person can see the opener now. At 390 px and in
 * the full card the panel covers the board, so the element on top at the
 * centre of the opener is not the opener. Then the focus must not go behind
 * the panel.
 */
export function openerReachable(
  el: Placed,
  topAt: (x: number, y: number) => unknown,
): boolean {
  const box = el.getBoundingClientRect();
  if (box.width <= 0 || box.height <= 0) return false;
  const top = topAt(box.left + box.width / 2, box.top + box.height / 2);
  return top != null && (top === el || el.contains(top));
}

/**
 * AP-9c (P1-4): give the focus back after Cancel or Send. The opener gets it
 * when it is still on the page and a person can see it. Else the "Wait on
 * someone" button gets it, so the focus never falls to the page body, and
 * never goes behind a panel that covers the opener. Returns the element that
 * got it.
 */
export function focusAfterClose(
  opener: Focusable | null,
  fallback: Focusable | null,
  reachable: (el: Focusable) => boolean = () => true,
): Focusable | null {
  const target =
    opener?.isConnected && reachable(opener) ? opener : fallback?.isConnected ? fallback : null;
  target?.focus({ preventScroll: false });
  return target;
}

/**
 * AP-9c repair (F4): the page asks the open card for the form with a number
 * that only grows. The card takes it once, and the page then drops it. So a
 * new card for the same task (a switch between side and full) opens nothing.
 */
export interface WaitRequest {
  taskId: string;
  n: number;
}

/** The request after `W` or the menu: the next number of the page. */
export function nextWaitRequest(seq: { current: number }, taskId: string): WaitRequest {
  seq.current += 1;
  return { taskId, n: seq.current };
}

/** The request after the card took number `n`: gone, unless a newer one came. */
export function takenWait(cur: WaitRequest | null, n: number): WaitRequest | null {
  return cur && cur.n <= n ? null : cur;
}
