/**
 * chatStore — module-level singleton that holds streaming chat state for every session.
 *
 * Why: React component state is destroyed on unmount (navigation away / session switch).
 * By storing messages + stream state here, active SSE loops continue writing even when
 * the component is unmounted, and remounting immediately reflects the current state.
 *
 * Usage (via useSyncExternalStore in useAgentChat.ts):
 *   const state = useSyncExternalStore(
 *     (l) => subscribeSession(id, l),
 *     () => getSessionState(id),
 *   );
 */

import { IDLE_RUN, reduceRun, type RunEvent, type RunStatus } from "@/lib/runStatus";
import { CARD_ANSWERED, type CardLogEntry } from "@/lib/cardReplay";
import type { CardKept, TurnPlace } from "@/lib/cardSlots";
import type { FormEdits } from "@/lib/confirmationQueue";

// ── ChatMessage type (co-located here to avoid circular imports) ────────────

export type ToolEventStatus = "running" | "done" | "error";

export interface SubAgentTool {
  id: string;
  name: string;
  status: ToolEventStatus;
  result?: string;
  /** The step's arguments, so a delegated step's email card can draw
   *  (`navigation_shell.md` §7.1.1 rule 5). Absent on rows saved before. */
  args?: Record<string, unknown>;
}

/** CSY-10: the connected MCP server of a tool. The server stamps it on the tool
 *  start (`event_translator.function_call_events`). It holds no argument. */
export interface McpStamp {
  server: string;
  label: string;
}

