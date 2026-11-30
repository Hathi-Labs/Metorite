/**
 * SW-59b (`agent_coordination.md` SW-59): the two readings of a run role.
 *
 * - `roleChip` is the word on the chip of a map node. A role is display data,
 *   so every chip is neutral. No role gives no chip.
 * - `verifiedByOf` is the "Verified by" line of the run panel. It reads the
 *   NEWEST run with the role `verifier` on the task, open or ended. A member
 *   prompt reopens an ended run, and a reopen clears its role on the server
 *   (`_clear_run_label`). The panel keeps the last answer for that case.
 *
 * Neither reads a gate. A self-declared role is evidence for a reviewer.
 */

import type { RunRole } from "./agentMap";
import { type AgentRun, runIdentity } from "./agentRuns";

const WORDS: Readonly<Record<RunRole, string>> = {
  orchestrator: "Orchestrator",
  builder: "Builder",
  verifier: "Verifier",
  reviewer: "Reviewer",
  merger: "Merger",
};

export interface RoleChip {
  /** The role word: "Builder". */
  label: string;
  /** The read-aloud and hover text: "Role: Builder". */
  title: string;
}

/** The chip of a role, or `null` for no role or a word that is not known. */
export function roleChip(role: RunRole | string | null | undefined): RoleChip | null {
  if (typeof role !== "string" || !Object.prototype.hasOwnProperty.call(WORDS, role)) return null;
  const label = WORDS[role as RunRole];
  return { label, title: `Role: ${label}` };
}

export type VerifierRun = Pick<
  AgentRun,
  "id" | "role" | "agent_label" | "client_via" | "client_name" | "client_host" | "started_at"
>;

export interface VerifiedBy {
  /** The run that declared the role. */
  runId: string;
  /** The agent label of the wire, with its client: "Claude Code (qa-1)". */
  label: string;
}

/** The newest run with the role `verifier`, else `null`. `runs` is any order. */
export function verifiedByOf(runs: readonly VerifierRun[]): VerifiedBy | null {
  const stamp = (r: VerifierRun) => {
    const at = Date.parse(r.started_at ?? "");
    return Number.isNaN(at) ? 0 : at;
  };
  const found = runs
    .filter((r) => r.role === "verifier")
    // Stable: runs with one start (or none) keep the wire order, newest first.
    .sort((a, b) => stamp(b) - stamp(a))[0];
  return found ? { runId: found.id, label: runIdentity(found) } : null;
}

/**
 * What the panel draws after a re-read. A read with no verifier keeps the
 * earlier answer, because a reopen clears the role of the run it reopens.
 */
export function keepVerifiedBy(held: VerifiedBy | null, read: VerifiedBy | null): VerifiedBy | null {
  return read ?? held;
}

/** The line: "Verified by Claude Code (qa-1)". */
export function verifiedByText(by: VerifiedBy): string {
  return `Verified by ${by.label}`;
}
