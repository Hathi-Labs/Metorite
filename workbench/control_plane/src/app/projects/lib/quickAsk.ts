/**
 * The short "Ask an agent" of one task (FORGE-9a, `metorite_forge.md` §11.1),
 * dark behind `FORGE_ORGS`. The gateway says whether it is on, as
 * `quick_start` on `GET /agent-access/connections`.
 *
 * These are the pure rules of `AskAgentDialog.tsx`. The places, the first
 * choice, the default text and the key are the ones of the task panel
 * (`agentBlock.ts`, FORGE-W5). This file adds none of its own.
 */

import { type BlockPlace, chooseStart, instructionOf, startKey } from "./agentBlock";
import type { AgentStartBody, AgentStartResult } from "./agentRuns";
import { newIdempotencyKey } from "./agentRuns";
import { ProjectsApiError } from "./api";
import { MAX_INSTRUCTION, startFailure } from "./askAgent";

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

/** The machine on the line: the pick, else the last one, else by §11.4. */
export function quickPlace(
  places: readonly BlockPlace[],
  picked: string | null,
  last: () => string | null,
): BlockPlace | null {
  return chooseStart(places, picked ?? last());
}

/**
 * May the button send? The short dialog needs a machine and no text. The long
 * one needs its payload, which holds a text, and a selection under the cap.
 */
export function canSend(ask: {
  quick: boolean;
  place: BlockPlace | null;
  payload: AgentStartBody | null;
  overLimit: boolean;
}): boolean {
  if (ask.overLimit) return false;
  return ask.quick ? ask.place !== null : ask.payload !== null;
}

export type QuickOutcome =
  | { ok: true; result: AgentStartResult; attempt: null }
  | { ok: false; error: string; attempt: StartAttempt };

/**
 * Start one agent on one task. No text sends "Work on this task". A failure
 * gives back its attempt, so a retry of the same words on the same machine
 * keeps its key, and the server never starts a second session. A success
 * remembers the machine.
 */
export async function startQuick(ask: {
  taskId: string;
  placeId: string;
  text: string;
  attempt: StartAttempt | null;
  start: (taskId: string, body: AgentStartBody) => Promise<AgentStartResult>;
  remember: (placeId: string) => void;
  makeKey?: () => string;
}): Promise<QuickOutcome> {
  const body = instructionOf(ask.text).slice(0, MAX_INSTRUCTION);
  const attempt = startKey(ask.attempt, ask.placeId, body, ask.makeKey ?? newIdempotencyKey);
  try {
    const result = await ask.start(ask.taskId, {
      connection_id: ask.placeId,
      body,
      idempotency_key: attempt.key,
    });
    ask.remember(ask.placeId);
    return { ok: true, result, attempt: null };
  } catch (err) {
    const status = err instanceof ProjectsApiError ? err.status : undefined;
    return { ok: false, error: startFailure(status, err instanceof Error ? err.message : undefined), attempt };
  }
}
