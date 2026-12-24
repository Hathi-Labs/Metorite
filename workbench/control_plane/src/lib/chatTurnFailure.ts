/**
 * What a failed turn leaves in the thread: an error card, or nothing.
 *
 * `useAgentChat` calls this for every failure that is not a browser
 * disconnect. Before 2026-10-05 every such failure became an `__ERROR__` card.
 * One case now does not: the server refused the SESSION (another org, or a
 * room the member is not in) and the surface said it can recover, because the
 * id was restored from storage and not opened on purpose (`railSessions.ts`).
 * Then the turn leaves the thread, and the surface opens a new chat with the
 * member's words in the composer.
 *
 * Fence: `railSessions.test.ts`, which runs this against the real chat store.
 */
import { getSessionState, setSessionState, type ChatMessage } from "@/lib/chatStore";
import {
  syncRefusalHidesRow,
  parseStoredRunError,
  retryAfterMs,
  runErrorView,
  type RunErrorView,
} from "@/lib/runErrors";
import { applyStreamEvent, nanoid } from "@/lib/chatStream";
import { SAVED_FAILURE_CODES, failedMarker } from "@/lib/chatRunFailed";
import { isSessionRefusal, isSessionRefusalText } from "@/lib/sessions";

/**
 * A surface's answer to a refused session. Return true when it took the turn
 * (it opens a new chat), false to let the error card show.
 */
export type SessionRefusedHandler = (pendingText: string) => boolean;

/**
 * The run cap refused the send (WS-51 D-3). The surface puts the member's
 * words back in its composer, unless the member typed something new.
 */
export type RunCappedHandler = (pendingText: string) => void;

/** The id of the one run-cap notice in a thread. A second refusal replaces it. */
export const RUN_CAP_NOTICE_ID = "run-cap-notice";

/**
 * The composer after a run-cap refusal (WS-51 D-3). The refused words are
 * never lost: an empty composer takes them, and text the member typed since
 * keeps its place, with the refused words after a blank line. Words that are
 * already there are not added twice.
 */
export function mergeCappedText(current: string, refused: string): string {
  const back = refused.trim();
  if (!back) return current;
  if (!current.trim()) return refused;
  if (current.includes(back)) return current;
  return current.replace(/\s+$/, "") + "\n\n" + refused;
}

export interface FailedTurn {
  threadId: string;
  userMsgId: string;
  assistantId: string;
  /** The member's words, handed to the surface when it recovers. */
  content: string;
  /** The raw failure text: a response body or a stream error frame. */
  rawErr: string;
  /** The HTTP status, or null for an error frame inside a stream. */
  status: number | null;
  /** The server's code for the failure (`lib/runErrors.ts`), when it sent one. */
  code?: string | null;
  /** The server's short reference for the failure, when it sent one. */
  ref?: string | null;
  onSessionRefused?: SessionRefusedHandler;
  onRunCapped?: RunCappedHandler;
  /** The `Retry-After` header of a refused request (task 5635). */
  retryAfter?: string | null;
  /** Sends the refused turn again, for the one automatic retry of a 503. */
  autoRetry?: (cardId: string) => void;
}

