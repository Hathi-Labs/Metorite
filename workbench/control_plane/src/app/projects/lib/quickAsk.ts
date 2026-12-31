/**
 * The short "Ask an agent" of one task (FORGE-9a, `metorite_forge.md` §11.1),
 * dark behind `FORGE_ORGS`. The gateway says whether it is on, as
 * `quick_start` on `GET /agent-access/connections`.
 *
 * These are the pure rules of `AskAgentDialog.tsx`. The places, the first
 * choice, the default text and the key are the ones of the task panel
 * (`agentBlock.ts`, FORGE-W5). This file adds none of its own.
 */

import { type PickPlace, chooseStart, instructionOf, readLastPlace, startKey, writeLastPlace } from "./agentBlock";
import type { AgentRun, AgentStartBody, AgentStartResult } from "./agentRuns";
import { newIdempotencyKey } from "./agentRuns";
import { ProjectsApiError } from "./api";
import { MAX_INSTRUCTION, failureOf, hasOpenRunOf, notReadyOf, startFailure } from "./askAgent";

/** The key of the last start that did not finish, for a retry of the same words. */
export type StartAttempt = ReturnType<typeof startKey>;

/**
 * Is the dialog the short one? Only for ONE task, with the flag on. Two or
 * more tasks keep the long one, which needs a text, so one stray press cannot
 * start 20 agents.
 */
export function isQuickAsk(quickStart: boolean, taskCount: number): boolean {
  return quickStart && taskCount === 1;
}

/* ── The open run ────────────────────────────────────────────────────────── */

/** The gateway gives at most this many runs of a task (`quickAsk.test.ts` ties the two). A full page may hide an older one. */
export const RUNS_PAGE = 50;

type ListRuns = (taskId: string) => Promise<readonly AgentRun[] | null>;

/**
 * May a start go with no text? Only when the runs of the task prove that the
 * member has no open one. The gateway gives an open run the text as a prompt,
 * and a prompt ANSWERS its open question. So "Work on this task" would say yes
 * to "Delete the old table?". No proof means no: no answer of the gateway
 * (`null`), no member, or a full page.
 */
export function mayStartWithNoText(runs: readonly AgentRun[] | null, me: string): boolean {
  if (runs === null || !me.trim() || runs.length >= RUNS_PAGE) return false;
  return !hasOpenRunOf(runs, me);
}

async function readMayStart(taskId: string, me: string, list: ListRuns): Promise<boolean> {
  try {
    return mayStartWithNoText(await list(taskId), me);
  } catch {
    return false;
  }
}

/** The shape of a dialog that opens. It reads the runs only when it may be short. */
export async function opensShort(ask: {
  quickStart: boolean;
  taskIds: readonly string[];
  me: string;
  list: ListRuns;
}): Promise<boolean> {
  if (!isQuickAsk(ask.quickStart, ask.taskIds.length)) return false;
  return readMayStart(ask.taskIds[0], ask.me, ask.list);
}

/* ── The shape while the list loads ──────────────────────────────────────── */

let known = false;

/** The last `quick_start` of this page, for the first paint of a dialog only. */
export const knownQuickStart = (): boolean => known;

export function keepQuickStart(on: boolean): void {
  known = on;
}

let knownReadyMode = false;

/** The last ready mode of this page (FORGE-READY), for the same first paint. */
export const knownReady = (): boolean => knownReadyMode;

export function keepReady(on: boolean): void {
  knownReadyMode = on;
}

/* ── The machine ─────────────────────────────────────────────────────────── */

/** The last machine of the member on a project. No project means no memory. */
export function lastPlaceOf(email: string, projectId: string): string | null {
  return projectId ? readLastPlace(email, projectId) : null;
}

export function keepPlaceOf(email: string, projectId: string, placeId: string): void {
  if (projectId) writeLastPlace(email, projectId, placeId);
}

/** The machine on the line: the pick, else the last one, else by §11.4. */
export function quickPlace<P extends PickPlace>(
  places: readonly P[],
  picked: string | null,
  last: () => string | null,
): P | null {
  return chooseStart(places, last(), picked);
}

/**
 * May the button send? The short dialog needs a machine and no text. The long
 * one needs its payload, which holds a text, and a selection under the cap.
 */
export function canSend(ask: {
  quick: boolean;
  place: PickPlace | null;
  payload: AgentStartBody | null;
  overLimit: boolean;
}): boolean {
  if (ask.overLimit) return false;
  return ask.quick ? ask.place !== null : ask.payload !== null;
}

export type QuickOutcome =
  | { ok: true; result: AgentStartResult; attempt: null }
  /** Nothing was sent: the member closed the dialog while the read ran. */
  | { ok: false; why: "closed"; attempt: StartAttempt | null }
  /**
   * Nothing was sent: the member may have an open run. With an attempt held,
   * that run can be the one of the last press, whose answer got lost.
   */
  | { ok: false; why: "needsText"; maybeArrived: boolean; attempt: StartAttempt | null }
  /** A refusal (409, 422) holds no attempt: nothing arrived. `notReady`: the place takes no agent now (§21.7). */
  | { ok: false; why: "failed"; error: string; attempt: StartAttempt | null; notReady?: true };

/**
 * Start one agent on one task. It reads the runs of the task again first, and
 * sends nothing when the member may have an open one, or closed the dialog. A
 * run that opens between that read and the request gets a 409 of the gateway,
 * because the request says `new_run` (FORGE-9c).
 *
 * No text sends "Work on this task". A failure
 * gives back its attempt, so a retry of the same words on the same machine
 * keeps its key, and the server never starts a second session. A success
 * remembers the machine.
 */
export async function startQuick(ask: {
  taskId: string;
  placeId: string;
  text: string;
  attempt: StartAttempt | null;
  me: string;
  list: ListRuns;
  /** Is the dialog still open? Asked after the read, and before the request. */
  stillOpen: () => boolean;
  start: (taskId: string, body: AgentStartBody) => Promise<AgentStartResult>;
  remember: (placeId: string) => void;
  makeKey?: () => string;
}): Promise<QuickOutcome> {
  const clear = await readMayStart(ask.taskId, ask.me, ask.list);
  if (!ask.stillOpen()) return { ok: false, why: "closed", attempt: ask.attempt };
  if (!clear) {
    return { ok: false, why: "needsText", maybeArrived: ask.attempt !== null, attempt: ask.attempt };
  }
  const body = instructionOf(ask.text).slice(0, MAX_INSTRUCTION);
  const attempt = startKey(ask.attempt, ask.placeId, body, ask.makeKey ?? newIdempotencyKey);
  try {
    const result = await ask.start(ask.taskId, {
      connection_id: ask.placeId,
      body,
      idempotency_key: attempt.key,
      new_run: true,
    });
    ask.remember(ask.placeId);
    return { ok: true, result, attempt: null };
  } catch (err) {
    const status = err instanceof ProjectsApiError ? err.status : undefined;
    return {
      ok: false,
      why: "failed",
      error: startFailure(...failureOf(err)),
      attempt: status === 409 || status === 422 ? null : attempt,
      ...(notReadyOf(err) ? { notReady: true as const } : {}),
    };
  }
}
