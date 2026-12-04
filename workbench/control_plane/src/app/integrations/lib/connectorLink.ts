// ── The state line of a local connector row (LNK-4, spec §3.8.6) ──────────
//
// Fence: `connectorLink.test.ts`.
//
// ⚠️ What the data allows today. `GET /integrations/connections` sends a link
// row as an MCP row with `detail.transport = "link"`, the stored `status`
// and `last_error`. The row detail also carries `machine`, `version` and
// `notice_accepted_at` (the approval time). It sends no health read model
// yet (LNK-3b, task 4852): no last call time and no link_* code. Each line below uses a field only
// when the row carries it.

import { relativeTime } from "@/lib/taskCard";

import type { Connection } from "./connections";

/** The wait after which a connector that no program took reads "pair again". */
export const PAIR_AGAIN_MS = 10 * 60_000;

export function isLinkRow(row: Connection): boolean {
  return row.kind === "mcp" && row.detail?.transport === "link";
}

function machineOf(row: Connection): string {
  return row.detail?.machine?.trim() || "this machine";
}

function minutesSince(iso: string | null, nowMs: number): number | null {
  if (!iso) return null;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return null;
  return Math.max(0, Math.round((nowMs - then) / 60_000));
}

/** The line under a link row, or null for a row that is not one. */
export function linkStateLine(row: Connection, nowMs = Date.now()): string | null {
  if (!isLinkRow(row)) return null;
  const machine = machineOf(row);
  if (row.status === "needs_reconnect") {
    // The approval time is `notice_accepted_at`, a fact that the server sends.
    const since = row.detail?.notice_accepted_at;
    const then = since ? new Date(since).getTime() : Number.NaN;
    if (!Number.isNaN(then) && nowMs - then > PAIR_AGAIN_MS) return "Pair this machine again.";
    return `Waiting for ${machine}. The customer confirms there.`;
  }
  if (row.status === "error" && row.last_error === "link_source_down") {
    return `TallyPrime is closed on ${machine}.`;
  }
  if (row.status === "error" && row.last_error === "link_no_poll") {
    const age = minutesSince(row.last_sync_at, nowMs);
    if (age === null) return `The program on ${machine} has not called lately.`;
    return `The program on ${machine} has not called for ${age} ${age === 1 ? "minute" : "minutes"}.`;
  }
  if (row.status === "connected") {
    const ago = relativeTime(row.last_sync_at, nowMs);
    return ago ? `Connected. Last call ${ago}.` : "Connected.";
  }
  return null;
}
