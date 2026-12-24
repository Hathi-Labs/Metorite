/**
 * CSY-9 (task 3409): what the chat reads about an MCP server, its chat use in
 * 7 days, the turns that left it out, and the read-only nudge.
 *
 * Spec: `project-docs/specs/chat_connected_systems.md` §3.7. Two gateway reads
 * feed the side panel, and both need `integrations:manage`:
 *
 * - `GET /integrations/mcp/{name}/brief`: the text of `server_brief`, the one
 *   builder that the chat uses. This file never builds a brief.
 * - `GET /integrations/mcp/{name}/use`: the CSY-8 counter (`mcp_use.read_use`).
 *
 * ⚠️ The "last call" of the CSY-8 counter is a chat tool call of ANY outcome,
 * a timeout or an error too. It records no connect. So a word here never says
 * that the server answered. Fence: `mcpChatPanel.test.tsx`.
 */
import { productName } from "@/lib/brand";

import type { McpSwitches } from "./connections";

/** What the gateway gives for the brief of one server. */
export interface McpBrief {
  /** The server is on and connected, so the chat can attach it. */
  inChat: boolean;
  /** The text of `server_brief`, or "" when the chat reads nothing. */
  brief: string;
  /** The cache held a tool list of this server, so the tool line is in the text. */
  toolsListed: boolean;
  /** False: the server's own instructions come only in a chat. */
  instructionsShown: boolean;
  /** The cached tools whose `destructiveHint` is true. */
  destructiveTools: string[];
}

/** What the gateway gives for the chat use of one server. */
export interface McpUse {
  /** False when the counter could not be read. The counts are then zeros. */
  available: boolean;
  calls7d: number;
  /** Epoch seconds of the last chat tool call, of any outcome. */
  lastCallAt: number | null;
  /** The turns that left the server out, by reason code, in 7 days. */
  leftOut7d: Record<string, number>;
}

/** One read for the panel: in flight, failed, or here. */
export type PanelRead<T> = { state: "loading" } | { state: "error" } | { state: "ready"; data: T };

export const mcpBriefKey = (name: string) => `integrations:mcp:${name}:brief`;
export const mcpUseKey = (name: string) => `integrations:mcp:${name}:use`;

const count = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.floor(v) : 0);

/** The brief of the gateway, or `null` for a body that is not one. */
export function parseMcpBrief(raw: unknown): McpBrief | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.brief !== "string") return null;
  const tools = Array.isArray(r.destructive_tools) ? r.destructive_tools : [];
  return {
    inChat: r.in_chat === true,
    brief: r.brief,
    toolsListed: r.tools_listed === true,
    instructionsShown: r.instructions_shown === true,
    destructiveTools: tools.filter((t): t is string => typeof t === "string" && t.length > 0),
  };
}

/** The use of the gateway, or `null` for a body that is not one. */
export function parseMcpUse(raw: unknown): McpUse | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.available !== "boolean") return null;
  const left: Record<string, number> = {};
  const src = r.left_out_7d && typeof r.left_out_7d === "object" ? (r.left_out_7d as Record<string, unknown>) : {};
  for (const [reason, n] of Object.entries(src)) left[reason] = count(n);
  const last = count(r.last_call_at);
  return { available: r.available, calls7d: count(r.calls_7d), lastCallAt: last || null, leftOut7d: left };
}

// ── The words ─────────────────────────────────────────────────────────────

export const BRIEF_HEADING = "What the chat reads";
export const BRIEF_OFF = "The chat reads nothing of this server, because it is off or not connected.";
export const BRIEF_NO_TOOLS = `${productName()} has no tool list of this server yet, so the tool names are not shown.`;
export const BRIEF_INSTRUCTIONS = "In a chat, the server's own instructions also show, when the server sends them.";
export const BRIEF_FAILED = `${productName()} could not read what the chat reads. Close the panel and open it again.`;

export const USE_HEADING = "Chat use in the last 7 days";
export const USE_NONE = "No chat calls in the last 7 days.";
export const USE_FAILED = `${productName()} cannot read the chat use now. Close the panel and open it again later.`;
export const LEFT_OUT_HEADING = "Messages that left it out";
export const LEFT_OUT_NONE = "No message left it out in the last 7 days.";

/** The words of each reason code (`server_brief.REASONS`). */
export const LEFT_OUT_REASON: Record<string, string> = {
  mail: "The chat read mail",
  unreachable: `${productName()} could not reach it`,
  reconnect: "It needs a reconnect",
  no_card: "No member could approve a call",
  asks_each_call: "Each call asked for approval, because the chat read mail",
};

/**
 * The nudge (§3.7). MCP-NC1 (task 3603): a member's own run in the web chat
 * runs the tool with no card. A run with no member who can approve, such as a
 * WhatsApp run, refuses it (`_maf_mcp._card_refusal`). The read-only key lets
 * that run use it.
 */
export const READ_ONLY_NUDGE =
  "A run with no member to approve it, such as a WhatsApp run, cannot use this tool. " +
  "If this key can only read, tick This key can only read.";

/** "3 chat calls", "1 chat call". */
export function callsLine(n: number): string {
  return `${n} chat call${n === 1 ? "" : "s"}`;
}

/**
 * A time as "14:05" in the member's local time, or "3 Dec, 14:05" when it is
 * not today. `timeZone` is for a test only. CSY-12 adds `clockLabel` with the
 * same rule in `connections.ts`. The slice that merges second keeps one.
 */
export function callTimeLabel(epochS: number, nowMs = Date.now(), timeZone?: string): string {
  const at = new Date(epochS * 1000);
  const clock = at.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone });
  const day = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone });
  return day(at) === day(new Date(nowMs)) ? clock : `${day(at)}, ${clock}`;
}

/** "Last chat call: 14:05". Never "answered": the call can have failed. */
export function lastCallLine(epochS: number, nowMs = Date.now(), timeZone?: string): string {
  return `Last chat call: ${callTimeLabel(epochS, nowMs, timeZone)}`;
}

/** The reasons with a count, in the order of the closed list, then any other code. */
export function leftOutRows(left: Record<string, number>): { reason: string; label: string; count: number }[] {
  const known = Object.keys(LEFT_OUT_REASON);
  const order = [...known, ...Object.keys(left).filter((r) => !known.includes(r)).sort()];
  return order
    .filter((r) => (left[r] ?? 0) > 0)
    .map((r) => ({ reason: r, label: LEFT_OUT_REASON[r] ?? r, count: left[r] }));
}

/**
 * The read-only nudge shows when a cached tool says destructive, neither switch
 * is on, and the admin can tick the read-only key here. An OAuth row cannot take
 * the key, so it gets no nudge. The nudge never ticks the switch.
 */
export function readOnlyNudge(
  destructiveTools: readonly string[],
  switches: McpSwitches | null | undefined,
  keyEditable: boolean,
): boolean {
  if (!switches || !keyEditable || destructiveTools.length === 0) return false;
  return !switches.always_confirm && !switches.read_only_key;
}

/** The state of one cached read, for the panel. Data that is here wins over a later error. */
export function panelRead<T>(res: { data?: T | null; error: string | null }): PanelRead<T> {
  if (res.data) return { state: "ready", data: res.data };
  if (res.error) return { state: "error" };
  return { state: "loading" };
}
