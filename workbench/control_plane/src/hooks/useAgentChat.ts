"use client";

/**
 * useAgentChat — streaming chat hook backed by a module-level store (chatStore.ts).
 *
 * State (messages, isLoading, error) lives in chatStore — a singleton Map that
 * survives component unmount/remount.  SSE loops continue writing to the store
 * even after navigation away; returning to the chat page immediately reflects
 * the current stream state via useSyncExternalStore.
 *
 * Multiple concurrent sessions are supported: each threadId has its own store
 * entry and streams independently.
 */

import type { CardPicks } from "@/lib/typedAnswer";
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import type { Dispatch, SetStateAction } from "react";
import {
  getSessionState,
  paceSession,
  setSessionState,
  subscribeSession,
  claimStreamOwnership,
  ownsStream,
  releaseStreamOwnership,
  releaseLoading,
  setSessionAgent,
  dispatchRun,
  approvalsMoved,
  noteCardEvent,
  noteRunMoved,
  clearCardLog,
  getCardLog,
} from "@/lib/chatStore";
import {
  getLiveRuns,
  refreshLiveRuns,
  subscribeLiveRuns,
  subscribeLiveRunsPolls,
  wantLiveSteps,
  type LiveRun,
} from "@/lib/liveRuns";
import { foldFailedTurns, isFailedTurn } from "@/lib/chatRunFailed";
import { isLivePhase, isRestingPhase, restConfirmed, serverHoldsRun, type RunStatus } from "@/lib/runStatus";
import { phaseWordOf, QUIET_STEP_WORDS, stepOfMessage } from "@/lib/runStep";
import { fetchMessagesFromDb, onSaveRefused, saveBlockedBy, unblockSave } from "@/lib/sessions";
import { planReplay, rejectFor, replayIdOf } from "@/lib/runReplay";
import { mergePolledRows, placeReplayRows } from "@/lib/chatOrder";
import { REPLAY_OPEN, RUN_RESUMED_FRAME, attachPickOf, replayEndAfter, type ReplayEnd } from "@/lib/chatResume";
import type { ChatMessage, ToolEvent } from "@/lib/chatStore";
import { APPROVAL_MOVED, QUESTION_MOVED } from "@/lib/cardReplay";
import { turnPlaceOf } from "@/lib/cardSlots";
import { activeContextSlice, isCompactionCheckpoint } from "@/lib/tokenCount";
import { emitAgentEvent } from "@/lib/agentEvents";
import { noteToolEnd, noteToolStart } from "@/lib/assistantWrites";
import { agentAuthor } from "@/lib/projectsAgent";
import { applyStateSnapshot, applyStateDelta } from "@/hooks/useAgentState";
import { applyStreamEvent, applySubAgentEvent, nanoid, parseReasoning, PROGRESS_EVENT, QUIET_STEP_EVENT, quietStepOf, RUN_PHASE_EVENT, withCustomEvent, withProgressNotice, type StreamFold } from "@/lib/chatStream";
import { STEP_NARRATION_EVENT } from "@/lib/stepNarration";
import { isInterruptedReply } from "@/lib/chatInterrupted";
import {
  CHAT_SYNC_REFUSAL_ID,
  RUN_CAP_NOTICE_ID,
  clearSyncRefusal,
  refusalViewOf,
  refusedTurnOf,
  settleFailedTurn,
  settleReplayedCap,
  showSyncRefusal,
  type SessionRefusedHandler,
} from "@/lib/chatTurnFailure";
import { ChatRunError, refusalShowsRow, roomCheckRetryAfter } from "@/lib/runErrors";
import {
  holdForUpdate,
  idleAfterStaleRecovery,
  isStaleRecovery,
  isUpdateOutage,
  mayHold,
  noteSend,
  planSend,
  registerSender,
  resetResends,
  retryHeldNow,
  type SendOptions,
  type SendOutcome,
} from "@/lib/chatRecovery";
import { chatModelField } from "@/lib/tierRouting";
import { surfaceField } from "@/lib/shell/surface";
import { exampleAskField, exampleAskMarker } from "@/lib/exampleAsk";
import { typedField } from "@/lib/typedMark";
import {
  cancelFollowUp, followUpAfterOutage, followUpDue, owedAfterSteer, scheduleFollowUpRetry, sendSteer,
  settleFollowUpAnswer, type SteerOutcome,
} from "@/lib/chatSteer";
import {
  editedMarker, isSuperseded, settleEditAnswer, EDIT_RUN_BUSY, EDIT_UNSENT, type EditOutcome,
} from "@/lib/chatEdit";
import { cardAnswerFrom, cardAnswerMarker, CARD_ANSWER_EVENT, type CardAnswer } from "@/lib/cardAnswer";
import type { CardDraft } from "@/lib/redraftCard";
import { isQuietArtifact } from "@/lib/artifactCards";
import { cancelRun, stopConfirmed, stopFailed, stopStarted, withStoppedLine, withWaitingLine, withoutWaitingLine, type CancelSource } from "@/lib/chatStop";

// Re-export types for backward compatibility with AgentChat.tsx imports.
export type { ChatMessage, ToolEvent };

// The re-attach in flight per thread, by its controller, so two never race
// (one per tab). An entry whose controller was aborted is free: an aborted
// read may never settle, and it must not block every later attach.
const _attaching = new Map<string, AbortController>();
const attachBusy = (threadId: string): boolean => {
  const c = _attaching.get(threadId);
  return !!c && !c.signal.aborted;
};

// HITL control events drive the inline ElicitationCard / ConfirmationCard — they
// are interaction signals, not data to display in the generic "Interactive view"
// AG-UI panel.  Keep them out of message.customEvents so they don't render twice
// (and linger after the user answers).
const HITL_CONTROL_EVENTS = new Set([
  "elicitation_requested",
  "user_input_requested",
  "confirmation_requested",
  // A card the server closed (`lib/confirmationQueue.ts`). It drives the
  // queue, and is no data to draw.
  "confirmation_resolved",
  // ASK-1: a question card the server closed (`lib/typedAnswer.ts`). It
  // folds the card, and is no data to draw.
  "question_resolved",
  // A refused approve (task 3827). It turns a receipt line into "Not done",
  // and is no data to draw.
  "confirmation_not_done",
  // WT-6a: the Undo of an approved archive card (`lib/archiveUndo.ts`). It
  // drives the receipt line, and is no data to draw or to keep.
  "confirmation_undo",
  // SBX-3b: the result of each row of a held sandbox card. It drives the
  // receipt line, and is no data to draw.
  "confirmation_row_results",
  // A dispatched browser action (H-164): a side effect, never a view. Kept
  // off the message so it neither draws a raw-JSON fold nor is saved.
  "frontend_tool",
]);

/** The events of a question card (ASK-1b): each carries its place in the reply. */
const QUESTION_EVENTS: ReadonlySet<string> = new Set(["elicitation_requested", "user_input_requested"]);

/**
 * The server opened a page (`show_in_app`, WS-62 CF-3). The live loop emits
 * `onNavigate` for it, the dock moves the page, and the event draws nothing
 * in the transcript. The replay loop never emits it: a refresh moves no page.
 */
const NAVIGATE_EVENT = "navigate";

/**
 * The server named a guide (WS-OB GD-4). Like `navigate`, the live loop emits
 * `onGuide` and the event draws nothing in the transcript.
 */
const GUIDE_EVENT = "guide";

/** Tell the run state that a tool began or ended, so a Stop can say how many
 *  changes the run made (`lib/runStatus.ts`, UXD-4b). */
function noteToolForRun(threadId: string, evt: { type?: unknown; id?: unknown; name?: unknown; success?: unknown }): void {
  const id = String(evt.id ?? "");
  if (!id) return;
  if (evt.type === "tool_start") {
    dispatchRun(threadId, { type: "toolStart", at: Date.now(), id, name: String(evt.name ?? "") });
  } else if (evt.type === "tool_end") {
    // `tool_end` may carry no name: read it from the thread's tool event.
    const name = String(evt.name ?? "") || toolNameOf(threadId, id);
    dispatchRun(threadId, { type: "toolDone", at: Date.now(), id, name, ok: !!evt.success });
  }
}

function toolNameOf(threadId: string, id: string): string {
  for (const m of getSessionState(threadId).messages) {
    const t = (m.toolEvents ?? []).find((x) => x.id === id);
    if (t) return t.name;
  }
  return "";
}

/** The `cardAnswer` field of a chat request: the answered card that the
 *  turn carries (`lib/cardAnswer.ts`), or nothing. Exported for its test. */
export function cardAnswerField(m: Pick<ChatMessage, "customEvents">): { cardAnswer?: unknown } {
  const e = m.customEvents?.find((x) => x.name === CARD_ANSWER_EVENT);
  const d = e ? cardAnswerFrom(e.value) : null;
  return d ? { cardAnswer: d } : {};
}

/**
 * Read an SSE response body and yield each parsed event object.
 *
 * Centralises the reader/decoder/buffer/line-parsing boilerplate that the LIVE
 * and RECONNECT loops both carried verbatim, plus the `lastEventId` tracking.
 * `isOwner()` is checked before every network read so a loop that has been
 * superseded by a newer one (ownership handover) stops draining its now-dead
 * stream — exactly the guard both loops had at their while-loop top.
 *
 * The per-event EFFECT (the switch) stays in each caller on purpose: the live
 * loop handles sub_agent_* / state / state_delta / todos and throws on error,
 * while the reconnect loop handles a smaller set with its own done/recovery and
 * non-throwing error handling.  Merging those would be a leaky over-
 * generalisation; only the transport is shared here.
 */
async function* readSSEEvents(
  body: ReadableStream<Uint8Array>,
  threadId: string,
  isOwner: () => boolean,
): AsyncGenerator<Record<string, unknown>> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  // Tasks 6032 and 7386: the live loop and the replay both read here. One redraw
  // for each event drew the whole reply again, so a long reply slowed the page.
  const releasePace = paceSession(threadId);
  try {
    while (true) {
      if (!isOwner()) return;
      const { done, value } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const raw = line.slice(6).trim();
        if (!raw || raw === "[DONE]") continue;
        let evt: Record<string, unknown>;
        try { evt = JSON.parse(raw) as Record<string, unknown>; } catch { continue; }
        // Track the last SSE event id for reconnection support.
        if (evt._stream_id) {
          setSessionState(threadId, (prev) => ({
            ...prev,
            lastEventId: String(evt._stream_id),
          }));
        }
        yield evt;
      }
    }
  } finally {
    releasePace();
  }
}

export interface ArtifactEntry {
  path: string;
  sha256?: string;
  size?: number;
  mimeType?: string;
  /** The server marked the file quiet: another card shows it, so the file
   *  tree lists it and nothing opens or draws a card (`lib/artifactCards.ts`). */
  quiet?: boolean;
}

interface UseAgentChatOptions {
  agentName: string;
  threadId: string;
  initialMessages?: ChatMessage[];
  /** The model the picker chose. `null` sends NO `model` field: the platform
   *  picks the tier for a covered agent (WS-45 S3, `lib/tierRouting.ts`). */
  model?: string | null;
  mode?: "copilot" | "litellm";
  systemContext?: string;
  /** WS-67 OA-7d: the app slug of the pane that the member is in. The dock
   *  alone sets it. It goes in the request as `surface`, a hint for the
   *  tool packs (`lib/shell/surface.ts`). */
  surface?: string | null;
  /** Thinking mode: "auto" | "thinking" | "max" */
  thinkMode?: string;
  onArtifact?: (entry: ArtifactEntry) => void;
  /**
   * The server refused this SESSION on send (404, or a 403 "not a
   * participant"). Return true to take the turn: no error card is drawn, and
   * the surface opens a new chat. Pass it only for a session restored from
   * storage (`lib/railSessions.ts`), never for one the member opened.
   */
  onSessionRefused?: SessionRefusedHandler;
  /**
   * The run cap refused the send (WS-51 D-3, 429 `too_many_runs`). The turn
   * has left the thread, and the surface puts these words back in its
   * composer. Nothing is held, and nothing sends again by itself.
   * `typed` is the typed mark of that send (WS-63 D-PZ-37), so the box
   * keeps the mark only for words that the member typed. `example` is the mark
   * of a tapped example question (task 7135).
   */
  onRunCapped?: (pendingText: string, typed: boolean, example: boolean) => void;
  /**
   * §18.11: the member's version of EACH open new-mail card, edited or not
   * (`lib/redraftCard.ts`). Each steer asks it once, and carries the answer
   * as `cardDraft`. A send that starts a run never carries it.
   */
  cardDraft?: () => CardDraft[];
  /**
   * ASK-1 (task 5887): the picks made so far on a waiting question card
   * (`lib/typedAnswer.ts` `cardPicksOf`). Each steer asks it once, and
   * carries the answer as `cardPicks`. A send that starts a run never does.
   */
  cardPicks?: () => CardPicks | null;
}

