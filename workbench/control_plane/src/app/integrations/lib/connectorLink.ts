// ── The state line of a local connector row (LNK-4, spec §3.8.6) ──────────
//
// Fence: `connectorLink.test.ts`.
//
// What the data carries (LNK-4c, task 5572). `GET /integrations/connections`
// sends a link row as an MCP row with `detail.transport = "link"`. For an org
// on `LINK_CONNECTOR_ORGS`, a `connected` row reads its health key: `status`
// is `error` with `last_error` `link_source_down` or `link_no_poll`,
// `last_sync_at` is the last poll, and `detail.copy_at` is the time of the
// program's copy of the data. The detail also holds `machine`, `version`,
// `notice_accepted_at` and `connector_kind` (BC-OP-4a). A row off the flag
// shows the stored status only.

import { relativeTime } from "@/lib/taskCard";

import type { Connection } from "./connections";
import { isBcKind, programName } from "./connectorPairing";
import { callTimeLabel } from "./mcpUse";

/** The wait after which a connector that no program took reads "pair again". */
export const PAIR_AGAIN_MS = 10 * 60_000;

export function isLinkRow(row: Connection): boolean {
  return row.kind === "mcp" && row.detail?.transport === "link";
}

/**
 * The `notice_accepted_at` stamp of the link row of this name, or null when no
 * such row exists or it has no stamp. The pair dialog notes it before the
 * approval, so the guide can tell the old pairing from the new one (LCJ-1c).
 */
export function acceptedStampOf(rows: readonly Connection[] | null, name: string): string | null {
  const row = (rows ?? []).find((r) => isLinkRow(r) && r.detail?.name === name);
  const stamp = row?.detail?.notice_accepted_at;
  return typeof stamp === "string" && stamp ? stamp : null;
}

function machineOf(row: Connection): string {
  return row.detail?.machine?.trim() || "this computer";
}

function minutesSince(iso: string | null, nowMs: number): number | null {
  if (!iso) return null;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return null;
  return Math.max(0, Math.round((nowMs - then) / 60_000));
}

function copyAtMs(iso: string | undefined): number | null {
  if (!iso) return null;
  const ms = new Date(iso).getTime();
  return Number.isNaN(ms) ? null : ms;
}

/** The line under a link row, or null for a row that is not one. */
export function linkStateLine(row: Connection, nowMs = Date.now()): string | null {
  if (!isLinkRow(row)) return null;
  const machine = machineOf(row);
  if (row.status === "needs_reconnect") {
    // The approval time is `notice_accepted_at`, a fact that the server sends.
    const since = row.detail?.notice_accepted_at;
    const then = since ? new Date(since).getTime() : Number.NaN;
    if (!Number.isNaN(then) && nowMs - then > PAIR_AGAIN_MS) return "Connect this computer again.";
    return `Waiting for ${machine}. Confirm the connection on that computer.`;
  }
  if (row.status === "error" && row.last_error === "link_source_down") {
    // BC-OP-4a (§3.8.15.6): the source of the kind. The poll sends the BC
    // state in the same field (BC-D6), so the code is the same.
    const closed = isBcKind(row.detail?.connector_kind)
      ? `Business Central does not answer from ${machine}.`
      : `TallyPrime is closed on ${machine}.`;
    const copy = copyAtMs(row.detail?.copy_at);
    if (copy === null) return closed;
    return `${closed} Reads use the copy of ${callTimeLabel(copy / 1000, nowMs)}.`;
  }
  if (row.status === "error" && row.last_error === "link_no_poll") {
    const age = minutesSince(row.last_sync_at, nowMs);
    if (age === null) return `The ${programName()} on ${machine} has not called lately.`;
    return `The ${programName()} on ${machine} has not called for ${age} ${age === 1 ? "minute" : "minutes"}.`;
  }
  if (row.status === "connected") {
    const ago = relativeTime(row.last_sync_at, nowMs);
    return ago ? `Connected. Last call ${ago}.` : "Connected.";
  }
  return null;
}
