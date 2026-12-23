/**
 * How a member reaches a live session of their own run (FORGE-STEER, task
 * 6527, `metorite_forge.md` §11.9). The server sends `reach` and `steers` to
 * the member of the run only, and only while `FORGE_STEER_ORGS` holds the
 * organization. So a missing key means: draw nothing new.
 *
 * Every value here was typed by a program. A link must be of claude.ai, and a
 * command must hold only safe characters. Else it does not show.
 */

import { steerNotRead } from "./agentRuns";

export interface AgentReach {
  session: string | null;
  url: string | null;
  account: string | null;
  name: string | null;
  machine: string | null;
}

export interface SteerState {
  id: string;
  read: boolean;
}

/** The Claude app's list of sessions, for a run whose program reported no link. */
export const CLAUDE_CODE_URL = "https://claude.ai/code";

const URL_OK = /^https:\/\/claude\.ai\/code(\/session_[A-Za-z0-9]{8,64})?$/;
const SESSION_OK = /^[0-9a-f]{8}$/;
const MACHINE_OK = /^[A-Za-z0-9._][A-Za-z0-9._-]*$/;

const text = (value: unknown): string | null =>
  typeof value === "string" && value.trim() ? value.trim() : null;

const record = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

/** The `reach` of the wire. `null` when no program reported it. */
export function reachOf(value: unknown): AgentReach | null {
  const row = record(value);
  if (!row) return null;
  return {
    session: text(row.session),
    url: text(row.url),
    account: text(row.account),
    name: text(row.name),
    machine: text(row.machine),
  };
}

/** The link of the Open button: the reported one, else the run's own, else the list. */
export function openSessionUrl(reach: AgentReach | null, externalLink?: string | null): string {
  for (const url of [reach?.url, externalLink]) {
    if (url && URL_OK.test(url)) return url;
  }
  return CLAUDE_CODE_URL;
}

/** True when the link opens the session itself, and not only the list. */
export function opensTheSession(url: string): boolean {
  return url !== CLAUDE_CODE_URL;
}

/** The command that attaches a terminal, or null when there is no session id. */
export function attachCommand(reach: AgentReach | null): string | null {
  const session = reach?.session;
  if (!session || !SESSION_OK.test(session)) return null;
  const machine = reach?.machine;
  const attach = `claude attach ${session}`;
  return machine && MACHINE_OK.test(machine) ? `ssh ${machine} -t ${attach}` : attach;
}

/** The newest message of the member to the run, or null. */
export function newestSteer(value: unknown): SteerState | null {
  if (!Array.isArray(value)) return null;
  const row = record(value[0]);
  const id = row ? text(row.id) : null;
  return row && id ? { id, read: row.read === true } : null;
}

/**
 * A steer is a note that the live session reads at its next call. So it goes
 * only to a run whose session still speaks. For a quiet or stranded run the box
 * stays the reply, because a reply can wake a session and a note cannot.
 */
export function canSteer(run: {
  status: string;
  state?: string | null;
  stranded?: unknown;
  steers?: unknown;
}): boolean {
  return (
    run.steers !== undefined && run.status === "in_progress" && run.state !== "stale" && !run.stranded
  );
}

/**
 * The Open button. With a report it always shows. With none it shows only for
 * Claude or a box, because the fallback link is the Claude list of sessions.
 */
export function canOpenSession(reach: unknown, client: string): boolean {
  if (reach === undefined) return false;
  return reachOf(reach) !== null || /^(claude|box)\b/i.test(client);
}

/**
 * The message that the "Your last message" line speaks of, or null. While the
 * server counts an unread one, "Steer not read" speaks instead. `unread` is an
 * object on the wire even with a count of 0, so read it with `steerNotRead`.
 */
export function sentSteer(steers: unknown, unread: unknown): SteerState | null {
  return steerNotRead(unread) ? null : newestSteer(steers);
}

export interface AgentSteerBody {
  kind: "steer";
  body: string;
  idempotency_key: string;
}

export function steerPayload(body: string, idempotencyKey: string): AgentSteerBody {
  return { kind: "steer", body: body.trim(), idempotency_key: idempotencyKey };
}

/** `NOTICE_BODY_MAX` of the server: a longer steer is refused whole. */
export const STEER_MAX = 1000;
