/**
 * The agents that a member may START a chat with (RSA-3 row M).
 *
 * The gateway marks an entry of `GET /agent` with `retired: true` when the
 * member's own organization is on `SPECIALISTS_RETIRED_ORGS` (`_stamp_retired`,
 * `routes/agent.py`). The one assistant does the work of such an agent with tools
 * that it loads. The entry stays in the list, because an open chat of that agent
 * still reads its name and its tier from it.
 *
 * So each picker draws `offeredAgents(list)`, and each lookup by name keeps the
 * whole list. No file here names a retired agent.
 *
 * Fence: `offeredAgents.test.ts`.
 */
export function offeredAgents<T extends { retired?: boolean }>(agents: readonly T[]): T[] {
  return agents.filter((a) => a.retired !== true);
}