export interface ToolEvent {
  id: string;
  name: string;
  args: Record<string, unknown>;
  /** CSY-10: set when the tool belongs to a connected MCP server. */
  mcp?: McpStamp;
  result?: string;
  status: ToolEventStatus;
  startedAt?: number;
  endedAt?: number;
  /** Number of reasoning blocks that existed when this tool started.
   *  Lets the UI interleave reasoning text and tool calls chronologically
   *  (VS Code-style timeline) without a separate timeline structure —
   *  this field persists through the existing tool_events JSONB column. */
  reasoningCutoff?: number;
  /** Number of message SEGMENTS captured when this tool started (Phase 3b,
   *  segment-native rendering). Mirrors reasoningCutoff so the renderer can
   *  interleave real assistant segments with tools chronologically. Only set
   *  when the runtime supplied real message ids; absent for id-less streams
   *  (litellm/langgraph), which fall back to the reasoningBlocks fold. */
  segmentCutoff?: number;
  /** True while a delegated sub-agent is still running. */
  subAgentActive?: boolean;
  /** Name of the sub-agent being delegated to. */
  subAgentName?: string;
  /** Accumulated streaming text from the sub-agent. */
  subAgentText?: string;
  /** Tool calls made inside the sub-agent. */
  subAgentTools?: SubAgentTool[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp: number;
  /** True while the assistant is still streaming tokens. */
  streaming?: boolean;
  toolEvents?: ToolEvent[];
  progressLines?: string[];
  /** HRD-6: the line of a slow step ("This is a large read …"), with the id
   *  of the step it belongs to. The live loop sets it, and the end of that
   *  step, answer text or the run's end takes it away. Never saved. */
  progressNotice?: { text: string; toolId?: string };
  isThinkingActive?: boolean;
  /**
   * CS-1: true only on the placeholder that Send puts in the thread. The header of the thinking trail
   * says "Reading your message" while this is true and nothing has arrived. A run that this tab joins
   * again (attach) never has it, because the server may be far past reading by then. Never saved.
   */
  firstLine?: boolean;
  /**
   * CS-3b: the fixed words of the server's phase ("Gathering what I need") while the run has no real
   * step. The header of the thinking trail says them in place of `firstLine`'s words. Live only: a
   * re-attach clears it, a real step takes the header over, and no save names it. Never saved.
   */
  phaseWord?: string;
  /**
   * SBX-21c (`agent_sandbox.md` §12.11 decision 3): a quiet step runs now. The header of the
   * thinking trail then shows no step, no reasoning tail and no phase, so the run row holds the one
   * line. Live only: the replay of a re-attach sets it again, in order. Never saved.
   */
  quietStep?: boolean;
  /** Sequential reasoning blocks — each displayed as a separate timeline entry. */
  reasoningBlocks?: string[];
  /** Real assistant-message segments (Phase 3a, message-id-native): one entry
   *  per TEXT_MESSAGE_START/END pair the runtime emitted, in order. Captured
   *  additively — the renderer still uses content/reasoningBlocks until 3b
   *  switches to segment-native rendering and the fold heuristic is deleted. */
  segments?: { id: string; text: string }[];
  /** Agent's structured todo list (VS Code Todos panel parity). */
  todos?: { id: string; title: string; status: string }[];
  agentState?: Record<string, unknown>;
  /** `segmentCutoff`: the count of text segments when the event arrived, so a
   *  card draws before the text that streamed after it (`genUiFlow` in
   *  `lib/chatPlacement.ts`). Absent on a run with no segment ids. */
  customEvents?: { name: string; value: unknown; segmentCutoff?: number }[];
  /** Who authored this turn: a person's email, or an agent's registered name. */
  authorEmail?: string;
  /** Whose FACE to render — deliberately separate from `role`.
   *  `role` is the model's vocabulary: which side of the conversation a turn
   *  sits on. In a room that no longer answers the UI's question, because
   *  `role: "user"` covers every human in the thread, not just the reader.
   *  Absent on pre-authorship rows, which render exactly as they always did. */
  authorKind?: "human" | "agent" | "system";
  /** The member who started the run that wrote this agent turn, as the
   *  server stored it. Absent on a live turn and on an older row. The
   *  "used your profile" mark draws only for this member (PZ-20b). */
  runMemberEmail?: string;
  /** The reader is not cleared to see this turn; `content` is a notice, not the
   *  original text. Render it as a boundary holding, never as an error. */
  redacted?: boolean;
  /** Capabilities the producing run held that the reader does not. */
  redactedCaps?: string[];
  /** A member's turn that has not reached a run yet: held while the app
   *  updates, or steered into a run that has not taken it. A repeat of the
   *  same words collapses into it (`lib/chatRecovery.ts`). Never saved. */
  pendingDelivery?: boolean;
  /** A new turn whose send the server has not answered yet, on the path where
   *  the gateway saves the turn itself at run start (WS-51 S4). The chat does
   *  not save it until the answer comes, so a send that the run cap refuses
   *  (WS-51 D-3) leaves no row. Cleared on every other answer. */
  awaitingServer?: boolean;
  /** On an error card: the id of the reply of the turn that failed (task
   *  4207). Client only. `chatOrder.ts` reads it. */
  turnReplyId?: string;
  /** A message sent while a run was live, which steers it (owner,
   *  2026-10-12, `lib/chatSteer.ts`). "sending" until the server answers,
   *  then "added" once the server folded it into the run. Never saved: the
   *  saved row carries the `steered` custom event instead. */
  steerAck?: "sending" | "added";
  /** The follow-up for this steer ran out of tries (`lib/chatSteer.ts`).
   *  The bubble says the words wait for the next reply. Never saved. */
  steerWaiting?: boolean;
  /** WS-63 D-PZ-37: the member typed this message in the box, and the send
   *  carried the typed mark (`lib/typedMark.ts`). Live only: the chat never
   *  saves it, and a reload drops it. The skill offer reads it (STU-F6a,
   *  `lib/studio/skillOffer.ts`), so a reloaded turn gets no offer. */
  typed?: boolean;
}

// ── Session state ────────────────────────────────────────────────────────────

export interface SessionStreamState {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
  /** Kept here so stopGeneration() can abort even when component is unmounted. */
  abortController: AbortController | null;
  /** True when the stream was interrupted (refresh/tab-close) and polling is
   *  actively recovering content from Postgres.  The UI shows a "Reconnecting…"
   *  indicator while this is true. */
  recovering: boolean;
  /** Last SSE event ID received from the server.  Used for stream reconnection:
   *  on reconnect the client sends this ID so the server can replay only events
   *  that arrived after the disconnect. */
  lastEventId: string | null;
  /** Tracks the agent's run state for the UI status indicator:
   *  - "idle": no agent running
   *  - "running": agent is actively executing (confirmed by server)
   *  - "recovering": reconnecting or polling for content after disconnect
   *  - "unknown": can't determine status (e.g. Redis unavailable) */
  runStatus: "idle" | "running" | "recovering" | "unknown";
  /** True while the app updates: the gateway did not take a send, and the
   *  chat shows ONE "Metorite is updating" notice (`lib/chatRecovery.ts`). */
  outage: boolean;
  /** The member's sends held during an update, each once, in order. They go
   *  out when `/api/health` says the gateway is back. */
  pendingSends: string[];
  /** The held sends that are a Continue: they go out with `resume`. */
  pendingResume: string[];
  /** The held sends that the member typed in the message box: they go out
   *  with the typed mark (WS-63 D-PZ-37, `lib/typedMark.ts`). */
  pendingTyped?: string[];
  /** This tab steered the live run. Once the run ends, the chat asks the
   *  server once for a follow-up turn, which answers any steer the run never
   *  read (`lib/chatSteer.ts`). A Stop clears it. */
  steerOwed?: boolean;
  /** Counts the Stops of this thread. A steer answer that comes back after a
   *  Stop owes no follow-up (round 2 of the review of #920). */
  stopEpoch?: number;
  /** A Stop waits for the server's answer (UXD-4). The Stop button shows
   *  that it is working, and the run stays live in the UI until then. */
  stopping?: boolean;
  /** Why the last Stop did not stop the run. Shown beside the button; the
   *  next Stop tries again (UXD-4). */
  stopError?: string | null;
  /** The ONE run state of this chat (`lib/runStatus.ts`). Every indicator
   *  of an open chat reads it: the status row, the composer's Stop, the
   *  header dot and the placeholder. Written only through `dispatchRun`. */
  run: RunStatus;
}

function _defaultState(): SessionStreamState {
  return {
    messages: [], isLoading: false, error: null, abortController: null, recovering: false,
    lastEventId: null, runStatus: "idle", outage: false, pendingSends: [], pendingResume: [],
    run: IDLE_RUN,
  };
}

// ── Module-level store ───────────────────────────────────────────────────────

const _store = new Map<string, SessionStreamState>();
const _listeners = new Map<string, Set<() => void>>();
const _globalListeners = new Set<() => void>();

export function getSessionState(id: string): SessionStreamState {
  // Always return the stored entry — never create a transient object.
  // useSyncExternalStore requires getSnapshot to return the SAME reference
  // when the state hasn't changed; a fresh _defaultState() on every call
  // causes React to see a "new" state on every render → infinite loop.
  if (!_store.has(id)) {
    _store.set(id, _defaultState());
  }
  return _store.get(id)!;
}

// ── The pace of a stream (tasks 6032 and 7386) ──────────────────────────────
//
// A stream brings a reply in thousands of events. Each event wrote the store two
// or three times, and each write drew the whole reply again. So the time grew
// faster than the reply. A page that opened a chat with a live run replays each
// event: 1000 events froze it for 46 s, and the approval card at the end of the
// stream did not show. While a loop reads a stream, the listeners hear a write
// of the reply at most once in each `REDRAW_PACE_MS`. The store itself is always
// up to date, so a render for another reason draws the newest state.
//
// Only the reply waits. A new phase of the run, and each other field, draws at
// once. `AgentChat` reads the phase to know that the replay brings the cards. A
// late phase let the server's list put a later card above an earlier one.

/** The shortest time between two redraws of a reply while its stream is read. */
export const REDRAW_PACE_MS = 50;

interface Pace { holders: number; timer: ReturnType<typeof setTimeout> | null }
const _paces = new Map<string, Pace>();

function _fireSession(id: string): void {
  _listeners.get(id)?.forEach((l) => l());
}

/** True when a write changed only what the pace may hold: the reply, the stream
 *  cursor, and the details of a run that stays in its phase. */
function _onlyReply(prev: SessionStreamState, next: SessionStreamState): boolean {
  if (prev.run?.phase !== next.run?.phase) return false;
  const keys = new Set([...Object.keys(prev), ...Object.keys(next)]) as Set<keyof SessionStreamState>;
  for (const k of keys) {
    if (k === "messages" || k === "lastEventId" || k === "run") continue;
    if (!Object.is(prev[k], next[k])) return false;
  }
  return true;
}

function _notifySession(id: string, prev: SessionStreamState, next: SessionStreamState): void {
  const pace = _paces.get(id);
  if (!pace) { _fireSession(id); return; }
  if (!_onlyReply(prev, next)) {
    if (pace.timer) { clearTimeout(pace.timer); pace.timer = null; }
    _fireSession(id);
    return;
  }
  // One timer waits at a time. The next one starts at the first write after
  // the redraw, so a slow redraw never follows itself with no pause.
  if (pace.timer) return;
  pace.timer = setTimeout(() => { pace.timer = null; _fireSession(id); }, REDRAW_PACE_MS);
}

/**
 * Draw the chat *id* at a pace until the returned function is called. The
 * release draws what waits, at once. Two loops may hold one chat: the pace ends
 * with the last one. A second call of one release does nothing.
 */
export function paceSession(id: string): () => void {
  const pace = _paces.get(id) ?? { holders: 0, timer: null };
  pace.holders += 1;
  _paces.set(id, pace);
  let released = false;
  return () => {
    if (released) return;
    released = true;
    pace.holders -= 1;
    if (pace.holders > 0) return;
    _paces.delete(id);
    if (!pace.timer) return;
    clearTimeout(pace.timer);
    pace.timer = null;
    _fireSession(id);
  };
}

export function setSessionState(
  id: string,
  updater: (prev: SessionStreamState) => SessionStreamState,
): void {
  const prev = getSessionState(id);
  const next = updater(prev);
  _store.set(id, next);
  // Notify per-session subscribers. A stream paces the writes of the reply.
  _notifySession(id, prev, next);
  // Notify global subscribers when isLoading toggles.
  if (prev.isLoading !== next.isLoading) {
    _invalidActiveIdsCache();
    _globalListeners.forEach((l) => l());
  }
}

/**
 * Feed one event to the thread's run state (`lib/runStatus.ts`). An event
 * that changes nothing notifies nobody. Returns the state after it.
 */
export function dispatchRun(id: string, event: RunEvent): RunStatus {
  const prev = getSessionState(id);
  const next = reduceRun(prev.run ?? IDLE_RUN, event);
  if (next !== prev.run) setSessionState(id, (p) => ({ ...p, run: next }));
  return next;
}

// ── The cards of the run in flight (CI regression of #1171) ─────────────────
//
// A card the run waits on arrives once, as a stream event, and lives in the
// component state of `AgentChat`. A chat that unmounts and mounts again (the
// Email pane closed and opened, a rail, the dock) lost it while the run
// still waited. The old reconnect replayed the whole stream to get it back,
// beside a live stream that still read the run. Now the stream loops keep
// the card events of the run in flight here, and a chat that mounts draws
// them again (`AgentChat`). Only the card events: no side effect replays.

/** The card events a chat draws again on mount. */
export const CARD_EVENTS: ReadonlySet<string> = new Set([
  "confirmation_requested",
  "confirmation_resolved",
  "elicitation_requested",
  "user_input_requested",
  // ASK-1: a question card that the server closed (`lib/typedAnswer.ts`).
  "question_resolved",
]);
const CARD_LOG_MAX = 50;
const _cardLog = new Map<string, CardLogEntry[]>();

/**
 * The stream events that prove a run moved past its question. THE RULE:
 * when in doubt, redraw as waiting. A stale waiting card costs one harmless
 * 4xx, because a refused answer of a redrawn card never steers. A hidden
 * waiting card blocks the run until its question times out.
 *
 * The tools of one model turn run CONCURRENTLY (MAF's
 * `allow_concurrent_invocation`, one `asyncio.gather`). While the asking
 * tool waits, its siblings go on. So none of these counts:
 *
 * - `sub_agent_*`: a parallel delegation streams them (review of #1171).
 * - `tool_start`, `tool_end`: the executor's tool shim emits a start and a
 *   result for each tool as it runs, inside the gather
 *   (`orchestrator/executor.py`, the Tier 2 `_shim`). A sibling's result can
 *   come while the question waits.
 * - `progress`, `tool_args`, `tool_partial`, a heartbeat, a card event.
 *
 * What counts is model output, which comes only after the gather: a text
 * delta, a text message start, reasoning, and the run's `done`.
 */
const MOVE_EVENTS: ReadonlySet<string> = new Set([
  "delta", "reasoning", "message_start", "done",
]);

/** Keep a card event of the run in flight. Other events are ignored. */
export function noteCardEvent(threadId: string, name: string, value: unknown, place?: TurnPlace): void {
  if (!CARD_EVENTS.has(name)) return;
  const log = _cardLog.get(threadId) ?? [];
  log.push({ name, value, ...(place ? { place } : {}) });
  if (log.length > CARD_LOG_MAX) log.splice(0, log.length - CARD_LOG_MAX);
  _cardLog.set(threadId, log);
}

/** The member answered a card here: the redraw shows the answer at once,
 *  and never draws the card as waiting (review of #1171, P1). */
export function noteCardAnswered(
  threadId: string, requestId: string, answer: string, declined = false, kept?: CardKept,
): void {
  if (!requestId) return;
  const log = _cardLog.get(threadId) ?? [];
  log.push({
    name: CARD_ANSWERED,
    value: { request_id: requestId, answer, ...(declined ? { declined } : {}), ...(kept ? { kept } : {}) },
  });
  if (log.length > CARD_LOG_MAX) log.splice(0, log.length - CARD_LOG_MAX);
  _cardLog.set(threadId, log);
}

/** A stream event of type `type` arrived. If it proves the run moved on, a
 *  question asked before it is answered: it never redraws as waiting.
 *  Returns the request ids of the questions that this event moved past for
 *  the first time (ASK-1b: the chat then asks the server whether each still
 *  waits, `fetchSettledAsks` in `lib/pendingAsks.ts`). An approval card is
 *  never in this list: `approvalsMoved` below. */
export function noteRunMoved(threadId: string, type: string): string[] {
  if (!MOVE_EVENTS.has(type)) return [];
  const log = _cardLog.get(threadId);
  if (!log) return [];
  const ids: string[] = [];
  for (const e of log) {
    if (!e.moved && (e.name === "elicitation_requested" || e.name === "user_input_requested")) {
      e.moved = true;
      const rid = (e.value as { request_id?: unknown } | null)?.request_id;
      if (typeof rid === "string" && rid) ids.push(rid);
    }
  }
  return ids;
}

/**
 * ASK-1b (task 5887, approval card c6cb5e): the approval cards that a REPLAY
 * wrote past, each once, with no close event and no answer of this tab. The
 * chat then asks the server whether each still waits. This proves nothing
 * alone, so the card stays in the log as waiting, and a live stream never
 * calls it. Typed words never approve a card, and this sends no answer.
 */
export function approvalsMoved(threadId: string, type: string): string[] {
  if (!MOVE_EVENTS.has(type)) return [];
  const log = _cardLog.get(threadId);
  if (!log) return [];
  const idOf = (e: CardLogEntry) => {
    const rid = (e.value as { request_id?: unknown } | null)?.request_id;
    return typeof rid === "string" ? rid : "";
  };
  const closed = new Set(log
    .filter((e) => e.name === "confirmation_resolved" || e.name === CARD_ANSWERED)
    .map(idOf));
  const ids: string[] = [];
  for (const e of log) {
    if (e.moved || e.name !== "confirmation_requested") continue;
    e.moved = true;
    const id = idOf(e);
    if (id && !closed.has(id)) ids.push(id);
  }
  return ids;
}

/** A new run, or the end of one: no card of it waits any more. */
export function clearCardLog(threadId: string): void {
  _cardLog.delete(threadId);
  _formEdits.delete(threadId);
}

// ── The member's edits of the waiting new-mail cards (task 1893) ─────────────

/** The edits of each thread, by card key. The card log redraws a waiting card from the server's form, so
 *  the edits live beside it and go with it: a chat switch and a new mount of the chat keep them, and a new
 *  run or the end of one clears them (`clearCardLog`). Memory only: a page reload is out of scope. */
const _formEdits = new Map<string, FormEdits>();

/** The kept edits of one thread, or undefined when there are none. */
export function getFormEdits(threadId: string): FormEdits | undefined {
  return _formEdits.get(threadId);
}

/** Keep the edits of one thread. An empty map keeps nothing. */
export function keepFormEdits(threadId: string, edits: FormEdits): void {
  if (edits.size === 0) _formEdits.delete(threadId);
  else _formEdits.set(threadId, edits);
}

/** The card events of the run in flight, oldest first. */
export function getCardLog(threadId: string): readonly CardLogEntry[] {
  return _cardLog.get(threadId) ?? [];
}

export function subscribeSession(id: string, listener: () => void): () => void {
  if (!_listeners.has(id)) _listeners.set(id, new Set());
  _listeners.get(id)!.add(listener);
  return () => {
    _listeners.get(id)?.delete(listener);
  };
}

// ── Global subscribers (for active-sessions tracking) ────────────────────

/** Subscribe to ANY session state change (for active-sessions dashboard). */
export function subscribeAllSessions(listener: () => void): () => void {
  _globalListeners.add(listener);
  return () => { _globalListeners.delete(listener); };
}

/** Get the set of session IDs that currently have isLoading === true. */
export function getActiveSessionIds(): Set<string> {
  const ids = new Set<string>();
  for (const [id, state] of _store) {
    if (state.isLoading) ids.add(id);
  }
  return ids;
}

// Cached active-IDs snapshot — must return the SAME reference
// when the set hasn't changed, otherwise useSyncExternalStore re-renders infinitely.
let _cachedActiveIds: Set<string> | null = null;
let _cachedActiveIdsStr: string | null = null;

function _invalidActiveIdsCache() {
  _cachedActiveIds = null;
  _cachedActiveIdsStr = null;
}

export function getActiveSessionIdsStable(): Set<string> {
  const fresh = getActiveSessionIds();
  const str = JSON.stringify([...fresh].sort());
  if (_cachedActiveIds && _cachedActiveIdsStr === str) return _cachedActiveIds;
  _cachedActiveIds = fresh;
  _cachedActiveIdsStr = str;
  return fresh;
}

// ── Which agent each session runs (WS-51 S1) ─────────────────────────────────
//
// The nav's run badge counts a live run on its app (`lib/runActivity.ts`).
// The server names the agent of a run with a session row. A run this tab just
// started may have no row yet, and the server then says "unknown". The hook
// that streams the session knows its agent, and records it here.

const _sessionAgents = new Map<string, string>();

export function setSessionAgent(id: string, agentName: string): void {
  if (agentName) _sessionAgents.set(id, agentName);
}

export function getSessionAgent(id: string): string | undefined {
  return _sessionAgents.get(id);
}

/**
 * Clear `isLoading` for a loop that gives up its stream, but only when that
 * loop still owns the session's loading state (`controller` is the current
 * one). A newer send or reattach keeps its own state.
 *
 * Why: the reattach loop in `useAgentChat` is aborted on unmount. Its catch
 * and finally skip every write once cancelled, so `isLoading` stayed true with
 * a dead controller. The store outlives the component, so the run badge then
 * counted a run that this tab no longer watched, until a reload. A run that
 * still runs stays counted: the server's list reports it.
 *
 * Returns true when it cleared the state. Fence: `chatStore.test.ts`.
 */
export function releaseLoading(id: string, controller: AbortController): boolean {
  const cur = _store.get(id);
  if (!cur || !cur.isLoading || cur.abortController !== controller) return false;
  setSessionState(id, (prev) => ({ ...prev, isLoading: false, abortController: null }));
  return true;
}

// ── Stream ownership (single-writer-per-message) ─────────────────────────────
//
// One assistant message can be targeted by more than one SSE loop:
//   • the LIVE send loop, and
//   • the RECONNECT/replay loop, which resets the message and replays the Redis
//     stream from the beginning.
// React StrictMode also double-invokes the reconnect effect in dev.  When two
// loops append to the same message concurrently, every chunk lands twice — the
// "duplicated tokens" bug ("email email-specific-specific card card …"): the
// first token survives single (cleared by the reset) and everything after
// doubles.
//
// Ownership makes the LAST loop to start the only writer: each loop claims a
// unique token for (threadId, messageId) before streaming; every mutation
// checks it still owns the message and silently no-ops if a newer loop took
// over.  The superseded loop stops contributing and the new owner rebuilds the
// message from its reset baseline, so the text is never doubled.

const _streamOwners = new Map<string, string>();
const _streamOwnerKey = (threadId: string, messageId: string): string =>
  `${threadId}::${messageId}`;

/** Claim exclusive write ownership of (threadId, messageId) for `token`.  Any
 *  loop that previously claimed the same message immediately loses ownership. */
export function claimStreamOwnership(
  threadId: string,
  messageId: string,
  token: string,
): void {
  _streamOwners.set(_streamOwnerKey(threadId, messageId), token);
}

/** True while `token` is still the current owner of (threadId, messageId). */
export function ownsStream(
  threadId: string,
  messageId: string,
  token: string,
): boolean {
  return _streamOwners.get(_streamOwnerKey(threadId, messageId)) === token;
}

/** Release ownership iff `token` still holds it — never clobber a newer owner's
 *  claim during this (superseded) loop's cleanup. */
export function releaseStreamOwnership(
  threadId: string,
  messageId: string,
  token: string,
): void {
  const key = _streamOwnerKey(threadId, messageId);
  if (_streamOwners.get(key) === token) _streamOwners.delete(key);
}
