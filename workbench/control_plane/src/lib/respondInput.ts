/**
 * The one POST that answers a parked HITL tool: `/api/agent/respond-input`.
 *
 * Every blocking card (a confirmation, a question, an ask_user prompt, a
 * blocking generative UI) answers through here, so the rule for a failure
 * lives in one place:
 *
 * - `ok`: the server took the answer.
 * - `retry`: a network fault or a 5xx. The tool may still be waiting, so
 *   the caller restores the card and the member can try again.
 * - `retry` also holds for a 400 or a 422 (#916): the server refused THIS
 *   answer, and the member can change it (a row, a value). The card stays
 *   open with the reason beside its buttons.
 * - `drop`: any other 4xx. 409 says no question waits on that id, 403 says
 *   this member cannot answer it, and 401 says the session ended. A restored
 *   card fails the same way on every click. That loop is what the member saw
 *   on 2026-10-06.
 * - A 409 `run_restarted` is a `drop` that carries `resend`: the run that
 *   asked died with an app update, and the gateway hands back the question
 *   and the answer as one message. The caller sends THAT, not the bare
 *   answer, so the next run knows what was asked (incident 2026-10-09).
 *   A card whose run PARKED (WS-51 S2) comes back the same way.
 * - A 409 `answer_in_other_account` (WS-51 S2) is a `retry` that carries
 *   `otherAccount`: this tab drew the card for one account, and the browser
 *   is now signed in to another. The route refused it before the gateway, so
 *   nothing reached the other org. The caller keeps the card and says
 *   "Switch to <account> to answer".
 * - A 409 `answered_once` (HRD-16) is `answered`: a run already took an
 *   answer for this card, from another device or a double tap. The card
 *   leaves and says that someone answered it. The caller sends nothing,
 *   never the answer as a message and never a new run (owner decision,
 *   2026-11-23). A plain 409 stays a `drop`.
 * - Task 4036: the 409 `answered_once` says `by_you` (`answeredBy`). The
 *   typed words go back to the composer only when ANOTHER member answered
 *   (`answeredGivesBack`). A phone that lost the response to its own answer
 *   keeps them out, because a send of them would act a second time.
 * - Task 5642: a Send on a parked email card acts on that card once. The 200
 *   carries `card` (`cardDoneOf`). A 409 `card_act` (`cardActOf`) is
 *   `answered`: this press sent nothing, and the caller sends nothing again.
 *   Both go to the caller as `card`, so the card's line says "Sent 14:05".
 *
 * Fences: `src/lib/confirmationQueue.test.ts` ("the answer POST") and
 * `src/lib/respondInput.test.ts` (the other account).
 */

import { restartedCardDisplay, restartedCardMessage } from "@/lib/chatRecovery";
import type { CardAnswer } from "@/lib/cardAnswer";
import { cardActOf, cardDoneOf, type CardActResult } from "@/lib/cardSend";
import { CHAT_REFUSAL_WORDS, RUN_ERROR_WORDS, forwardedThreadOf, hiddenReplyOf, runCapFromRaw } from "@/lib/runErrors";
import { productName } from "@/lib/brand";

export type RespondOutcome = "ok" | "drop" | "retry" | "answered";

/**
 * RESUME-3a: a late Approve that started a continuation run (RESUME-2a, the
 * 200 `{ok, resumed: true, threadId, runId}`). The run is new, with its own
 * reply row at the end of the chat (case B). `messageId` names that row when
 * the server sends it.
 *
 * RESUME-3b: `sameReply` is true when the run goes on in the parked reply,
 * under the parked run's id (case A of RESUME-2b). `messageId` then names the
 * parked reply. A late decline never takes case A, and its 200 has neither.
 */
export interface ResumedRun {
  runId: string;
  threadId: string;
  messageId?: string;
  sameReply?: true;
}