interface UseAgentChatReturn {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
  /** `opts.resume` is the Continue button after an app update. An edit
   *  passes `opts.supersedes`: it replaces that last user message and every
   *  reply after it, only once the server accepts it, and `onEditOutcome`
   *  hears the answer once, also after a hold (`lib/chatEdit.ts`). */
  sendMessage: (content: string, opts?: SendOptions) => Promise<void>;
  /** Send words into the live run (owner, 2026-10-12, `lib/chatSteer.ts`).
   *  It never stops the run and never opens a second stream. A refusal
   *  resolves with the notice, and the caller puts the words back. */
  /** `opts.cardAnswer`: a card answer's resend steers with its display.
   *  `opts.typed`: the member typed the words in the message box, so the
   *  steer carries the typed mark (WS-63 D-PZ-37, `lib/typedMark.ts`). */
  steerMessage: (content: string, opts?: { cardAnswer?: CardAnswer | null; typed?: boolean; example?: boolean }) => Promise<SteerOutcome>;
  clearMessages: () => void;
  /** Resolves when the server has answered the cancel, so an edit can wait
   *  for the old run to stop before it starts the new one. It resolves with
   *  the reason of a failed cancel, else null (UXD-4). */
  stopGeneration: (source?: CancelSource) => Promise<string | null>;
  /** A Stop waits for the server's answer (UXD-4). */
  stopping: boolean;
  /** Why the last Stop did not stop the run, or null. */
  stopError: string | null;
  /** Replace the messages array (used to hydrate from Postgres on mount). */
  setMessages: Dispatch<SetStateAction<ChatMessage[]>>;
  /** True while polling is actively recovering a stream that was interrupted
   *  by a page refresh. The UI shows a "Reconnecting…" indicator. */
  recovering: boolean;
  /** Agent run status for the UI: "idle" | "running" | "recovering" | "unknown".
   *  Lets the user know if execution is stored, stuck, or ongoing. */
  runStatus: "idle" | "running" | "recovering" | "unknown";
  /** True while the app updates and a send is held (`lib/chatRecovery.ts`). */
  outage: boolean;
  /** The "Metorite is updating" notice's Retry: try the held sends now. */
  retryHeld: () => void;
  /** Retry a refused request by its card id (task 5635). False when the
   *  card is no refusal, so the chat's one retry path takes it. */
  retryRefused: (cardId: string) => boolean;
  /** The ONE run state (`lib/runStatus.ts`). Every run indicator reads it. */
  run: RunStatus;
}

// nanoid, foldForToolStart, unfoldTrailingAnswer and the per-event message
// reducer now live in @/lib/chatStream (shared by the live loop, the reconnect
// loop, and — for the fold helpers — the server persistence translator).

