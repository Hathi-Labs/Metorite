/**
 * The holder line of a task that an AI session holds (SW-5,
 * `agent_coordination.md` slice SW-5).
 *
 * "Worked by Claude Code for Priya Rao since 09:14". The facts are the
 * `held_by` object that the gateway puts on each task row (`held_by_of` in
 * `routes/projects/filters.py`): the member, the client and the start of the
 * hold. The wording lives in ONE helper, `holderLine` in `agentRuns.ts`, which
 * the task card and the run panel both call (task 3913). This file keeps the
 * row type and re-exports the helper for the card.
 * Fence: `agentHolder.test.ts`.
 */

export { holderLine, sinceText } from "./agentRuns";

/** The `held_by` of a task row. Every field but `member` may be absent. */
export interface TaskHeldBy {
  member: string;
  member_name?: string | null;
  client_via?: string | null;
  client_name?: string | null;
  since?: string | null;
  last_activity_at?: string | null;
  /** The LEASE ended (hours of silence). The next claim may take the task over. */
  stale?: boolean;
}
