/**
 * The hand-off of a task to a Claude cloud session (CLD-3b,
 * `metorite_forge.md` §19.4).
 *
 * Start on a Claude cloud place opens NO run and calls no route of ours. It
 * copies a prompt and opens claude.ai, and the member sends the prompt there.
 * The session then claims the task, and that claim opens the run. A run made
 * here first would hold the task, and the session would get a 409 on its own
 * task.
 *
 * ⚠️ The prompt names the task by its id, its number and its link, and holds the
 * words that the member typed. It never holds the title, the description or a
 * comment: other people write those, and the prompt goes in as an instruction
 * of the member. It holds no token. The session signs in through the connector.
 */

import { productName } from "@/lib/brand";

import { instructionOf } from "./agentBlock";
import { BLOCK_COPY } from "./agentBlockCopy";
import { CLAUDE_CODE_URL } from "./agentReach";
import type { AgentRun } from "./agentRuns";
import { taskDeepLink } from "./card";

/** The facts of a task that a prompt may hold. There is no title on purpose. */
export interface HandoffTask {
  id: string;
  number?: number | null;
  /** The organization of the link, so it opens in the right account. */
  org?: string | null;
}

/** The prompt that the member sends on claude.ai. `origin` is the address of this app. */
export function cloudPrompt(task: HandoffTask, words: string, origin: string): string {
  const name = task.number == null ? "the task" : `task #${task.number}`;
  return [
    `Use the ${productName()} connector to work on ${name}.`,
    `Link: ${taskDeepLink({ id: task.id }, origin, task.org)}`,
    "",
    `1. Call get_task with task_id "${task.id}" and keep its version.`,
    `2. Call claim_task with task_id "${task.id}", that version as expected_version, and host_kind "cloud". Send the link of this session as external_link. If you do not know the link, leave it out.`,
    "3. When the claim worked, do this:",
    "",
    instructionOf(words),
  ].join("\n");
}

/**
 * Task 7309. The prompt for a request that waits until the member opens their
 * agent. The words are on the task already, so the prompt only names it, and
 * the claim takes the waiting run. It holds the same facts as `cloudPrompt`.
 */
export function waitingPrompt(task: HandoffTask, runId: string, origin: string): string {
  const name = task.number == null ? "the task" : `task #${task.number}`;
  return [
    `Use the ${productName()} connector to work on ${name}.`,
    `Link: ${taskDeepLink({ id: task.id }, origin, task.org)}`,
    "",
    `1. Call get_task with task_id "${task.id}" and keep its version.`,
    `2. Call claim_task with task_id "${task.id}" and that version as expected_version. Send the name of this computer as host.`,
    `3. Call get_agent_run with run_id "${runId}", and do what its first prompt asks.`,
  ].join("\n");
}

/** The two browser acts of a hand-off. A test gives its own. */
export interface HandoffTools {
  copy: (text: string) => Promise<void>;
  open: (url: string) => void;
}

export const browserTools: HandoffTools = {
  copy: async (text) => navigator.clipboard.writeText(text),
  open: (url) => void window.open(url, "_blank", "noopener,noreferrer"),
};

/** What the card shows after a press of Start. */
export interface Handoff {
  prompt: string;
  /** False when the browser refused the copy. The card then says so. */
  copied: boolean;
}

/**
 * Copy the prompt, then open claude.ai. When the copy fails, claude.ai stays
 * closed, because the member has nothing to paste yet.
 */
export async function handOff(prompt: string, tools: HandoffTools = browserTools): Promise<Handoff> {
  try {
    await tools.copy(prompt);
  } catch {
    return { prompt, copied: false };
  }
  tools.open(CLAUDE_CODE_URL);
  return { prompt, copied: true };
}

/**
 * The second fact of the Stop dialog, or null. No API ends a session on
 * claude.ai (§19.4), so its member archives it there. `mine` is the member of
 * the run, because nobody else can open that session.
 */
export function stopNote(
  run: Pick<AgentRun, "agent_host_kind">,
  client: string,
  cloudOn: boolean,
  mine: boolean,
): string | null {
  if (!cloudOn || !mine || run.agent_host_kind !== "cloud" || !/^claude\b/i.test(client)) return null;
  return BLOCK_COPY.stopCloudNote;
}
