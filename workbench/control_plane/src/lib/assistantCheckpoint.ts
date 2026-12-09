/**
 * assistantCheckpoint — the one row shape the chat translator saves.
 *
 * `app/api/agent/chat/route.ts` saves the assistant turn every 3 s while it
 * streams, and once at the end. That route file may export only route names,
 * so the row shape lives here, where a test can reach it (WS-27bm S10).
 *
 * The row names its agent. Without `author_*` keys the gateway's `_attribute`
 * (`routes/chat.py`) stamps the ROOM's agent, and the COALESCE in its upsert
 * keeps that first stamp for ever. A Projects turn in a room whose agent is
 * the orchestrator then reloads as the orchestrator's, and loses its pills.
 * So the live path sends the agent the request NAMED.
 *
 * ⚠️ The named agent is not always the agent that runs. In a room, a message
 * that starts with `@name` can go to another agent (`_address_agent`,
 * `routes/agent.py`). This side cannot see which one, so such a turn sends
 * NO author (`isRoomAddress`), and the reconnect path sends none either.
 * The server then stamps the room's agent, as before S10. That stamp is
 * still wrong for an addressed turn: the first stamp wins, and the gateway's
 * fold, which knows the addressed agent, writes after the first checkpoint.
 * Only a server change closes that (spec §16.4).
 *
 * Pure: no fetch, no Next.js.
 */

import { serializeReasoning } from "@/lib/chatStream";
import { STEP_NARRATION_EVENT } from "@/lib/stepNarration";
import { ROUTE_EVENT } from "@/lib/tierRouting";

export interface AssistantCheckpoint {
  threadId: string;
  content: string;
  toolEvents?: Array<Record<string, unknown>>;
  reasoningBlocks?: string[];
  progressLines?: string[];
  messageId?: string;
  todos?: Array<{ id: string; title: string; status: string }>;
  customEvents?: Array<{ name: string; value: unknown; segmentCutoff?: number }>;
  segments?: Array<{ id: string; text: string }>;
  /** The agent that produced this turn. Absent on the reconnect path. */
  agentName?: string;
  /** The clock, for tests. Defaults to `Date.now()`. */
  now?: number;
}

/**
 * The gateway's room-address rule, `_MENTION_RE` in `routes/agent.py`,
 * copied because this side cannot import Python. `assistantCheckpoint.test.ts`
 * reads the Python source and fails when the two differ.
 */
export const ROOM_ADDRESS_RE = /^\s*@([A-Za-z0-9][A-Za-z0-9._-]*)\s*/;

/** True when the message can address another agent in a room. */
export function isRoomAddress(message: string): boolean {
  return ROOM_ADDRESS_RE.test(message);
}

/** The author the live checkpoint may claim: none for an addressed turn. */
export function checkpointAgent(requested: string, message: string): string | undefined {
  return isRoomAddress(message) ? undefined : requested;
}

/**
 * The custom events that only label a turn. A row of labels alone is no
 * answer (AO-3, incident 2026-11-17): a failed turn still sent its tier
 * label, and the saved row then drew an empty reply. The twin is
 * `LABEL_EVENTS` in `gateway/chat_fold.py`. The step-line mark is a label
 * too (task 5843, `lib/stepNarration.ts`).
 */
export const LABEL_EVENTS: ReadonlySet<string> = new Set([ROUTE_EVENT, STEP_NARRATION_EVENT]);

/** True when the turn holds nothing worth a row. A label alone is nothing. */
export function checkpointIsEmpty(c: AssistantCheckpoint): boolean {
  return (
    !c.content.trim() &&
    (c.toolEvents ?? []).length === 0 &&
    (c.reasoningBlocks ?? []).length === 0 &&
    (c.todos ?? []).length === 0 &&
    (c.customEvents ?? []).every((e) => LABEL_EVENTS.has(e.name))
  );
}

/** The one row `POST /chat/sessions/{id}/messages` receives for the turn. */
export function assistantCheckpointRow(c: AssistantCheckpoint): Record<string, unknown> {
  const now = c.now ?? Date.now();
  // Pack todos and segments (Phase 3b) into agent_state. There are no
  // dedicated columns for them.
  const agentState: Record<string, unknown> = {};
  if ((c.todos ?? []).length > 0) agentState.todos = c.todos;
  if ((c.segments ?? []).length > 0) agentState.segments = c.segments;
  const agentName = (c.agentName ?? "").trim();
  return {
    // The caller always supplies a message id (from the frontend, or a
    // per-stream fallback minted in translateAndPersistStream). A shared
    // `assistant-${threadId}` fallback once upserted every assistant turn of
    // the thread onto ONE row.
    id: c.messageId || `assistant-${c.threadId}-${now.toString(36)}`,
    role: "assistant",
    content: c.content,
    timestamp: now,
    tool_events: c.toolEvents ?? [],
    progress_lines: c.progressLines ?? [],
    reasoning: serializeReasoning(c.reasoningBlocks ?? []),
    agent_state: Object.keys(agentState).length > 0 ? agentState : null,
    custom_events: c.customEvents ?? [],
    ...(agentName ? { author_kind: "agent", author_email: agentName } : {}),
  };
}