export function settleFailedTurn(t: FailedTurn): "recovered" | "capped" | "error" {
  const refused =
    t.status !== null ? isSessionRefusal(t.status, t.rawErr) : isSessionRefusalText(t.rawErr);
  if (refused && t.onSessionRefused?.(t.content)) {
    setSessionState(t.threadId, (prev) => ({
      ...prev,
      error: null,
      messages: prev.messages.filter((m) => m.id !== t.assistantId && m.id !== t.userMsgId),
    }));
    return "recovered";
  }
  // The words come from the server's code. Nothing here reads the raw text,
  // which goes into the card's fold only (owner report, 2026-10-08).
  const base = runErrorView({ raw: t.rawErr, code: t.code, ref: t.ref, status: t.status });
  // Task 5635: a refused request names its turn, so Retry sends that same
  // turn again. A 503 with a Retry-After goes again once, by itself.
  const wait = t.autoRetry ? autoRetryWait(t.status, t.retryAfter, `turn:${t.userMsgId}`) : null;
  const view: RunErrorView = {
    ...base,
    ...(t.status !== null ? { turnId: t.userMsgId } : {}),
    ...(wait !== null ? { retryAt: Date.now() + wait } : {}),
  };
  // ── The run cap (WS-51 D-3) ───────────────────────────────────────────────
  // Nothing was sent: the gateway refused before it saved or started
  // anything. So the turn leaves the thread, the words go back to the
  // composer, and ONE notice says why. It is not a retry, and nothing sends
  // again by itself.
  if (view.code === "too_many_runs") {
    setSessionState(t.threadId, (prev) => ({
      ...prev,
      error: null,
      messages: prev.messages
        .filter((m) => m.id !== t.assistantId && m.id !== t.userMsgId && m.id !== RUN_CAP_NOTICE_ID)
        .concat({
          id: RUN_CAP_NOTICE_ID,
          role: "system",
          content: `__ERROR__${JSON.stringify(view)}`,
          timestamp: Date.now(),
        }),
    }));
    t.onRunCapped?.(t.content);
    return "capped";
  }
  const cardId = SAVED_FAILURE_CODES.has(view.code) ? t.assistantId : nanoid();
  // RUN-CEIL-1 (task 4718): an answer that used its credits keeps its reply,
  // which the server saved too. Every other failure takes the reply away, and
  // so does a reply that holds nothing: no empty bubble stays.
  const settled = (m: ChatMessage): ChatMessage[] => {
    if (m.id !== t.assistantId) return [m];
    const holds = m.content.trim() !== "" || (m.toolEvents?.length ?? 0) > 0;
    return view.code === "answer_cap" && holds
      ? [applyStreamEvent(m, { type: "done" }, { foldedAnswerIdx: -1 })]
      : [];
  };
  setSessionState(t.threadId, (prev) => ({
    ...prev,
    error: t.rawErr,
    messages: prev.messages
      .flatMap(settled)
      .concat({
        // A failure that is saved (AO-3b) keeps the id of the saved reply, so
        // a poll that merges the saved row by id adds no second card.
        id: cardId,
        role: "system",
        content: `__ERROR__${JSON.stringify(view)}`,
        timestamp: Date.now(),
        // The reply of this turn may be saved in part. The merge then draws
        // it above this card (task 4207, `chatOrder.ts`).
        turnReplyId: t.assistantId,
        // The saved row's marker, so a reload filter keeps this card too.
        ...(SAVED_FAILURE_CODES.has(view.code) ? { customEvents: [failedMarker(view.code, view.ref)] } : {}),
      }),
  }));
  if (wait !== null && t.autoRetry) {
    const retry = t.autoRetry;
    setTimeout(() => {
      // The member pressed Retry, or the card went: nothing to do.
      if (getSessionState(t.threadId).messages.some((m) => m.id === cardId)) retry(cardId);
    }, wait);
  }
  return "error";
}

/**
 * A joined run that used the credits of one answer (RUN-CEIL-1, task 4718).
 *
 * The re-attach loop reads the failure as a replayed frame, and the live loop
 * never sees it. So a member who reloaded, or who opened the chat on another
 * device, gets the same notice with Continue here. The caller commits the
 * replay first, because the reply stays above the notice. A second replay of
 * the same run adds no second notice. False for every other failure.
 */
export function settleReplayedCap(
  threadId: string,
  assistantId: string,
  evt: { code?: unknown; ref?: unknown; content?: unknown },
): boolean {
  if (evt.code !== "answer_cap") return false;
  if (!getSessionState(threadId).messages.some((m) => m.turnReplyId === assistantId)) {
    settleFailedTurn({
      threadId, userMsgId: "", assistantId, content: "", rawErr: String(evt.content ?? ""),
      status: null, code: evt.code, ref: typeof evt.ref === "string" ? evt.ref : null,
    });
  }
  return true;
}