/** The outcome, plus the message to send instead when the run restarted. */
export interface RespondResult {
  outcome: RespondOutcome;
  resend: string | null;
  /** The continuation run that the answer started (RESUME-3a). The chat
   *  sends no envelope and draws no notice for it. */
  resumed?: ResumedRun | null;
  /** What the member sees for `resend`: the answered card (owner report,
   *  2026-10-13). Null for an old gateway, and the chat then parses the
   *  envelope (`lib/cardAnswer.ts`). */
  display?: CardAnswer | null;
  /** The account that drew the card, when the browser is signed in to
   *  another one now (WS-51 S2). The answer was not sent. */
  otherAccount?: string | null;
  /** Why the answer did not land, in plain words, for the card to show
   *  beside its buttons (UXD-3). Absent on `ok` and on a resend. */
  reason?: string;
  /** Who gave the answer that a run took, on `answered` (task 4036).
   *  Absent when the gateway names nobody. */
  answeredBy?: AnsweredBy;
  /** Task 5642: what became of a Send on a parked email card. On `ok` the
   *  mail went or the draft saved, and on `answered` this press sent nothing. */
  card?: CardActResult;
}

export interface RespondInputBody {
  request_id: string;
  answer: string;
  was_freeform: boolean;
  /** Lets the gateway route the answer to the worker that owns the parked
   *  run (P1-2 cross-worker control bus). */
  thread_id: string;
  /** The account this tab drew the card for (WS-51 S2). The route refuses
   *  the answer when the browser is signed in to another account now. */
  as?: string | null;
  /** The member's "Not now" (`lib/declineAnswer.ts`). `answer` is then
   *  empty, and the run goes on without one. */
  declined?: boolean;
}

/**
 * The route's refusal for a malformed decline, or null to go on. `declined`
 * must be a boolean, and a decline carries no answer. The gateway checks the
 * same (`UserInputResponseRequest`), so this only saves it the trip.
 */
export function malformedDecline(declined: unknown, answer: string): Response | null {
  if (declined === undefined || declined === false) return null;
  if (declined === true && !answer.trim()) return null;
  return new Response(
    JSON.stringify({ error: "A declined card carries no answer, and declined is true or false." }),
    { status: 400, headers: { "Content-Type": "application/json" } },
  );
}

/**
 * The route's refusal for an answer from a tab whose account is no longer the
 * signed-in one, or null to go on (WS-51 S2). `drawnFor` can only refuse,
 * never grant: the gateway still checks the room under the session's tenant.
 */
export function otherAccountRefusal(
  drawnFor: string | null | undefined,
  signedInAs: string,
): Response | null {
  const want = (drawnFor ?? "").trim().toLowerCase();
  if (!want || want === signedInAs.trim().toLowerCase()) return null;
  return new Response(
    JSON.stringify({ detail: { error: "answer_in_other_account", account: drawnFor } }),
    { status: 409, headers: { "Content-Type": "application/json" } },
  );
}

/** The account named by a 409 `answer_in_other_account`, or null. */
export function otherAccountOf(body: string): string | null {
  try {
    const d = (JSON.parse(body) as { detail?: { error?: unknown; account?: unknown } })?.detail;
    if (d && d.error === "answer_in_other_account" && typeof d.account === "string" && d.account) {
      return d.account;
    }
  } catch {
    /* not the route's JSON */
  }
  return null;
}

/** True for the gateway's 409 `answered_once` body (HRD-16). */
export function answeredOnceOf(body: string): boolean {
  try {
    const d = (JSON.parse(body) as { detail?: { error?: unknown } })?.detail;
    return !!d && typeof d === "object" && d.error === "answered_once";
  } catch {
    return false;
  }
}

/** What the member reads when someone answered the card first (HRD-16). */
export const ANSWERED_ONCE_TEXT = "Someone already answered this. Your answer was not sent.";

/** What the member reads when a run already took their own answer (task 4036). */
export const ANSWERED_BY_YOU_TEXT = "You already answered this. Your answer was not sent again.";

/**
 * Who gave the answer that a run took (task 4036): `you` is this member,
 * `other` is another member, and null is not known (an old gateway, or a
 * mark with no responder).
 */
export type AnsweredBy = "you" | "other" | null;