export function useAgentChat({
  agentName,
  threadId,
  initialMessages = [],
  model,
  mode = "litellm",
  systemContext,
  surface,
  thinkMode,
  onArtifact,
  onSessionRefused,
  onRunCapped,
  cardDraft,
  cardPicks,
}: UseAgentChatOptions): UseAgentChatReturn {
  const onArtifactRef = useRef(onArtifact);
  useEffect(() => { onArtifactRef.current = onArtifact; }, [onArtifact]);
  const cardDraftRef = useRef(cardDraft);
  useEffect(() => { cardDraftRef.current = cardDraft; }, [cardDraft]);
  const cardPicksRef = useRef(cardPicks);
  useEffect(() => { cardPicksRef.current = cardPicks; }, [cardPicks]);
  const onSessionRefusedRef = useRef(onSessionRefused);
  useEffect(() => { onSessionRefusedRef.current = onSessionRefused; }, [onSessionRefused]);
  const onRunCappedRef = useRef(onRunCapped);
  useEffect(() => { onRunCappedRef.current = onRunCapped; }, [onRunCapped]);

  // Keep latest values in refs so sendMessage always uses current values
  // even if its useCallback closure hasn't been recreated yet.
  const modelRef = useRef(model);
  const modeRef = useRef(mode);
  const agentNameRef = useRef(agentName);
  const systemContextRef = useRef(systemContext);
  const thinkModeRef = useRef(thinkMode);
  useEffect(() => { modelRef.current = model; }, [model]);
  useEffect(() => { modeRef.current = mode; }, [mode]);
  useEffect(() => { agentNameRef.current = agentName; }, [agentName]);
  useEffect(() => { systemContextRef.current = systemContext; }, [systemContext]);
  const surfaceRef = useRef(surface);
  useEffect(() => { surfaceRef.current = surface; }, [surface]);
  useEffect(() => { thinkModeRef.current = thinkMode; }, [thinkMode]);

  // Subscribe to the module-level store (survives navigation/unmount).
  const sessionState = useSyncExternalStore(
    (l) => subscribeSession(threadId, l),
    () => getSessionState(threadId),
    () => getSessionState(threadId),
  );
  const messages = sessionState.messages;
  const isLoading = sessionState.isLoading;
  const error = sessionState.error;

  // Initialise from initialMessages when store has nothing for this session.
  const initialMessagesRef = useRef(initialMessages);
  useEffect(() => { initialMessagesRef.current = initialMessages; }, [initialMessages]);
  useEffect(() => {
    const current = getSessionState(threadId);
    if (current.messages.length === 0 && initialMessagesRef.current.length > 0) {
      setSessionState(threadId, (prev) => ({
        ...prev,
        messages: initialMessagesRef.current,
      }));
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threadId]);

  // setMessages — backward-compat for AgentChat.tsx DB hydration.
  const setMessages = useCallback(
    (updater: ChatMessage[] | ((prev: ChatMessage[]) => ChatMessage[])) => {
      setSessionState(threadId, (prev) => ({
        ...prev,
        messages:
          typeof updater === "function" ? updater(prev.messages) : updater,
      }));
    },
    [threadId],
  );

  // The Retry of a refused request (task 5635). Set below, after
  // `sendMessage`, and read by the one automatic retry of a 503.
  const retryRefusedRef = useRef<((cardId: string) => boolean) | null>(null);

  const sendMessage = useCallback(
    async (content: string, opts?: SendOptions) => {
      const text = content.trim();
      const supersedes = opts?.supersedes;
      // The caller hears once what became of the send (`opts.onSettled`).
      let sendSettled = false;
      const settleSend = (o: SendOutcome) => {
        if (sendSettled) return;
        sendSettled = true;
        opts?.onSettled?.(o);
      };
      // The steer follow-up has no words and no bubble (`lib/chatSteer.ts`).
      const followUp = !!opts?.steerFollowUp && !supersedes;
      // A steer the server answered with a new run: follow that response.
      const adopt = opts?.adopt;
      // An edit hears its answer exactly once: accepted, or the reason why not.
      let editAnswered = false;
      const answerEdit = (o: EditOutcome) => {
        if (editAnswered) return;
        editAnswered = true;
        opts?.onEditOutcome?.(o);
      };
      // An edit that the app cannot take now waits with its target and its
      // answer, and never with a bubble: the old turn stays visible until the
      // server accepts the edit (lib/chatRecovery.ts `holdForUpdate`).
      const holdEdit = (front: boolean) => holdForUpdate(threadId, text, {
        front, edit: { supersedes: supersedes!, onEditOutcome: opts?.onEditOutcome },
      });
      if (!text && !followUp) {
        answerEdit({ ok: false, reason: EDIT_UNSENT });
        settleSend("refused");
        return;
      }
      const before = getSessionState(threadId);
      // A Stop after this send starts means a steer answer owes nothing.
      const stopEpochAtSend = before.stopEpoch ?? 0;
      const held = opts?.heldId
        ? before.messages.find((m) => m.id === opts.heldId && m.role === "user")
        : undefined;

      // ── An edit of the last message (lib/chatEdit.ts) ───────────────────
      // It plans for itself: it is never collapsed into another held send,
      // it waits through an app update, and a held edit that meets a running
      // turn waits again at the head.
      if (supersedes) {
        if (before.outage) { holdEdit(false); return; }
        if (before.isLoading) {
          if (opts?.fromHold) holdEdit(true);
          else answerEdit({ ok: false, reason: EDIT_RUN_BUSY });
          return;
        }
      }
      // An edit sends the history BEFORE the superseded turn.
      const editBase = supersedes ? before.messages : null;
      const editIdx = editBase ? editBase.findIndex((m) => m.id === supersedes) : -1;
      if (supersedes && editIdx < 0) {
        answerEdit({ ok: false, reason: EDIT_UNSENT });
        return;
      }

      // ── An app update (incident 2026-10-09, lib/chatRecovery.ts) ────────
      // `collapse`: the same words that already wait are ONE send, with no
      // second bubble and no second copy on the server. That is the four
      // "Continue" bubbles of the incident. `hold`: the gateway is down, so
      // the send waits once, and goes out when /api/health says it is back.
      const plan = supersedes || adopt
        ? "send"
        : followUp
          ? (before.isLoading || before.outage ? "busy" : "send")
          : planSend(before, text, held?.id);
      if (plan === "collapse" || plan === "busy") {
        settleSend(plan === "busy" ? "busy" : "held");
        return;
      }
      if (plan === "hold") {
        const heldMsg: ChatMessage = {
          id: nanoid(), role: "user", content: text, timestamp: Date.now(), pendingDelivery: true,
          // A card answer keeps its answered card while it waits.
          ...(opts?.cardAnswer ? { customEvents: [cardAnswerMarker(opts.cardAnswer)] } : {}),
          // So does the mark of a tapped example (task 7135).
          ...(opts?.example === true ? { customEvents: [exampleAskMarker()] } : {}),
          // The typed mark, live only, for the skill offer (STU-F6a).
          ...(opts?.typed === true && !opts?.cardAnswer ? { typed: true } : {}),
          // A held send has not reached the server either, so it carries the
          // same mark: a later run-cap refusal must leave no row (review of
          // #821). The retry spreads the bubble, so the mark travels with it.
          ...(modeRef.current === "copilot" ? { awaitingServer: true } : {}),
        };
        setSessionState(threadId, (prev) => ({ ...prev, messages: [...prev.messages, heldMsg] }));
        holdForUpdate(threadId, text, { resume: opts?.resume, typed: opts?.typed });
        settleSend("held");
        return;
      }
      if (plan === "requeue") {
        resetResends(threadId); // no request went out, so none was refused
        holdForUpdate(threadId, text, { front: true, resume: opts?.resume, typed: opts?.typed });
        settleSend("held");
        return;
      }

      // A send of the member's own lets a held send go out by itself again.
      if (!followUp) noteSend(threadId);

      const controller = adopt?.controller ?? new AbortController();
      // Stamp the assistant 1ms after the user so the pair never shares a
      // timestamp_ms. The DB orders by (timestamp_ms, id); an identical ms for
      // both would let a reload render the reply before its own prompt.
      const turnTs = Date.now();
      // A held send keeps its bubble and its id, so the saved row is the one
      // the member already saw. An edit carries its marker, so the bubble
      // draws "Edited" after a reload too (the marker persists in
      // custom_events).
      const userMsg: ChatMessage = held
        ? { ...held, pendingDelivery: false }
        : {
          id: nanoid(), role: "user", content: text, timestamp: turnTs,
          ...(supersedes ? { customEvents: [editedMarker(supersedes)] } : {}),
          // A card answer that went as a new message: the content is the
          // envelope the model reads, and the bubble draws this marker. It
          // persists in `custom_events`, so a reload draws it too.
          ...(opts?.cardAnswer ? { customEvents: [cardAnswerMarker(opts.cardAnswer)] } : {}),
          // A tapped example question (task 7135, `lib/exampleAsk.ts`).
          ...(opts?.example === true ? { customEvents: [exampleAskMarker()] } : {}),
          // The typed mark, live only (never saved), for the skill offer
          // (STU-F6a, `lib/studio/skillOffer.ts`). A card answer is never typed.
          ...(opts?.typed === true && !opts?.cardAnswer ? { typed: true } : {}),
          // WS-51 D-3: on the gateway path the server saves this turn at run
          // start (S4). The chat saves it only once the server answers, so a
          // send the run cap refuses leaves no row behind.
          ...(!supersedes && !followUp && modeRef.current === "copilot" ? { awaitingServer: true } : {}),
        };
      // A steer that started a run named its assistant row already, so the
      // live bubble and the saved row keep one id (review of #920).
      const assistantId = adopt?.assistantId ?? nanoid();
      const assistantMsg: ChatMessage = {
        id: assistantId, role: "assistant", content: "", timestamp: turnTs + 1,
        streaming: true, toolEvents: [], progressLines: [], isThinkingActive: true, firstLine: true,
        // Who this turn is from: the agent it was sent to (S9 fix round 3).
        ...agentAuthor(agentNameRef.current),
      };

      // Claim exclusive write ownership of this message.  If a reconnect/replay
      // loop later takes over the same message, this loop's writes silently
      // no-op (see ownsStream below) — preventing the two loops from both
      // appending deltas and doubling the text.
      const streamToken = nanoid();
      claimStreamOwnership(threadId, assistantId, streamToken);

      // An edit changes NO message until the server accepts it (review of
      // #795): a refused edit must leave the thread, and the rows the save
      // effect writes, exactly as they were. Only the loading state moves.
      setSessionState(threadId, (prev) => {
        if (supersedes) {
          return { ...prev, isLoading: true, error: null, abortController: controller, stopError: null };
        }
        if (!held) {
          return {
            ...prev,
            // A new send retires the last run-cap notice (WS-51 D-3).
            // A follow-up draws no user bubble: the steer it answers is on
            // the thread already.
            messages: [
              ...prev.messages.filter((m) => m.id !== RUN_CAP_NOTICE_ID),
              ...(followUp ? [] : [userMsg]),
              assistantMsg,
            ],
            isLoading: true, error: null, abortController: controller,
          };
        }
        // The held bubble stays where it is, and its answer follows it.
        const idx = prev.messages.findIndex((m) => m.id === userMsg.id);
        const messages = prev.messages.map((m) => (m.id === userMsg.id ? userMsg : m));
        messages.splice(idx + 1, 0, assistantMsg);
        return { ...prev, messages, isLoading: true, error: null, abortController: controller, stopError: null };
      });

      // The one run state: a run starts (`lib/runStatus.ts`). A card of an
      // earlier run waits no more.
      dispatchRun(threadId, { type: "send", at: Date.now(), messageId: assistantId });
      clearCardLog(threadId);

      // Emit run started event for subscribers
      emitAgentEvent("onRunStarted", { runId: assistantId, threadId });

      // The HTTP status of a refused request, so the failure below can tell a
      // refused SESSION from a failed turn. Null for an error inside a stream.
      let failedStatus: number | null = null;
      // The Retry-After of that refusal, if it named one (task 5635).
      let failedRetryAfter: string | null = null;
      // Did any response arrive? With none, the app never took the send.
      let gotResponse = false;
      // The run cap refused the send (WS-51 D-3): the turn left the thread.
      let capped = false;
      // An app update held the send again. The server never took it, so the
      // turn stays unconfirmed until the held send goes out.
      let heldAgain = false;
      // How the run state hears this loop's end (`lib/runStatus.ts`): a
      // stream was read, a terminal event came, the turn failed, or the
      // gateway steered the words into a run already going.
      let streamRead = false;
      let sawDone = false;
      // The `done` was a park (RESUME-3a): the run waits on its card.
      let sawPark = false;
      let runFailed = false;
      let steeredLive = false;
      // The server answered with anything but the run cap, so the chat may
      // save the turn now. The finally does it too, for every other path.
      const confirmTurn = () => {
        if (!userMsg.awaitingServer) return;
        setSessionState(threadId, (prev) => ({
          ...prev,
          messages: prev.messages.map((m) => {
            if (m.id !== userMsg.id || !m.awaitingServer) return m;
            const sent = { ...m };
            delete sent.awaitingServer;
            return sent;
          }),
        }));
      };
      try {
        // Build the history sent to the model from the ACTIVE context window
        // (everything from the most recent compaction checkpoint onward), so a
        // compacted conversation sends [summary + recent turns] instead of the
        // whole transcript — matching Claude Code / Copilot CLI.  The checkpoint
        // summary (a system message) is kept; other system messages are dropped.
        // Slice off BOTH just-appended messages (userMsg + assistant placeholder):
        // the current turn travels separately as `message`, and leaving it in the
        // history sent the user's prompt to the model twice on the copilot and
        // executor paths (only litellm deduped server-side).
        // An edit sends everything BEFORE the superseded turn. A held send
        // (an app update, lib/chatRecovery.ts) keeps its bubble in place, so
        // the pair is not the last two messages. Its history is everything
        // before the bubble, minus other held turns.
        const all = getSessionState(threadId).messages;
        const prior = editBase
          ? editBase.slice(0, editIdx)
          : followUp
          ? getSessionState(threadId).messages.slice(0, -1)
          : held
          ? all.slice(0, Math.max(all.findIndex((m) => m.id === userMsg.id), 0)).filter((m) => !m.pendingDelivery)
          : getSessionState(threadId).messages.slice(0, -2);
        const active = activeContextSlice(prior);
        const history = active
          .filter((m, idx) => m.role !== "system" || (idx === 0 && isCompactionCheckpoint(m)))
          // A saved failure row holds no words (AO-3b).
          .filter((m) => !isFailedTurn(m))
          .map((m) => ({ role: m.role, content: m.content }));

        // A steer that started a new run has its response already: follow
        // it, and fetch nothing (`lib/chatSteer.ts`).
        const res = adopt ? adopt.response : await fetch("/api/agent/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({
            agentName: agentNameRef.current,
            message: userMsg.content,
            // The steer follow-up: the gateway makes the stored steers its
            // message, or answers 202 when nothing is owed.
            ...(followUp ? { steerFollowUp: true } : {}),
            messages: history,
            threadId,
            mode: modeRef.current,
            ...chatModelField(modelRef.current),
            context: systemContextRef.current ?? undefined,
            ...surfaceField(surfaceRef.current),
            thinkMode: thinkModeRef.current ?? "auto",
            // Pass the assistant message ID so the server-side proxy persists
            // content to the SAME row the frontend renders.  Without this the
            // proxy used a constant id (assistant-<threadId>) that overwrote
            // every turn and never correlated with the frontend's nanoid —
            // breaking refresh recovery.
            assistantMessageId: assistantId,
            // The id and the time of the member's turn. The gateway saves the
            // turn under this id before the run starts (WS-51 S4), so a tab
            // closed at once keeps it, and the save below updates that row.
            // A steer follow-up names an id with no words, and the gateway
            // saves no row for it.
            userMessageId: userMsg.id,
            userMessageTs: userMsg.timestamp,
            // The gateway stops the old run, removes the old turn and tells
            // the model about the edit (gateway/chat_supersede.py).
            ...(supersedes ? { supersedes } : {}),
            // Continue after an app update: a flag, never words. The gateway
            // writes the note the model reads (gateway/chat_recovery.py).
            ...(opts?.resume ? { resume: true } : {}),
            // The answered card of a card answer, for the turn the gateway
            // saves at run start. It never reaches the model.
            ...cardAnswerField(userMsg),
            // The mark of a tapped example, read from the bubble, so a held
            // send that goes out later still carries it (task 7135).
            ...exampleAskField(userMsg),
            // WS-63 D-PZ-37: the ONE typed mark. Only the composer's send
            // sets it. A pill, a choice, a card action, a feed starter and
            // the Fix prompt send none (`lib/typedMark.ts`).
            ...typedField(opts?.typed),
          }),
        });
        gotResponse = true;
        // Only a room-check 503 names its wait here (task 5635). The deploy
        // page and `db_busy` send a Retry-After too, and stay an app update.
        const resRetryAfter = roomCheckRetryAfter(res.headers);
        // Only a 429 can be the run cap, and an update outage is no answer.
        // Any other answer confirms the turn.
        if (res.status !== 429 && !isUpdateOutage({ status: res.status, gotResponse: true, retryAfter: resRetryAfter })) confirmTurn();
        // A stream, or a 202 that steered the words into a live run.
        // A stream: the server took the turn. A 202 is settled below, by
        // what the server did with it.
        if (res.ok && res.status !== 202) settleSend("sent");
        if (res.ok) resetResends(threadId);

        // ── Stand down: this message was folded into a run already going ──
        // docs/multiplayer/README.md §4.6. A 202 means the gateway steered our
        // words into somebody else's in-flight turn rather than starting a
        // second run. That turn owns the answer, and it will arrive here over
        // the room's live stream like any other participant's. If we also
        // rendered an assistant bubble we would show the reply twice — the
        // exact bug qm hit and warned about.
        //
        // Note 202 IS `res.ok`, so this check has to come first.
        // ── An edit: the server's answer decides the thread ────────────────
        // The gateway answers only after its checks passed and the old rows
        // went, so a stream means accepted. Anything else is a refusal, and
        // the thread stays as it was.
        if (supersedes) {
          const accepted = res.status !== 202 && res.ok && !!res.body;
          // The app is updating: the gateway never saw the edit. Hold it,
          // target and answer included, and change nothing in the thread.
          if (!accepted && isUpdateOutage({ status: res.status, gotResponse: true, retryAfter: resRetryAfter }) && mayHold(threadId)) {
            if (getSessionState(threadId).abortController === controller) {
              setSessionState(threadId, (prev) => ({ ...prev, isLoading: false, abortController: null }));
            }
            holdEdit(!!opts?.fromHold);
            return;
          }
          const body = accepted ? "" : await res.text().catch(() => "");
          let outcome: EditOutcome = { ok: false, reason: EDIT_UNSENT };
          setSessionState(threadId, (prev) => {
            const r = settleEditAnswer(
              threadId, prev.messages, supersedes, res.status, accepted, body,
              [userMsg, assistantMsg],
            );
            outcome = r.outcome;
            const idle = !accepted && prev.abortController === controller;
            return {
              ...prev,
              messages: r.messages,
              ...(idle ? { isLoading: false, abortController: null } : {}),
            };
          });
          answerEdit(outcome);
          if (!accepted) return;
        }
        if (res.status === 202) {
          const outcome = (await res.json().catch(() => ({}))) as {
            steered?: boolean;
            pendingReplay?: boolean;
            reason?: string;
          };
          // Any steer owes a follow-up, also one this tab sent as a plain
          // send because it saw no run: another member's run in a room, or a
          // second tab. A follow-up that met a run still going asks again,
          // with a growing wait (review of #920, `lib/chatSteer.ts`).
          // A follow-up's answer settles it: wait and ask again for a run
          // still going, or stop for "stopped" and "nothing_pending".
          steeredLive = !!outcome.steered;
          if (outcome.steered) owedAfterSteer(threadId, stopEpochAtSend);
          else if (followUp) settleFollowUpAnswer(threadId, outcome.reason);
          // The server folded the words into a live run, or ran nothing.
          settleSend(outcome.steered ? "steered" : "refused");
          // No stream comes for this send, so our placeholder goes. A steer
          // keeps the user's message, attributed. A steer the run has not
          // taken yet marks the turn pending, so a repeat of the same words
          // collapses into it. A follow-up with nothing owed leaves nothing.
          setSessionState(threadId, (prev) => ({
            ...prev,
            messages: prev.messages
              .filter((m) => m.id !== assistantId)
              .map((m) => (m.id === userMsg.id && outcome.steered && outcome.pendingReplay ? { ...m, pendingDelivery: true } : m)),
          }));
          return;
        }

        if (!res.ok || !res.body) {
          const text = await res.text().catch(() => `status ${res.status}`);
          failedStatus = res.status;
          failedRetryAfter = resRetryAfter;
          throw new Error(text);
        }

        // Per-stream fold cursor — mutated by applyStreamEvent at tool_start /
        // delta and read at run end by unfoldTrailingAnswer.
        const fold: StreamFold = { foldedAnswerIdx: -1 };

        // Helper: update just the assistant message.  No-op once another loop
        // (reconnect/replay) has claimed this message — only the current owner
        // may mutate it, so concurrent loops can't both append the same deltas.
        const upd = (fn: (m: ChatMessage) => ChatMessage) => {
          if (!ownsStream(threadId, assistantId, streamToken)) return;
          setSessionState(threadId, (prev) => ({
            ...prev,
            messages: prev.messages.map((m) => m.id === assistantId ? fn(m) : m),
          }));
        };

        // Drain the SSE stream via the shared reader; the owner check stops it
        // once a reconnect supersedes this message.
        streamRead = true;
        for await (const evt of readSSEEvents(
          res.body, threadId, () => ownsStream(threadId, assistantId, streamToken),
        )) {
            switch (evt.type) {
              // Common message-state events (delta, reasoning, tool_start,
              // tool_end, tool_partial, progress, todos) — handled identically
              // here and in the reconnect loop, so the logic lives in one place.
              case "delta":
              case "progress":
              case "todos":
              case "reasoning":
              case "tool_start":
              case "tool_end":
              case "tool_args":
              case "tool_partial":
                upd((m) => applyStreamEvent(m, evt, fold));
                noteToolForRun(threadId, evt);
                // D99: the one assistant moves the page to the app whose
                // specialist it calls (`lib/shell/assistant.ts`). Live loop
                // ONLY: a reconnect replays old events, and a replay must not
                // move the page again.
                if (evt.type === "tool_start") {
                  emitAgentEvent("onDelegate", { name: String(evt.name ?? ""), threadId });
                  noteToolStart(String(evt.id ?? ""), String(evt.name ?? ""));
                }
                // Task #124: a write that ended tells the open app to read
                // again. Live loop ONLY, so a replay never does.
                if (evt.type === "tool_end") {
                  const endId = String(evt.id ?? "");
                  noteToolEnd(endId, String(evt.name ?? "") || toolNameOf(threadId, endId), !!evt.success);
                }
                break;
              // Nested delegation timeline — shared reducer (also used by the
              // reconnect loop, so a refresh mid-delegation replays it too).
              case "sub_agent_delta":
              case "sub_agent_tool_start":
              case "sub_agent_tool_end":
              case "sub_agent_error":
                upd((m) => applySubAgentEvent(m, evt));
                emitAgentEvent("onDelegate", { name: String(evt.agentName ?? ""), threadId });
                // Task #124: a specialist's step is a tool call too.
                if (evt.type === "sub_agent_tool_start") {
                  noteToolStart(String(evt.id ?? ""), String(evt.name ?? ""));
                } else if (evt.type === "sub_agent_tool_end") {
                  noteToolEnd(String(evt.id ?? ""), undefined, evt.success !== false);
                }
                break;
              case "done":
                sawDone = true;
                clearCardLog(threadId);
                upd((m) => applyStreamEvent(m, evt, fold));
                // RESUME-3a: a park settles the reply, and its card stays on
                // screen. A remount takes the card from the pending asks only.
                // A slot of a redraft still ends (C3).
                if (evt.parked === true) {
                  sawPark = true;
                  // Task 6226: a parked reply with no answer text says that it
                  // waits, with the words of the saved row (`lib/chatStop.ts`).
                  upd(withWaitingLine);
                  emitAgentEvent("onRunRested", { threadId });
                  break;
                }
                emitAgentEvent("onRunFinalized", { runId: String(evt.run_id ?? ""), threadId });
                break;
              case "state":
                upd((m) => ({ ...m, agentState: (evt.snapshot as Record<string, unknown>) ?? {} }));
                applyStateSnapshot(threadId, (evt.snapshot as Record<string, unknown>) ?? {});
                emitAgentEvent("onStateChanged", { state: evt.snapshot as Record<string, unknown>, threadId });
                break;
              case "state_delta":
                applyStateDelta(threadId, (evt.delta as Array<{ op: string; path: string; value?: unknown }>) ?? []);
                emitAgentEvent("onStateChanged", { stateDelta: evt.delta, threadId });
                break;
              case "custom": {
                const evtName = String(evt.name ?? "");
                // ASK-1b: a question card stands where it was asked.
                const place = QUESTION_EVENTS.has(evtName)
                  ? turnPlaceOf(getSessionState(threadId).messages.find((x) => x.id === assistantId))
                  : undefined;
                // A chat that mounts again draws the card of the run again.
                noteCardEvent(threadId, evtName, evt.value ?? evt.data, place);
                emitAgentEvent("onCustomEvent", { name: evtName, value: evt.value ?? evt.data, threadId, place });
                if ((evtName === "artifact_created" || evtName === "artifact_updated") && onArtifactRef.current) {
                  const data = (evt.value ?? evt.data) as Record<string, unknown> | undefined;
                  onArtifactRef.current({
                    path: String(data?.path ?? ""),
                    sha256: data?.sha256 ? String(data.sha256) : undefined,
                    size: data?.size != null ? Number(data.size) : undefined,
                    mimeType: data?.mime_type ? String(data.mime_type) : undefined,
                    quiet: isQuietArtifact(data),
                  });
                }
                // WS-62 CF-3: the page moves on the LIVE loop only. The
                // reconnect loop below has no such line, on purpose.
                if (evtName === NAVIGATE_EVENT) {
                  const data = (evt.value ?? evt.data) as Record<string, unknown> | undefined;
                  emitAgentEvent("onNavigate", {
                    path: String(data?.path ?? ""),
                    why: String(data?.why ?? ""),
                    threadId,
                  });
                }
                if (evtName === GUIDE_EVENT) {
                  const data = (evt.value ?? evt.data) as Record<string, unknown> | undefined;
                  emitAgentEvent("onGuide", { guideId: String(data?.guide_id ?? ""), threadId });
                }
                // CS-3b: the phase of the run shows as fixed words, until the
                // first real step. An unknown name draws nothing. Never kept.
                if (evtName === RUN_PHASE_EVENT) {
                  const word = phaseWordOf(evt.value ?? evt.data);
                  if (word) {
                    dispatchRun(threadId, { type: "phase", at: Date.now(), word });
                    upd((m) => (m.content.trim() || (m.toolEvents?.length ?? 0) > 0 ? m : { ...m, phaseWord: word }));
                  }
                  // A phase proves nothing moved: no run event follows it.
                  continue;
                }
                // Task 5843: the step-line mark stays on the message, so the
                // turn splits its step lines. It proves nothing moved, so no
                // run event follows it, and a later phase still shows.
                if (evtName === STEP_NARRATION_EVENT) {
                  upd((m) => withCustomEvent(m, evtName, evt.value ?? evt.data));
                  continue;
                }
                // SBX-21c: a quiet step shows fixed words on the run row. Only
                // the boolean `on` is read, and the event is never kept.
                if (evtName === QUIET_STEP_EVENT) {
                  const on = quietStepOf(evt.value ?? evt.data);
                  if (on !== null) {
                    dispatchRun(threadId, { type: "quiet", at: Date.now(), word: on ? QUIET_STEP_WORDS : null });
                    upd((m) => (!!m.quietStep === on ? m : { ...m, quietStep: on }));
                  }
                  break;
                }
                // HRD-6: the line of a slow step shows under that step. Live
                // loop ONLY, and never kept on the message's custom events.
                if (evtName === PROGRESS_EVENT) {
                  upd((m) => withProgressNotice(m, evt.value ?? evt.data));
                  break;
                }
                // HITL control events (ask_questions / ask_user / confirm) are
                // rendered by the inline ElicitationCard — they are NOT data to
                // display.  Storing them in customEvents made them surface in the
                // generic "Interactive view" AG-UI panel too, a duplicate that
                // never cleared after the user answered.  Skip persisting them;
                // the asking already shows in the thinking stream as a tool call.
                // CS-3a: the phase of the run is never kept either.
                if (!HITL_CONTROL_EVENTS.has(evtName) && evtName !== RUN_PHASE_EVENT && evtName !== NAVIGATE_EVENT && evtName !== GUIDE_EVENT && evtName !== PROGRESS_EVENT) {
                  upd((m) => withCustomEvent(m, evtName, evt.value ?? evt.data));
                }
                break;
              }
              case "error":
                // The code and the ref ride out of the loop with the raw text.
                throw new ChatRunError(String(evt.content ?? "Stream error"), evt.code, evt.ref);
            }
            // The step after this event, for the one run state.
            // An event that proves the run moved on settles its question.
            // ASK-1b: the chat asks the server whether each moved question still waits.
            {
              const moved = noteRunMoved(threadId, String(evt.type ?? ""));
              if (moved.length) emitAgentEvent("onCustomEvent", { name: QUESTION_MOVED, value: { request_ids: moved }, threadId });
            }
            if (evt.type !== "done" && ownsStream(threadId, assistantId, streamToken)) {
              const tail = getSessionState(threadId).messages;
              let m: ChatMessage | undefined;
              for (let i = tail.length - 1; i >= 0; i--) if (tail[i].id === assistantId) { m = tail[i]; break; }
              dispatchRun(threadId, { type: "event", at: Date.now(), step: stepOfMessage(m) });
            }
        }

        // Ensure streaming flag is cleared even if "done" was missing — via the
        // shared done reducer so the trailing-answer un-fold still runs (a
        // stream that ends without a done frame otherwise strands the final
        // answer inside the folded thinking timeline).
        upd((m) => applyStreamEvent(m, { type: "done" }, fold));
      } catch (err) {
        // An edit that failed before the server accepted it changed nothing.
        // An outage holds it (target and answer kept). Anything else is
        // answered as not sent.
        if (supersedes && !editAnswered) {
          if (getSessionState(threadId).abortController === controller) {
            setSessionState(threadId, (prev) => ({ ...prev, isLoading: false, abortController: null }));
          }
          if (isUpdateOutage({ status: failedStatus, gotResponse, err, retryAfter: failedRetryAfter }) && mayHold(threadId)) holdEdit(!!opts?.fromHold);
          else answerEdit({ ok: false, reason: EDIT_UNSENT });
          return;
        }
        // Browser-disconnect errors: the user refreshed, navigated away, or
        // the network dropped.  Don't surface these as agent errors — the
        // backend continues running and polling will recover the output.
        //
        // IMPORTANT: Only match browser-level network errors (TypeError /
        // DOMException).  Backend SSE error events (plain Error thrown by our
        // own code from "case 'error':" in the reader loop) MUST pass through
        // so the user sees them.  Otherwise legitimate backend failures like
        // "Load failed" (Copilot SDK model load error) get swallowed.
        const rawErr = err instanceof Error ? err.message : String(err);
        // The app is updating: the gateway did not take this send. Hold it
        // once, show ONE notice, and send it when the gateway is back. The
        // composer stays live (lib/chatRecovery.ts, incident 2026-10-09).
        // It goes out by itself three times at the most (`mayHold`, task
        // 6025). After that it is a refusal, with its error card and Retry.
        const outage = isUpdateOutage({ status: failedStatus, gotResponse, err, retryAfter: failedRetryAfter });
        if (outage && (followUp || mayHold(threadId))) {
          setSessionState(threadId, (prev) => ({
            ...prev,
            messages: prev.messages.filter((m) => m.id !== assistantId),
          }));
          // A follow-up holds no words, so it never goes in the held sends.
          // It asks again later, with a growing wait (`lib/chatSteer.ts`).
          if (followUp) { heldAgain = true; followUpAfterOutage(threadId); return; }
          holdForUpdate(threadId, userMsg.content, {
            userMsgId: userMsg.id, front: !!held, resume: opts?.resume, typed: opts?.typed,
          });
          heldAgain = true;
          settleSend("held");
          return;
        }
        // A follow-up is not a turn the member sent. A refusal of it draws
        // no card and no run-cap notice. A 409 or 429 asks again later, with
        // the same growing wait (round 2 of the review of #920).
        if (followUp && failedStatus !== null) {
          setSessionState(threadId, (prev) => ({
            ...prev,
            error: null,
            messages: prev.messages.filter((m) => m.id !== assistantId),
          }));
          if (failedStatus === 409 || failedStatus === 429) scheduleFollowUpRetry(threadId);
          else cancelFollowUp(threadId);
          return;
        }
        const lc = rawErr.toLowerCase();
        const isBrowserNetworkError =
          err instanceof TypeError || err instanceof DOMException;
        const isDisconnect =
          isBrowserNetworkError && !outage && (
            err instanceof DOMException && err.name === "AbortError" ||
            lc.includes("failed to fetch") ||
            lc.includes("fetch") ||
            lc.includes("network") ||
            lc.includes("load failed") ||
            lc.includes("aborted") ||
            lc.includes("bodystreambuffer") ||
            lc.includes("err_network") ||
            lc.includes("connection")
          );
        if (isDisconnect) {
          // Mark assistant as no longer streaming but keep the partial content.
          // The polling effect will pick up the completed message from Postgres.
          setSessionState(threadId, (prev) => ({
            ...prev,
            messages: prev.messages.map((m) =>
              m.id === assistantId ? { ...m, streaming: false, isThinkingActive: false } : m
            ),
          }));
          // Don't clear isLoading — let the polling effect handle recovery.
          settleSend("sent");
          return;
        }
        // One seam decides what the failure leaves in the thread: an error
        // card, or nothing when a surface recovers from a refused session.
        const outcome = settleFailedTurn({
          threadId,
          userMsgId: userMsg.id,
          assistantId,
          content: userMsg.content,
          rawErr,
          status: failedStatus,
          code: err instanceof ChatRunError ? err.code : null,
          ref: err instanceof ChatRunError ? err.ref : null,
          onSessionRefused: onSessionRefusedRef.current,
          // A card answer's words are the envelope the model reads: they
          // never go back to the composer. Its card stays open instead.
          // The words go back with their typed mark (D-PZ-37).
          onRunCapped: opts?.cardAnswer || !onRunCappedRef.current
            ? undefined
            : (words: string) => onRunCappedRef.current?.(words, opts?.typed === true, opts?.example === true),
          // Task 5635: a 503 with a Retry-After goes again ONCE, after that
          // wait. Its card shows while it waits. A 403 never goes again.
          retryAfter: failedRetryAfter,
          autoRetry: (cardId: string) => { retryRefusedRef.current?.(cardId); },
        });
        capped = outcome === "capped";
        settleSend("refused");
        runFailed = outcome === "error";
        if (outcome === "error") emitAgentEvent("onError", { error: rawErr, threadId });
      } finally {
        if (!capped && !heldAgain) confirmTurn();
        settleSend("sent");
        // If a reconnect/replay loop superseded us mid-stream it now owns the
        // message AND the shared loading/abort state. A superseded loop must NOT
        // reset isLoading/abortController or it would kill the live reconnect
        // (Stop button stops working, the spinner flickers off, and polling
        // clobbers the replay). Only the still-current owner clears them.
        const stillOwner = ownsStream(threadId, assistantId, streamToken);
        releaseStreamOwnership(threadId, assistantId, streamToken);
        // A Stop cleared the controller, and an edit may have started a new
        // run since, with a controller of its own. Only the loop whose
        // controller is still current (or none is) may clear the loading
        // state, or the old loop's late exit marks the new run idle.
        const currentController = getSessionState(threadId).abortController;
        if (stillOwner && (currentController === controller || currentController === null)) {
          setSessionState(threadId, (prev) => ({ ...prev, isLoading: false, abortController: null }));
          // The one run state hears how the loop ended. A stream that closed
          // with no terminal event is NOT done: the proxy's 310 s budget cut
          // the owner's long delegated run that way, and the chat went idle
          // while it ran. `finishing` asks the server (`lib/runStatus.ts`).
          const at = Date.now();
          if (runFailed) dispatchRun(threadId, { type: "failed", at });
          else if (sawDone) dispatchRun(threadId, { type: "stream_end", at, terminal: true, ...(sawPark ? { parked: true } : {}) });
          else if (streamRead || steeredLive) dispatchRun(threadId, { type: "stream_end", at, terminal: false });
          else dispatchRun(threadId, { type: "abandon", at });
        }
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [agentName, threadId, model, mode, systemContext],
  );

  // The held sends of an app update go out through the latest sender.
  useEffect(() => { registerSender(threadId, sendMessage); }, [threadId, sendMessage]);

  // ── Retry of a refused request (task 5635) ─────────────────────────────
  // A refused turn goes again as the SAME turn: its bubble and its id stay,
  // so the server saves no second row (the held-send path, `heldId`). The
  // row of a refused load or save goes, and the save line sends again.
  // Returns false for a card that is not a refusal, so the caller uses the
  // chat's one retry path (`lib/chatRetry.ts`).
  const retryRefused = useCallback((cardId: string): boolean => {
    const st = getSessionState(threadId);
    if (cardId === CHAT_SYNC_REFUSAL_ID) {
      unblockSave(threadId);
      clearSyncRefusal(threadId);
      return true;
    }
    const plan = refusedTurnOf(st.messages, cardId);
    if (!plan) return false;
    resetResends(threadId);
    setSessionState(threadId, (prev) => ({
      ...prev,
      error: null,
      messages: prev.messages.filter((m) => m.id !== cardId),
    }));
    void sendMessage(plan.content, { heldId: plan.turnId });
    return true;
  }, [threadId, sendMessage]);
  useEffect(() => { retryRefusedRef.current = retryRefused; }, [retryRefused]);

  // A save or a load of this thread that the server refused shows its row
  // (task 5635). A refused load may go again once, after its Retry-After:
  // the poll below asks at that time. A save that worked clears the row.
  useEffect(() => {
    // A save that a refusal blocked while this chat was not mounted emitted
    // to nobody. Show its row now, so the member gets Retry (task 5635).
    const blocked = saveBlockedBy(threadId);
    if (blocked) showSyncRefusal(threadId, blocked, { autoRetry: false });
    return onSaveRefused((r) => {
      if (r.sessionId !== threadId) return;
      if (r.status < 300) clearSyncRefusal(threadId);
      else showSyncRefusal(threadId, r, { autoRetry: !!r.load });
    });
  }, [threadId]);
  // The nav's run badge names the app of a run by its agent (WS-51 S1).
  useEffect(() => { setSessionAgent(threadId, agentName); }, [threadId, agentName]);
  const retryHeld = useCallback(() => { void retryHeldNow(threadId); }, [threadId]);

  // -- Steer (owner, 2026-10-12, `lib/chatSteer.ts`) ----------------------
  // Words sent while a run is live go into that run. The live stream keeps
  // going. If the run had ended, the server starts a new one, and this
  // follows its stream as a normal turn, in place of the steer's bubble.
  const steerMessage = useCallback(async (
    content: string, opts?: { cardAnswer?: CardAnswer | null; typed?: boolean; example?: boolean },
  ): Promise<SteerOutcome> => {
    // One id for the reply row, whether the steer folds in or starts a run.
    const replyId = nanoid();
    const card = opts?.cardAnswer ?? null;
    // §18.11 step 1: the member's own version of an open new-mail card.
    const draft = cardDraftRef.current?.() ?? [];
    // ASK-1: a card answer is no steer past the card, so it sends no picks.
    const picks = card ? null : (cardPicksRef.current?.() ?? null);
    const out = await sendSteer({
      threadId,
      text: content,
      // A card answer keeps its answered card in the steer box, and the
      // gateway saves it with the steer (review of #942).
      ...(card ? { marks: [cardAnswerMarker(card)] } : {}),
      // The tap of a starter pill under the brief can steer (task 7135).
      ...(opts?.example === true && !card ? { marks: [exampleAskMarker()] } : {}),
      buildBody: ({ message, userMessageId, userMessageTs, history }) => ({
        agentName: agentNameRef.current,
        message,
        messages: activeContextSlice(history)
          .filter((m, idx) => m.role !== "system" || (idx === 0 && isCompactionCheckpoint(m)))
          .map((m) => ({ role: m.role, content: m.content })),
        threadId,
        mode: modeRef.current,
        ...chatModelField(modelRef.current),
        context: systemContextRef.current ?? undefined,
        ...surfaceField(surfaceRef.current),
        thinkMode: thinkModeRef.current ?? "auto",
        assistantMessageId: replyId,
        userMessageId,
        userMessageTs,
        ...(card ? { cardAnswer: card } : {}),
        ...(opts?.example === true && !card ? { exampleAsk: true } : {}),
        ...(draft.length ? { cardDraft: draft } : {}),
        // ASK-1: the picks of a waiting question card, made before the words.
        ...(picks ? { cardPicks: picks } : {}),
        // WS-63 D-PZ-37: a steer carries the typed mark the same way a send
        // does. Only the composer sets it (`lib/typedMark.ts`).
        ...typedField(opts?.typed),
      }),
    });
    if (out.kind === "started") {
      void sendMessage(content, {
        heldId: out.bubbleId,
        adopt: { response: out.response, controller: out.controller, assistantId: replyId },
        ...typedField(opts?.typed),
      });
    }
    return out;
  }, [threadId, sendMessage]);

  // The follow-up: once the run this tab steered has ended, ask once for a
  // turn that answers any steer the run never read. The server answers 202
  // when the run read every one, and nothing draws.
  const steerOwed = !!sessionState.steerOwed;
  const outageNow = sessionState.outage;
  const recoveringNow = sessionState.recovering;
  // Task 6228: a Stop in flight holds the follow-up (`followUpDue`). A failed
  // Stop clears `stopping`, so the effect runs again then.
  const stoppingNow = !!sessionState.stopping;
  useEffect(() => {
    const st = getSessionState(threadId);
    if (!followUpDue(st, modeRef.current)) return;
    setSessionState(threadId, (prev) => ({ ...prev, steerOwed: false }));
    void sendMessage("", { steerFollowUp: true });
  }, [threadId, steerOwed, isLoading, outageNow, recoveringNow, stoppingNow, sendMessage]);

  const clearMessages = useCallback(() => {
    setSessionState(threadId, (prev) => ({ ...prev, messages: [], error: null }));
  }, [threadId]);

  // ── Attach to a live run (owner report, 2026-10-19) ──────────────────
  // One way in for every case that finds a run with no stream reading it:
  // a reload, a return to the page, a switch back to this chat, a second
  // tab, and a stream that ended with no terminal event while the run went
  // on (the proxy's 310 s budget, a restart, a lost network). The server's
  // list decides that a run is live (`lib/runStatus.ts`). This replays the
  // whole run from its first event and follows it live.
  //
  // The replay builds into a SHADOW copy of the message, and the copy
  // replaces the message only once it has caught up. The old loop blanked
  // the message first, so a reload showed an empty thinking container for a
  // moment, and a replay that came back empty left it blank.
  const attachCtrlsRef = useRef(new Set<AbortController>());
  const attach = useCallback(async (abortCtrl: AbortController, isCancelled: () => boolean) => {
    const st0 = getSessionState(threadId);
    // A stream already reads this thread: the live loop goes on, and a
    // replay beside it would only rebuild what it draws. Another attach may
    // hold the thread too. Either way the run state hears it, so the next
    // server list asks again (review of #1171, P2).
    if (st0.abortController || attachBusy(threadId)) {
      dispatchRun(threadId, { type: "attach_skipped", at: Date.now() });
      return;
    }
    _attaching.set(threadId, abortCtrl);
    attachCtrlsRef.current.add(abortCtrl);
    const release = () => {
      if (_attaching.get(threadId) === abortCtrl) _attaching.delete(threadId);
      attachCtrlsRef.current.delete(abortCtrl);
    };

    // The message to replay into: the one this tab saw the run stream into,
    // else a reply saved mid-stream, else the run's own saved row, else a
    // new placeholder. A run that the server names while this chat rests
    // is a NEW run (another tab, a phone, a room member): the run state
    // holds no message for it, and a finished reply is never its target
    // (review of #1171, P1).
    // RESUME-3d: a live continuation that the list names with its reply row
    // replays into that row, with no read of the saved rows
    // (`attachPickOf`).
    const pick = attachPickOf(st0.run, st0.messages, isInterruptedReply);
    // The server named ANOTHER run than the one this chat streamed (its
    // identity differs, re-review of #1171). A reply still marked streaming
    // is the old run's: it settles, and the new run never replays into it.
    const stale = st0.run.staleTail;
    if (stale) {
      setSessionState(threadId, (prev) => ({
        ...prev,
        messages: prev.messages.map((m) => (m.role === "assistant" && m.streaming
          ? { ...m, streaming: false, isThinkingActive: false }
          : m)),
      }));
    }
    let target = pick.target ?? undefined;
    if (pick.readSaved) {
      // The server saved the run's rows under THEIR ids: the member's turn
      // at run start (WS-51 S4), and the reply at each checkpoint of
      // `api/agent/chat/route.ts`. A run started elsewhere draws its prompt
      // here, and the replay goes into its own row, never a second one.
      const saved = ((await fetchMessagesFromDb(threadId).catch(() => [])) as ChatMessage[])
        .filter((m) => !isSuperseded(threadId, m.id) && !(m.role === "system" && m.content?.startsWith("__ERROR__")));
      if (!isCancelled()) {
        const reject = (shown: ChatMessage[]) => rejectFor(shown, st0.run.doneMessageId, stale);
        const now = getSessionState(threadId).messages;
        const plan = planReplay(saved, now, reject(now));
        if (plan.target) target = plan.target;
        // The rows go in by the server's order (task 4146,
        // `lib/chatOrder.ts`), never appended after the chat's own rows.
        setSessionState(threadId, (prev) => {
          const next = placeReplayRows(prev.messages, saved, planReplay(saved, prev.messages, reject(prev.messages)));
          return next === prev.messages ? prev : { ...prev, messages: next };
        });
      }
    }
    if (isCancelled()) { release(); return; }
    // A send may have started while this read the server. It owns the
    // thread, its controller and its Stop.
    if (getSessionState(threadId).abortController) {
      release();
      dispatchRun(threadId, { type: "attach_skipped", at: Date.now() });
      return;
    }
    // RESUME-3a (C2): a continuation whose reply row the server named replays
    // into that row, so the fold at its end draws no second bubble. The 200
    // names it (RESUME-3a), or the list does (RESUME-3d).
    const lastId = replayIdOf(target, pick.resumeId, nanoid);
    const lastContent = target?.content || "";
    const placeholder = !target;
    // No thinking flag yet: the status row says the run works, and the
    // bubble draws once the replay brings something.
    const fresh: ChatMessage = {
      id: lastId, role: "assistant", content: "", timestamp: Date.now(),
      streaming: true, toolEvents: [], progressLines: [], isThinkingActive: false,
      ...agentAuthor(agentNameRef.current),
    };
    setSessionState(threadId, (prev) => ({
      ...prev,
      error: null,
      isLoading: true,
      abortController: abortCtrl,
      messages: placeholder
        ? [...prev.messages, fresh]
        : prev.messages.map((m) => (m.id === lastId && !m.authorEmail
          // A turn restored from the local cache may predate the stamp.
          ? { ...m, ...agentAuthor(agentNameRef.current) }
          : m)),
    }));
    dispatchRun(threadId, { type: "attach", at: Date.now(), messageId: lastId });

    let reconToken: string | null = null;
    // How the replay ends: `terminal` after a `done`, `parked` when that
    // `done` was a park (RESUME-3a). RESUME-3b: a `run_resumed` opens it
    // again, so only the last `done` after it ends the replay.
    let end: ReplayEnd = REPLAY_OPEN;
    // RESUME-2d: the server kept this run from this reader (`withheld`).
    let withheldEnd = false;
    let streamed = false;
    try {
      const curState = getSessionState(threadId);
      const res = await fetch("/api/agent/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: abortCtrl.signal,
        body: JSON.stringify({
          agentName: agentNameRef.current,
          message: lastContent || "(reconnect)",
          messages: activeContextSlice(curState.messages)
            .filter((m, idx) => m.role !== "system" || (idx === 0 && isCompactionCheckpoint(m)))
            .map((m) => ({ role: m.role, content: m.content })),
          threadId,
          mode: modeRef.current,
          ...chatModelField(modelRef.current),
          context: systemContextRef.current ?? undefined,
          thinkMode: thinkModeRef.current ?? "auto",
          assistantMessageId: lastId,
          // No cursor: the replay is the WHOLE run (the stream is reset per
          // run), because the message is rebuilt from nothing. A cursor
          // replayed only the tail into the rebuilt message, and a second
          // return to the page lost the reply's start.
          reconnect: true,
        }),
      });

      // A reconnect that got steered (someone else's run took the thread
      // while we were away) has nothing to replay into — the running turn
      // owns the answer and polling will pick it up. §4.6.
      // Either way this loop streams nothing, so it gives up the loading
      // state it took above. Polling merges only while no controller is
      // set, so a kept controller froze the chat and the run badge (WS-51).
      if (res.status === 202) { releaseLoading(threadId, abortCtrl); return; }
      if (!res.ok || !res.body) { releaseLoading(threadId, abortCtrl); return; }  // Fall back to polling.

      reconToken = nanoid();
      claimStreamOwnership(threadId, lastId, reconToken);
      streamed = true;

      // The shadow: the message rebuilt from the replay. Every replayed
      // event lands here until it has caught up with what shows.
      const base = getSessionState(threadId).messages.find((m) => m.id === lastId);
      let shadow: ChatMessage | null = base ? {
        ...base,
        content: "",
        toolEvents: [],
        reasoningBlocks: [],
        // Reset segments too (Phase 3b): the delta reducer APPENDS to a
        // segment by id, so a kept one would double its text.
        segments: [],
        progressLines: [],
        customEvents: [],
        isThinkingActive: true,
        // CS-1: a run that this tab joins again has no first line, even in the tab that sent it.
        firstLine: undefined,
        // CS-3b: nor a phase. A joined run has none until a new one arrives.
        phaseWord: undefined,
        // SBX-21c: nor a quiet step. The replay sets it again, in order.
        quietStep: undefined,
        streaming: true,
      } : null;
      const hasBody = (m: ChatMessage | null | undefined) =>
        !!m && (!!m.content.trim() || (m.toolEvents?.length ?? 0) > 0 || (m.reasoningBlocks?.length ?? 0) > 0);
      const caughtUp = (sh: ChatMessage, cur: ChatMessage | undefined) =>
        !cur ||
        (sh.content.length >= cur.content.length &&
          (sh.toolEvents?.length ?? 0) >= (cur.toolEvents?.length ?? 0) &&
          (sh.reasoningBlocks?.length ?? 0) >= (cur.reasoningBlocks?.length ?? 0));
      const commit = () => {
        if (!shadow) return;
        const sh = shadow;
        shadow = null;
        setSessionState(threadId, (prev) => ({
          ...prev,
          messages: prev.messages.map((m) => {
            if (m.id !== lastId) return m;
            // A card the replay did not bring stays: each list only grows.
            const keep = (m.customEvents?.length ?? 0) > (sh.customEvents?.length ?? 0);
            return keep ? { ...sh, customEvents: m.customEvents } : sh;
          }),
        }));
      };
      // A replay that stops short of what shows still commits once it has
      // brought something, so the live events after it draw.
      let commitTimer: ReturnType<typeof setTimeout> | null = null;
      const armCommit = () => {
        if (commitTimer || !shadow) return;
        commitTimer = setTimeout(() => {
          commitTimer = null;
          if (hasBody(shadow) && reconToken && ownsStream(threadId, lastId, reconToken)) commit();
          else armCommit();
        }, 1_500);
      };

      // Per-stream fold cursor (mirror of the live loop).
      const fold: StreamFold = { foldedAnswerIdx: -1 };

      // Update helper: applies changes ONLY to the specific message we're
      // replaying into (matched by lastId), through the shadow until it has
      // caught up.
      const updLast = (fn: (m: ChatMessage) => ChatMessage) => {
        // No-op once a newer loop has claimed this message (see ownsStream).
        if (!reconToken || !ownsStream(threadId, lastId, reconToken)) return;
        if (shadow) {
          shadow = fn(shadow);
          const cur = getSessionState(threadId).messages.find((m) => m.id === lastId);
          if (caughtUp(shadow, cur)) commit();
          else armCommit();
          return;
        }
        setSessionState(threadId, (prev) => ({
          ...prev,
          messages: prev.messages.map((m) =>
            m.id === lastId ? fn({ ...m, isThinkingActive: m.streaming ? true : m.isThinkingActive }) : m
          ),
        }));
      };
      const noteEvent = () => {
        const m = shadow ?? getSessionState(threadId).messages.find((x) => x.id === lastId);
        dispatchRun(threadId, { type: "event", at: Date.now(), step: stepOfMessage(m) });
      };

      try {
        for await (const evt of readSSEEvents(
          res.body, threadId, () => !!reconToken && ownsStream(threadId, lastId, reconToken),
        )) {
            // RESUME-3b: the end of the replay is the last `done` after the
            // last `run_resumed` (`lib/chatResume.ts`). Every frame passes.
            end = replayEndAfter(end, evt);
            switch (evt.type) {
              // Common message-state events — same handling as the live loop
              // (see applyStreamEvent).  A replayed stream never carries todos,
              // but routing it through the shared reducer is harmless.
              case "delta":
              case "reasoning":
              case "progress":
              case "tool_start":
              case "tool_end":
              case "tool_args":
              case "tool_partial":
                updLast((m) => applyStreamEvent(m, evt, fold));
                noteToolForRun(threadId, evt);
                break;
              // Nested delegation timeline — same shared reducer as the live
              // loop.  Without these cases a refresh mid-delegation dropped
              // the sub-agent's text and tool rows from the replayed message.
              case "sub_agent_delta":
              case "sub_agent_tool_start":
              case "sub_agent_tool_end":
              case "sub_agent_error":
                updLast((m) => applySubAgentEvent(m, evt));
                break;
              case "custom": {
                // Mirror the live loop so a HITL question pending when the page
                // was refreshed re-shows its card on reconnect (the "restored
                // question session" path).  HITL control events drive the
                // ElicitationCard via the subscriber and are NOT stored as
                // displayable customEvents (no duplicate "Interactive view").
                const evtName = String(evt.name ?? "");
                // ASK-1b: a question card stands where it was asked. The place
                // comes from the copy that the replay builds, never from the
                // saved reply, which may hold what came after the question.
                const place = QUESTION_EVENTS.has(evtName)
                  ? turnPlaceOf(shadow ?? getSessionState(threadId).messages.find((x) => x.id === lastId))
                  : undefined;
                // A chat that mounts again draws the card of the run again.
                noteCardEvent(threadId, evtName, evt.value ?? evt.data, place);
                emitAgentEvent("onCustomEvent", { name: evtName, value: evt.value ?? evt.data, threadId, place });
                if ((evtName === "artifact_created" || evtName === "artifact_updated") && onArtifactRef.current) {
                  const data = (evt.value ?? evt.data) as Record<string, unknown> | undefined;
                  onArtifactRef.current({
                    path: String(data?.path ?? ""),
                    sha256: data?.sha256 ? String(data.sha256) : undefined,
                    size: data?.size != null ? Number(data.size) : undefined,
                    mimeType: data?.mime_type ? String(data.mime_type) : undefined,
                    quiet: isQuietArtifact(data),
                  });
                }
                // HRD-6: this loop replays the run, then follows it LIVE. The
                // replay brings each line and its clear in order, so the end
                // state is the true one: a line that still runs shows, and a
                // line that ended or went to a card is gone. Never saved.
                if (evtName === PROGRESS_EVENT) {
                  updLast((m) => withProgressNotice(m, evt.value ?? evt.data));
                }
                // CS-3b: a run phase that arrives on a joined run shows as fixed words, and
                // only until the first real event. The replay never keeps it on the message.
                if (evtName === RUN_PHASE_EVENT) {
                  const word = phaseWordOf(evt.value ?? evt.data);
                  if (word) {
                    dispatchRun(threadId, { type: "phase", at: Date.now(), word });
                    updLast((m) => (m.content.trim() || (m.toolEvents?.length ?? 0) > 0 ? m : { ...m, phaseWord: word }));
                  }
                  // A phase proves nothing moved: no run event follows it.
                  continue;
                }
                // Task 5843: the step-line mark, as in the live loop: kept, and
                // no run event follows it.
                if (evtName === STEP_NARRATION_EVENT) {
                  updLast((m) => withCustomEvent(m, evtName, evt.value ?? evt.data));
                  continue;
                }
                // SBX-21c: the replay brings each quiet "on" and "off" in order,
                // so the row ends in the true state. Never kept on the message.
                if (evtName === QUIET_STEP_EVENT) {
                  const on = quietStepOf(evt.value ?? evt.data);
                  if (on !== null) {
                    dispatchRun(threadId, { type: "quiet", at: Date.now(), word: on ? QUIET_STEP_WORDS : null });
                    updLast((m) => (!!m.quietStep === on ? m : { ...m, quietStep: on }));
                  }
                  break;
                }
                // A replayed `navigate` moves no page (WS-62 CF-3 done-when 6),
                // and it draws nothing either. CS-3a: nor does a run phase.
                if (!HITL_CONTROL_EVENTS.has(evtName) && evtName !== RUN_PHASE_EVENT && evtName !== NAVIGATE_EVENT && evtName !== GUIDE_EVENT && evtName !== PROGRESS_EVENT) {
                  updLast((m) => withCustomEvent(m, evtName, evt.value ?? evt.data));
                }
                break;
              }
              case "done":
                clearCardLog(threadId);
                // Restore a trailing answer folded into the timeline (turn ended
                // on a tool call) and mark the message settled — the shared
                // reducer does the un-fold + streaming:false in one update.
                updLast((m) => applyStreamEvent(m, evt, fold));
                // RESUME-3a: a park, as in the live loop. The card stays, and
                // a slot of a redraft ends (C3).
                // Task 6226: the waiting line, as in the live loop.
                if (end.parked) updLast(withWaitingLine);
                if (end.parked) emitAgentEvent("onRunRested", { threadId });
                withheldEnd = evt.withheld === true;
                break;
              case RUN_RESUMED_FRAME:
                // RESUME-3b, case A: the parked run goes on in this reply, so
                // the reply streams again after a `done` in the middle.
                // Task 6226: the waiting line of the park goes, so the
                // resumed reply never shows it.
                updLast(withoutWaitingLine);
                updLast((m) => ({ ...m, streaming: true, isThinkingActive: true }));
                break;
              case "error":
                // RUN-CEIL-1 (task 4718): the one failure that a joined run
                // shows with a notice. The replay commits first, so the reply
                // that stays above the notice is whole.
                if (evt.code === "answer_cap" && reconToken && ownsStream(threadId, lastId, reconToken)) {
                  if (shadow && hasBody(shadow)) commit();
                  shadow = null;
                  settleReplayedCap(threadId, lastId, evt);
                  break;
                }
                // The agent emitted an error during its run (e.g. Copilot
                // SDK "Load failed" during model warmup).  Don't abort the
                // entire reconnection — the agent may have recovered and
                // produced output afterward.  The error will be surfaced
                // alongside the recovered content.
                updLast((m) => ({
                  ...m,
                  customEvents: [
                    ...(m.customEvents ?? []),
                    { name: "agent_error", value: evt.content ?? evt.message ?? "Agent error" },
                  ],
                }));
                break;
            }
            // ASK-1b: the chat asks the server whether each moved question still waits.
            {
              const moved = noteRunMoved(threadId, String(evt.type ?? ""));
              if (moved.length) emitAgentEvent("onCustomEvent", { name: QUESTION_MOVED, value: { request_ids: moved }, threadId });
              // The same for an approval card, in a replay only.
              const approvals = approvalsMoved(threadId, String(evt.type ?? ""));
              if (approvals.length) emitAgentEvent("onCustomEvent", { name: APPROVAL_MOVED, value: { request_ids: approvals }, threadId });
            }
            if (evt.type !== "done" && evt.type !== "error") noteEvent();
        }
      } finally {
        if (commitTimer) clearTimeout(commitTimer);
        // The replay came back with something: it is the message now. An
        // empty one (the stream expired) keeps what shows, and polling
        // fills it from the saved row.
        if (shadow && hasBody(shadow)) commit();
        else shadow = null;
      }
      if (!end.terminal) updLast((m) => ({ ...m, streaming: false, isThinkingActive: false }));
      else updLast((m) => applyStreamEvent(m, { type: "done" }, fold));
    } catch {
      // Reconnect failed (network error, timeout, etc.) — polling handles it.
    } finally {
      if (_attaching.get(threadId) === abortCtrl) _attaching.delete(threadId);
      attachCtrlsRef.current.delete(abortCtrl);
      // Release replay ownership iff we still hold it (a newer loop that
      // superseded us keeps its own claim).
      if (reconToken) releaseStreamOwnership(threadId, lastId, reconToken);
      if (!isCancelled()) {
        const after = getSessionState(threadId).messages.find((m) => m.id === lastId);
        const recovered = !!after && (
          !!after.content.trim() || (after.toolEvents?.length ?? 0) > 0 || (after.reasoningBlocks?.length ?? 0) > 0
        );
        // A placeholder that got nothing goes: no empty bubble stays.
        if (placeholder && !recovered) {
          setSessionState(threadId, (prev) => ({ ...prev, messages: prev.messages.filter((m) => m.id !== lastId) }));
        }
        // This loop gives up its loading state on EVERY exit. A kept
        // controller froze the polling merge and showed Stop forever.
        releaseLoading(threadId, abortCtrl);
        setSessionState(threadId, (prev) => ({
          ...prev,
          // Nothing came back: polling fills the reply from the saved row.
          // A withheld run is not this reader's: nothing to recover.
          recovering: !recovered && !withheldEnd,
          runStatus: recovered || withheldEnd ? "idle" : "recovering",
        }));
        // The run state hears how the stream ended. With no terminal event
        // the server answers whether the run goes on.
        // No stream: the next attach waits longer (`attach_failed`), so a run
        // that cannot replay is never asked in a loop.
        // RESUME-2d: a withheld end is no "Done". The chat rests and does not
        // attach to that run again while the server lists it.
        if (streamed && withheldEnd) dispatchRun(threadId, { type: "attach_withheld", at: Date.now() });
        else if (streamed) dispatchRun(threadId, { type: "stream_end", at: Date.now(), terminal: end.terminal, ...(end.terminal && end.parked ? { parked: true } : {}) });
        else dispatchRun(threadId, { type: "attach_failed", at: Date.now() });
      }
    }
  }, [threadId]);

  // ── On mount: hear the server once ────────────────────────────────────
  // A reload, a return to the page and a session switch all land here. A
  // live phase kept in the store from before, with no stream now, shows
  // "checking" until the server answers (`remount`, review of #1171). The
  // answer is the next complete poll of the one shared poller, which the
  // reconcile effect below asks for: no second request. A live run then
  // re-attaches through the run state's `attach` flag.
  useEffect(() => {
    const abortCtrl = new AbortController();
    let cancelled = false;
    dispatchRun(threadId, { type: "remount", at: Date.now(), streamOpen: !!getSessionState(threadId).abortController });

    (async () => {
      const state = getSessionState(threadId);
      const last = state.messages[state.messages.length - 1];
      // Only the saved `streaming` flag starts a recovery. A punctuation guess
      // used to, and a finished reply that ends in a list, table or card then
      // showed "Reconnecting…" and a Stop button on every reopen.
      const localInterrupted = isInterruptedReply(last);

      // Server truth: is an agent actually running for this thread? No
      // answer within 6 s reads as "unknown", and polling recovers.
      const row = await new Promise<LiveRun | null | undefined>((resolve) => {
        let off: () => void = () => {};
        let timer: ReturnType<typeof setTimeout> | null = null;
        const done = (v: LiveRun | null | undefined) => {
          off();
          if (timer) clearTimeout(timer);
          resolve(v);
        };
        off = subscribeLiveRunsPolls(() => done(getLiveRuns().find((r) => r.threadId === threadId) ?? null));
        timer = setTimeout(() => done(undefined), 6_000);
        abortCtrl.signal.addEventListener("abort", () => done(undefined));
      });
      if (cancelled) return;
      // A parked question has no run to attach to: its card comes back
      // from the server (WS-51 S2).
      const serverActive = !!row && (row.state !== "needs_input" || row.live !== false);

      setSessionState(threadId, (prev) => ({
        ...prev,
        runStatus: serverActive ? "running" : localInterrupted ? "recovering" : "idle",
      }));

      // ── Non-active interruption: let polling recover from Postgres ──
      // The server runs nothing, but the last local message was cut mid-
      // stream. Polling fetches the settled content from Postgres.
      if (!serverActive && localInterrupted) {
        setSessionState(threadId, (prev) => ({ ...prev, recovering: true, runStatus: "recovering" }));
      }
    })();

    return () => {
      cancelled = true;
      abortCtrl.abort();
      // The catch and finally above write nothing once cancelled, so the
      // loading state this loop took would outlive it (WS-51 S1).
      releaseLoading(threadId, abortCtrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threadId]);

  // ── The one run state: reconcile with the server ──────────────────────
  // The chat hears every complete poll of the shared run list
  // (`lib/liveRuns.ts`) and feeds it to `lib/runStatus.ts`. That is how a
  // run finished while the page was away ends as "done", how a run the
  // stream lost goes on showing, and how nothing stays "working" forever.
  useEffect(() => {
    const keepAlive = subscribeLiveRuns(() => {});
    const offPolls = subscribeLiveRunsPolls((at) => {
      const row = getLiveRuns().find((r) => r.threadId === threadId) ?? null;
      dispatchRun(threadId, {
        type: "server", at, run: row,
        streamOpen: !!getSessionState(threadId).abortController,
      });
    });
    refreshLiveRuns();
    const ctrls = attachCtrlsRef.current;
    return () => {
      offPolls();
      keepAlive();
      // A re-attach this chat started ends with it. The run goes on, and
      // the next mount attaches again.
      for (const c of [...ctrls]) {
        c.abort();
        releaseLoading(threadId, c);
      }
      ctrls.clear();
    };
  }, [threadId]);

  const runPhase = sessionState.run.phase;
  const restBlind = sessionState.run.restBlind;
  // A remount's "checking" was seen, so the cards on screen came from the log.
  const wasCheckingRef = useRef(false);
  const checkingNow = sessionState.run.checking;
  useEffect(() => { if (checkingNow) wasCheckingRef.current = true; }, [checkingNow]);
  const runShows = isLivePhase(runPhase) || runPhase === "parked";
  // The clock: a stale state settles (`STALE_MS`, `FINISH_MAX_MS`).
  useEffect(() => {
    if (!runShows) return;
    const t = setInterval(() => {
      dispatchRun(threadId, {
        type: "tick", at: Date.now(), streamOpen: !!getSessionState(threadId).abortController,
      });
    }, 2_000);
    return () => clearInterval(t);
  }, [threadId, runShows]);
  // The run's step from the server, while it shows (WS-51 S3): after a
  // reload it names the step before the stream re-attaches.
  useEffect(() => (runShows ? wantLiveSteps() : undefined), [runShows]);
  // A stream ended with no terminal event: ask the server now. A run that
  // ended or stopped asks too, so the list's dot and the nav badge follow at
  // once and not up to one poll later.
  useEffect(() => {
    if (runPhase === "finishing" || runPhase === "done" || runPhase === "stopped") refreshLiveRuns();
    // A remount drew the cards of the run again from the log. If the server
    // then says the run ended while the chat was away, those cards wait no
    // more: the run is finalized here, as its `done` would have done. A cut
    // stream with NO remount keeps its card, so an answer still goes
    // (the restart path, `chat-card-restart.spec.ts`).
    const resting = isRestingPhase(runPhase);
    if (runPhase === "working" || runPhase === "waiting_for_you") wasCheckingRef.current = false;
    if (resting && wasCheckingRef.current) {
      wasCheckingRef.current = false;
      if (getCardLog(threadId).length > 0) {
        clearCardLog(threadId);
        emitAgentEvent("onRunFinalized", { runId: "", threadId });
      }
    }
    // Every end of a run clears the log: a `done`, a failure, a Stop, and a
    // run the server stopped listing (review of #1171, P2). A later mount at
    // rest then redraws no stale card. The card on screen now stays: a cut
    // stream's answer still goes by the restart path.
    if (resting) clearCardLog(threadId);
    // §18.11 step 7: a slot of a redraft ends with ANY end of a run. A Stop, a
    // failed model call and an end on the attach stream emit no
    // `onRunFinalized`, and the slot would then spin with no button. A rest
    // that only the settle of `FINISH_MAX_MS` made waits for a server list.
    if (restConfirmed({ phase: runPhase, restBlind })) emitAgentEvent("onRunRested", { threadId });
  }, [runPhase, restBlind, threadId]);
  // A new run (another run key) has none of the old run's cards.
  const runKeyNow = sessionState.run.runKey;
  const runKeyRef = useRef<string | null>(runKeyNow);
  useEffect(() => {
    if (runKeyRef.current && runKeyNow && runKeyNow !== runKeyRef.current) clearCardLog(threadId);
    runKeyRef.current = runKeyNow;
  }, [runKeyNow, threadId]);
  // The server lists a live run that no stream reads: attach to it.
  const wantAttach = sessionState.run.attach;
  useEffect(() => {
    if (!wantAttach) return;
    const ctrl = new AbortController();
    void attach(ctrl, () => ctrl.signal.aborted);
  }, [wantAttach, attach]);

  const stopGeneration = useCallback((source?: CancelSource): Promise<string | null> => {
    // 1. Tell the backend to ACTUALLY cancel the run.  Without this the agent
    //    keeps executing detached server-side (burning tokens, writing files)
    //    because it's decoupled from the HTTP response lifecycle. The chat
    //    says "Stopping" until the server answers, and never says "stopped"
    //    for a cancel that failed (UXD-4, `lib/chatStop.ts`). An edit awaits
    //    the returned promise, so the new run starts only after the old one
    //    stopped. It resolves with the reason of a failure, else null.
    // The stream this Stop is for. A run that ends by itself in the wait,
    // and a new send after it, must not be stopped by this late answer.
    const stoppedStream = getSessionState(threadId).abortController;
    setSessionState(threadId, stopStarted);
    return cancelRun(threadId, undefined, source).then((out) => {
      if (!out.ok) {
        // The run stays live: its stream keeps reading, and Stop tries again.
        setSessionState(threadId, (prev) => stopFailed(prev, out.reason));
        return out.reason;
      }
      const streamNow = getSessionState(threadId).abortController;
      if (streamNow && streamNow !== stoppedStream) {
        setSessionState(threadId, (prev) => ({ ...prev, stopping: false }));
        return null;
      }
      // 2. Abort the local SSE fetch (stops the browser reading the stream).
      getSessionState(threadId).abortController?.abort();
      // 3. Clear loading/recovering state so the UI reflects idle (don't wait
      //    for the next polling tick to clear the stale flag).
      setSessionState(threadId, stopConfirmed);
      cancelFollowUp(threadId);
      // Task 6228: a reply with no answer text says that it stopped, with
      // the words that the server saves (`lib/chatStop.ts` stoppedLine).
      // Only when the gateway stopped a run: a run that had already ended
      // keeps its reply as it is.
      if (out.cancelled) {
        setSessionState(threadId, (prev) => {
          const messages = withStoppedLine(prev.messages);
          return messages === prev.messages ? prev : { ...prev, messages };
        });
      }
      dispatchRun(threadId, { type: "stop", at: Date.now() });
      clearCardLog(threadId);
      return null;
    });
  }, [threadId]);

  // ── Reconnection & cross-device polling ─────────────────────────────
  // Three-tier polling (always runs, even while a stream appears active):
  //   1. Recovery poll (1.5s): when recovering=true (stream was interrupted
  //      by refresh and we're actively pulling content from Postgres).
  //   2. Fast poll (3s): when the last assistant message looks incomplete
  //      (no terminal punctuation) but we're not in recovery mode.
  //   3. Slow poll (30s): always runs, picks up messages from other devices
  //      without requiring a session switch.
  //
  // We poll even when isLoading because the browser may have aborted the
  // SSE fetch on refresh/navigation, leaving the chatStore in a stale
  // loading state.  The backend continues running regardless, so polling
  // lets us recover the persisted messages.
  useEffect(() => {
    const last = messages[messages.length - 1];
    const lastIncomplete =
      last?.role === "assistant" &&
      last.content &&
      (last.streaming || !/[.?!]\s*$/.test(last.content.trim()));

    // If the store says we're loading but no abortController is present,
    // the stream was lost (browser refresh / tab close).  Clear the stale
    // loading flag so polling can take over immediately.
    if (isLoading) {
      const current = getSessionState(threadId);
      if (!current.abortController) {
        // Stale loading flag from a lost connection — clear it.
        setSessionState(threadId, (prev) => ({ ...prev, isLoading: false }));
      }
      // Regardless, still poll so we don't miss messages.
    }

    // A refused load or save shows its row, and nothing polls in silence
    // behind it (task 5635). Only the member's Retry, or the one automatic
    // retry of a 503, asks again.
    const refusalRow = messages.find((m) => m.id === CHAT_SYNC_REFUSAL_ID);
    const refusal = refusalRow ? refusalViewOf(refusalRow) : null;
    if (refusalRow && !refusal?.retryAt) return;

    let cancelled = false;
    let pollTimer: ReturnType<typeof setTimeout>;

    // Track the last known message count so we only update on change
    let lastKnownCount = messages.length;

    // Recovery timeout: set when recovering is first detected, cleared when done.
    let recoveryStartedAt = 0;

    // The composer is never dead (incident 2026-10-09). A recovery that has
    // heard nothing for STALE_RUN_MS falls back to idle, and the last answer
    // gets the interrupted notice, with Continue.
    const settleStale = () => {
      const cur = getSessionState(threadId);
      // The server still lists the run: a long silent step is no stale
      // recovery, and the reply must not be marked interrupted.
      if (serverHoldsRun(cur.run, Date.now())) {
        recoveryStartedAt = 0;
        return;
      }
      if (!cur.recovering && cur.runStatus === "idle") { recoveryStartedAt = 0; return; }
      if (!recoveryStartedAt) recoveryStartedAt = Date.now();
      if (!isStaleRecovery({
        recovering: cur.recovering, runStatus: cur.runStatus,
        hasLiveStream: !!cur.abortController, since: recoveryStartedAt, now: Date.now(),
      })) return;
      recoveryStartedAt = 0;
      setSessionState(threadId, idleAfterStaleRecovery);
    };
    const pollAgain = (ms: number) => {
      settleStale();
      if (!cancelled) pollTimer = setTimeout(poll, ms);
    };

    const poll = async () => {
      if (cancelled) return;
      try {
        // Poll only the most recent window — polling exists to pick up the
        // latest assistant message growing / new turns, never to backfill old
        // history (that's loadOlderHistory's job).  The content-aware merge
        // below only updates/appends by id, so older loaded messages are kept.
        const res = await fetch(
          `/api/chat/sessions/${threadId}/messages?limit=50`,
          { signal: AbortSignal.timeout(5000) }
        );
        // A failed poll used to end the polling for good, and a recovery
        // then stayed "Reconnecting…" with a Stop button until a reload.
        // A 403, a room-check 503 or another 5xx shows its row and
        // stops here (task 5635): the poll asked again every 10 s in silence.
        // An app update (502, 504, a bare 503) keeps the poll alive, so the
        // recovery fallback can fire, and the shell's outage notice shows.
        const pollRetryAfter = res.ok ? null : roomCheckRetryAfter(res.headers);
        const refusedPoll = !res.ok && refusalShowsRow(res.status, pollRetryAfter);
        if (refusedPoll) {
          const text = await res.text().catch(() => "");
          showSyncRefusal(threadId, { status: res.status, text, retryAfter: pollRetryAfter }, { autoRetry: true });
          return;
        }
        // A 401 says the session ended (task 6025). Only a recovery asks on,
        // until it falls back to idle.
        if (res.status === 401 && !getSessionState(threadId).recovering) return;
        if (!res.ok) { pollAgain(10000); return; }
        // A load that works says nothing about a blocked save line: its row
        // stays until Retry, so the line never stops in silence (task 5635).
        if (!saveBlockedBy(threadId)) clearSyncRefusal(threadId);
        // The gateway serves this endpoint in camelCase (chat.py
        // _render_message) and always has. This mapper read snake_case, so
        // every recovery poll rebuilt messages with an empty tool timeline, no
        // reasoning, no todos and no generative-UI cards. The "only grows"
        // merge below hid it for messages the browser had already streamed —
        // but a message it had NOT (a refresh mid-run, and now another
        // participant's turn arriving) came back stripped.
        const remote = await res.json() as Array<{
          id: string; role: string; content: string;
          timestamp: number; toolEvents?: unknown[];
          progressLines?: string[]; reasoning?: string | null;
          agentState?: Record<string, unknown> | null;
          customEvents?: unknown[];
          authorEmail?: string | null;
          authorKind?: "human" | "agent" | "system" | null;
          redacted?: boolean;
          redactedCaps?: string[];
        }>;
        if (!Array.isArray(remote) || remote.length === 0) { pollAgain(10000); return; }

        // Map remote format to ChatMessage.  Drop stale __ERROR__ system
        // messages persisted by older builds — transient errors must never
        // resurface via polling.
        const remoteMsgs: ChatMessage[] = foldFailedTurns(remote
          .filter((r) => !(r.role === "system" && (r.content ?? "").startsWith("__ERROR__")))
          .map((r) => ({
          id: r.id,
          role: r.role as "user" | "assistant" | "system",
          content: r.content ?? "",
          timestamp: r.timestamp ?? Date.now(),
          toolEvents: (r.toolEvents as ToolEvent[]) ?? [],
          progressLines: r.progressLines ?? [],
          // Split WITHOUT dropping empty segments — block indices must stay
          // aligned with each tool's reasoningCutoff (empty sentinels are
          // skipped at render time instead).
          reasoningBlocks: parseReasoning(r.reasoning),
          agentState: r.agentState ?? undefined,
          // Restore the todo list from agent_state (where it was persisted
          // by persistAssistantMessage).  Mirrors the mapping in
          // sessions.ts fetchMessagesFromDb so the Todos panel survives
          // polling recovery after a page refresh mid-stream.
          todos: (
            (r.agentState as Record<string, unknown> | null)
              ?.todos as { id: string; title: string; status: string }[] | undefined
          ),
          // Restore real message segments (Phase 3b) so segment-native
          // rendering survives a reload/poll — the renderer prefers these over
          // the folded content when present.
          segments: (
            (r.agentState as Record<string, unknown> | null)
              ?.segments as { id: string; text: string }[] | undefined
          ),
          customEvents: (r.customEvents as Array<{ name: string; value: unknown }>) ?? [],
          // `null` means a pre-authorship row — keep it undefined so the
          // bubble falls back to the un-attributed rendering.
          authorEmail: r.authorEmail ?? undefined,
          authorKind: r.authorKind ?? undefined,
          redacted: r.redacted || undefined,
          redactedCaps: r.redactedCaps,
        })));

        // Content-aware merge.  Handles two recovery cases:
        //   (a) New messages appended on the server (count grew).
        //   (b) The same assistant message got LONGER content while we were
        //       away (refresh recovery) — count is unchanged but content grew.
        const cur = getSessionState(threadId);
        // Skip merge entirely if we're actively streaming locally (live SSE
        // is authoritative — avoid clobbering it with slightly-stale polls).
        if (cur.abortController) {
          pollTimer = setTimeout(poll, 3000);
          return;
        }

        const fresh: ChatMessage[] = [];
        for (const rm of remoteMsgs) {
          // An edit removed this row. A read from before the gateway's
          // delete must not bring it back (lib/chatEdit.ts tombstones).
          if (isSuperseded(threadId, rm.id)) continue;
          fresh.push(rm);
        }
        // The one merge of server rows (task 4146, `lib/chatOrder.ts`): a
        // row of the same id only grows, and a new row takes its place by
        // the server's order. Appending one put a prompt after its reply.
        const merged = mergePolledRows(cur.messages, fresh);
        const changed = merged !== cur.messages;

        if (changed) {
          lastKnownCount = merged.length;
          setSessionState(threadId, (prev) => ({
            ...prev,
            // Clear loading once we've recovered settled content.
            isLoading: prev.abortController ? prev.isLoading : false,
            messages: merged,
          }));
        }

        // Determine next poll interval and whether to clear recovering.
        const updatedLast = remoteMsgs[remoteMsgs.length - 1];
        const stillIncomplete =
          updatedLast?.role === "assistant" &&
          updatedLast.content &&
          !/[.?!]\s*$/.test(updatedLast.content.trim());

        // Clear recovering if the server message looks settled (ends with
        // punctuation) or we've been in recovery for >45s.
        const curRecovering = getSessionState(threadId).recovering;
        // While the server lists the run as live, neither a full stop nor
        // the 45 s clock ends the recovery: the run goes on (review of
        // #1171, P2). The run state settles it when the server lets go.
        if (curRecovering && serverHoldsRun(getSessionState(threadId).run, Date.now())) {
          recoveryStartedAt = Date.now();
        } else if (curRecovering) {
          // Track when recovery first started.
          if (!recoveryStartedAt) recoveryStartedAt = Date.now();
          const recoveryAge = Date.now() - recoveryStartedAt;
          if (!stillIncomplete || recoveryAge > 45000) {
            setSessionState(threadId, (prev) => ({ ...prev, recovering: false, runStatus: "idle" }));
            recoveryStartedAt = 0;
          }
        } else {
          recoveryStartedAt = 0;
        }

        if (!cancelled) {
          // Recovery mode: fast 1.5s polling. Incomplete: 3s. Settled: 30s.
          const curStillRecovering = getSessionState(threadId).recovering;
          const interval = curStillRecovering ? 1500 : stillIncomplete ? 3000 : 30000;
          pollTimer = setTimeout(poll, interval);
        }
      } catch {
        pollAgain(10000);
      }
    };

    // Start polling: always fast initially (2s) when there are messages,
    // let the poll function dynamically adjust based on recovering/incomplete state.
    const hasMessages = messages.length > 0;
    const initialInterval = hasMessages ? 2000 : 30000;
    // The one automatic retry of a 503 waits for its Retry-After.
    pollTimer = setTimeout(poll, refusal?.retryAt ? Math.max(0, refusal.retryAt - Date.now()) : initialInterval);

    return () => { cancelled = true; clearTimeout(pollTimer); };
  }, [threadId, messages, isLoading]);

  const recovering = getSessionState(threadId).recovering;
  const runStatus = getSessionState(threadId).runStatus;
  const outage = sessionState.outage;

  return {
    messages, isLoading, error, sendMessage, steerMessage, clearMessages, stopGeneration, setMessages,
    recovering, runStatus, outage, retryHeld, retryRefused, run: sessionState.run,
    stopping: !!sessionState.stopping, stopError: sessionState.stopError ?? null,
  };
}