// ── Refused requests (task 5635, incident 2026-12-08) ──────────────────────
//
// A new chat's first run got 403, and the chat showed nothing. A member on a
// chat of another organization sent seven saves in one second, each refused,
// and saw nothing. The rules now:
//
// 1. Each refusal shows ONE row, in the thread, at once: a 403, a 503 or a
//    5xx of `/api/agent/chat` or of `/api/chat/sessions/{id}/messages`.
// 2. Nothing goes again by itself after a 403. Only the member's Retry.
// 3. A 503 with a Retry-After goes again ONCE, after that wait. The row
//    shows while it waits.
//
// Fence: `chatRefusal.test.ts`.

/** The id of the one row for a refused load or save of the thread. */
export const CHAT_SYNC_REFUSAL_ID = "chat-sync-refusal";

const _autoRetried = new Set<string>();

/** Tests only: forget which refusals already went again. */
export function resetAutoRetries(): void {
  _autoRetried.clear();
}

/**
 * The wait before the one automatic retry of a refusal, or null for none.
 * Only a 503 that names a Retry-After gets one, once for each `key`. A 403
 * never does.
 */
export function autoRetryWait(status: number | null, retryAfter: string | null | undefined, key: string): number | null {
  if (status !== 503) return null;
  const ms = retryAfterMs(retryAfter);
  if (ms === null || _autoRetried.has(key)) return null;
  _autoRetried.add(key);
  return ms;
}

/** The stored view of a refusal row, or null for any other message. */
export function refusalViewOf(m: Pick<ChatMessage, "role" | "content">): RunErrorView | null {
  if (m.role !== "system" || !m.content.startsWith("__ERROR__")) return null;
  const view = parseStoredRunError(m.content.slice(9));
  return typeof view.status === "number" ? view : null;
}

/**
 * Show the row of a refused load or save (`/messages`), in place of any
 * earlier one. A 403 that names the member's role in a room they can read
 * shows nothing: the chat is open to them. Returns the row's view, or null
 * when it shows none.
 */
export function showSyncRefusal(
  threadId: string,
  r: { status: number; text: string; retryAfter?: string | null },
  opts: { autoRetry?: boolean } = {},
): RunErrorView | null {
  if (syncRefusalHidesRow(r.status, r.text)) return null;
  const wait = opts.autoRetry ? autoRetryWait(r.status, r.retryAfter, `sync:${threadId}`) : null;
  const view: RunErrorView = {
    ...runErrorView({ raw: r.text, status: r.status }),
    ...(wait !== null ? { retryAt: Date.now() + wait } : {}),
  };
  const content = `__ERROR__${JSON.stringify(view)}`;
  setSessionState(threadId, (prev) => {
    const old = prev.messages.find((m) => m.id === CHAT_SYNC_REFUSAL_ID);
    // The same row again changes nothing, so no effect runs again.
    if (old && old.content === content) return prev;
    if (old && wait === null) {
      const was = refusalViewOf(old);
      if (was && was.status === view.status && was.raw === view.raw && !was.retryAt) return prev;
    }
    return {
      ...prev,
      messages: prev.messages
        .filter((m) => m.id !== CHAT_SYNC_REFUSAL_ID)
        .concat({ id: CHAT_SYNC_REFUSAL_ID, role: "system", content, timestamp: Date.now() }),
    };
  });
  return view;
}

/** The load or the save worked: the row goes, and a later 503 may go again once. */
export function clearSyncRefusal(threadId: string): void {
  _autoRetried.delete(`sync:${threadId}`);
  if (!getSessionState(threadId).messages.some((m) => m.id === CHAT_SYNC_REFUSAL_ID)) return;
  setSessionState(threadId, (prev) => ({
    ...prev,
    messages: prev.messages.filter((m) => m.id !== CHAT_SYNC_REFUSAL_ID),
  }));
}

/**
 * What the Retry of a refused turn sends: the member's own turn, by its id,
 * so the server saves no second row. Null when the card names no turn, or
 * the turn is gone.
 */
export function refusedTurnOf(
  messages: ReadonlyArray<Pick<ChatMessage, "id" | "role" | "content">>,
  cardId: string,
): { turnId: string; content: string } | null {
  const card = messages.find((m) => m.id === cardId);
  const view = card ? refusalViewOf(card) : null;
  if (!view?.turnId) return null;
  const turn = messages.find((m) => m.id === view.turnId && m.role === "user");
  return turn ? { turnId: turn.id, content: turn.content } : null;
}