/** Who answered, from a 409 `answered_once` body. Only a JSON boolean counts. */
export function answeredByOf(body: string): AnsweredBy {
  try {
    const d = (JSON.parse(body) as { detail?: { error?: unknown; by_you?: unknown } })?.detail;
    if (!d || typeof d !== "object" || d.error !== "answered_once") return null;
    if (d.by_you === true) return "you";
    if (d.by_you === false) return "other";
  } catch {
    /* not the gateway's JSON */
  }
  return null;
}

/**
 * True when the typed words go back to the composer after `answered` (task
 * 4036). Only another member's answer gives them back: the member's own
 * words were never acted on. When this member answered, or nobody is known,
 * the words stay out, because a send of them could act a second time.
 */
export function answeredGivesBack(by: AnsweredBy | undefined): boolean {
  return by === "other";
}

/** The detail text of a gateway refusal, if it holds a plain one. */
function refusalDetail(body: string): string | null {
  try {
    const j = JSON.parse(body) as { detail?: unknown; error?: unknown };
    for (const v of [j.detail, j.error]) {
      if (typeof v === "string" && v.trim() && v.length <= 200) return v.trim();
    }
  } catch {
    /* not JSON */
  }
  return null;
}

/**
 * Why an answer did not land, in words the member can act on (UXD-3). A
 * retry names the next step. A refusal says what to change. Nothing goes
 * only to the console.
 */
export function respondFailureText(status: number | undefined, body = ""): string {
  if (status === undefined) return `${productName()} could not be reached. Check the connection, then try again.`;
  if (status >= 500) return "The server could not take the answer. Try again.";
  const cardAct = status === 409 ? cardActOf(body) : null;
  if (cardAct) return cardAct.message ?? "Nothing was sent. Ask the assistant to draft it again.";
  if (status === 409 && answeredOnceOf(body)) {
    return answeredByOf(body) === "you" ? ANSWERED_BY_YOU_TEXT : ANSWERED_ONCE_TEXT;
  }
  // Task 4731 (WB-45): a late Approve in a thread that holds a forwarded
  // WhatsApp turn. No web run starts there, so the words name the way out.
  if (status === 409 && forwardedThreadOf(body)) return RUN_ERROR_WORDS.forwarded_thread.body;
  if (status === 409) return "Nothing waits on this answer now. The run ended, or someone answered it.";
  if (status === 403 && hiddenReplyOf(body)) return CHAT_REFUSAL_WORDS.hiddenReply.body;
  if (status === 403) return "You cannot answer this request. Ask its owner to answer it.";
  if (status === 401) return "Your session ended. Sign in again, then answer.";
  const detail = refusalDetail(body);
  return detail ? `The server refused the answer: ${detail}` : "The server refused the answer.";
}

/**
 * The continuation run of a 2xx body, or null (RESUME-3a). Only `resumed:
 * true` with a run id and a thread id that are strings counts. Any other
 * body is a plain `ok`, as before.
 */
export function resumedOf(body: string): ResumedRun | null {
  try {
    const j = JSON.parse(body) as {
      resumed?: unknown; runId?: unknown; threadId?: unknown; messageId?: unknown; sameReply?: unknown;
    };
    if (!j || j.resumed !== true) return null;
    if (typeof j.runId !== "string" || !j.runId || typeof j.threadId !== "string" || !j.threadId) return null;
    return {
      runId: j.runId,
      threadId: j.threadId,
      ...(typeof j.messageId === "string" && j.messageId ? { messageId: j.messageId } : {}),
      // RESUME-3b: only the JSON `true` counts. Any other value is case B.
      ...(j.sameReply === true ? { sameReply: true as const } : {}),
    };
  } catch {
    return null;
  }
}

/**
 * Why the run cap refused a continuation (RESUME-3a, §4.12.4 item 5), or
 * null when the body is no `too_many_runs` refusal. The card stays, and the
 * member answers it again.
 */
export function runCapAnswerReason(status: number, body: string): string | null {
  if (status !== 429) return null;
  const cap = runCapFromRaw(body);
  if (!cap) return null;
  const limit = cap.limit > 0 ? String(cap.limit) : "too many";
  const count = limit === "1" ? "1 assistant" : `${limit} assistants`;
  return `You have ${count} running. Wait for one to finish or stop one, then answer the card again.`;
}

/**
 * What a failed POST means. `status` is undefined for a network fault.
 * A network fault, a 5xx, a 400 and a 422 keep the card (`retry`). A 409
 * `answered_once` is `answered`: someone answered the card, so nothing sends
 * again (HRD-16). Any other 4xx (401, 403, 404, a plain 409) drops it,
 * because a click cannot fix those.
 */
export function respondFailure(status: number | undefined, body = ""): "retry" | "drop" | "answered" {
  if (status === undefined) return "retry";
  if (status === 400 || status === 422) return "retry";
  if (status === 409 && answeredOnceOf(body)) return "answered";
  // Task 5642: a refused act of an email card. A resend could send the mail.
  if (status === 409 && cardActOf(body)) return "answered";
  return status >= 500 ? "retry" : "drop";
}

/**
 * True when a card sends its answer as a chat message after this outcome.
 * Only a `drop` does: a stale card whose run ended, so the answer is never
 * lost. `answered` (HRD-16) never does, because a run already took an answer
 * for that card, and a resend would act twice. Every card kind in the chat
 * asks this, so one rule holds for all of them.
 */
export function resendsAnswer(outcome: RespondOutcome | "resent"): boolean {
  return outcome === "drop";
}

export async function sendRespondInput(
  body: RespondInputBody,
  fetchFn: typeof fetch = fetch,
): Promise<RespondOutcome> {
  return (await sendRespondInputResult(body, fetchFn)).outcome;
}

export async function sendRespondInputResult(
  body: RespondInputBody,
  fetchFn: typeof fetch = fetch,
): Promise<RespondResult> {
  let res: Response;
  try {
    res = await fetchFn("/api/agent/respond-input", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      // A held REJECT can go out on `pagehide` (#916). keepalive lets the
      // browser finish it after the page is gone.
      keepalive: true,
    });
  } catch (err) {
    console.error("respond-input failed — restoring HITL card", err);
    return { outcome: "retry", resend: null, reason: respondFailureText(undefined) };
  }
  if (res.ok) {
    const okBody = await res.text().catch(() => "");
    // RESUME-3a: a late Approve that started a continuation run says so.
    const resumed = resumedOf(okBody);
    if (resumed) return { outcome: "ok", resend: null, resumed };
    // Task 5642: a Send on a parked email card went, or its draft saved.
    const card = cardDoneOf(okBody);
    return card ? { outcome: "ok", resend: null, card } : { outcome: "ok", resend: null };
  }
  const text = await res.text().catch(() => "");
  const otherAccount = res.status === 409 ? otherAccountOf(text) : null;
  if (otherAccount) {
    // Not sent. The card stays, so the member can answer after the switch.
    return { outcome: "retry", resend: null, otherAccount };
  }
  // RESUME-3a: the run cap refused the continuation. Nothing ran, the row
  // still waits, and the card stays with the reason beside its buttons.
  const capReason = runCapAnswerReason(res.status, text);
  if (capReason) return { outcome: "retry", resend: null, reason: capReason };
  const outcome = respondFailure(res.status, text);
  if (outcome === "answered") {
    console.info("respond-input: someone already answered this card, nothing sent again");
    const answeredBy = answeredByOf(text);
    const card = res.status === 409 ? cardActOf(text) : null;
    return {
      outcome, resend: null, reason: respondFailureText(res.status, text),
      ...(answeredBy ? { answeredBy } : {}),
      ...(card ? { card } : {}),
    };
  } else if (outcome === "drop") {
    const resend = res.status === 409 ? restartedCardMessage(text) : null;
    if (resend) return { outcome, resend, display: restartedCardDisplay(text) };
    console.warn(`respond-input refused (${res.status}), card dropped`, text);
  } else {
    console.error(`respond-input failed (${res.status}) — restoring HITL card`, text);
  }
  return { outcome, resend: null, reason: respondFailureText(res.status, text) };
}
