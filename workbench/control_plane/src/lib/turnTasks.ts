/**
 * What one chat reply really used: the tasks its own Projects tool results
 * print, with the statuses, tags, projects and people beside them.
 *
 * Spec: `project-docs/specs/task_references.md` §6 TR-5b (task 1595). Owner
 * choice, 2026-11-30: "Link only a task that the reply really used". The word
 * form `task 12` links through this list, or through the title written after
 * it (`TaskWordRef`). A bare `#12` does not read this file.
 *
 * "Used" means all of these, and nothing else:
 *
 * - The tool result belongs to THIS message: a tool of the turn, or a step of
 *   a sub-run that the turn asked (`subAgentTools`). The words of the sub-run's
 *   own answer do not count, because a model wrote them.
 * - The tool is a Projects tool, by its exact name. An email, a CRM record or
 *   a connected MCP server can print a line that looks like a task row.
 * - The tool finished (`done`), and its result holds the task's number, title
 *   and id, in a shape that `entityIndex.ts` reads. The stream cuts a result
 *   at 2000 characters, so a row after the cut is not here.
 *
 * The My Tasks tools (`my_tasks_*`) print no task number, so they add nothing.
 *
 * Pure and framework-free, so the node-env vitest can hold it.
 * Fence: `turnTasks.test.ts`.
 */

import type { HandOffLike } from "@/lib/delegatedSteps";
import { buildEntityIndex, type EntityIndex } from "@/lib/entityIndex";

/** The Projects tools that the card file's list (`PROJECT_CARD_TOOLS`) does
 *  not name. */
export const OTHER_PROJECT_TOOLS: readonly string[] = [
  // SW-121c (task 5039): who answers for the member. No row of the three
  // stand-in tools prints a task number.
  "add_answer_stand_in",
  // FORGE-W4: the machines and the sessions of the member's own agents.
  "agent_places",
  "agent_questions",
  // WS-AGA AGA-11: the agents at work and the runs of one agent. Neither
  // prints a task number.
  "agent_recent_runs",
  "agent_sessions",
  "agents_list",
  "answer_agent_question",
  "answer_stand_ins",
  "export_tasks",
  "find_similar_tasks",
  "get_plan",
  "list_reminders",
  "needs_attention",
  "remove_answer_stand_in",
  "set_project_github_repo",
  // FORGE-10b: the stopped agents, and the press that starts them again.
  "restart_agents",
  "restart_silent_agent",
  "start_agent",
  "stop_agent",
  "stopped_agents",
  "triage_verdict",
];

/** A tool event, or a step of a sub-run. `mcp` marks a connected server. */
type TurnEvent = HandOffLike & { mcp?: unknown };

/**
 * The index of the turn's Projects tool results. Its `tasks` are the used
 * tasks. `cardTools` is the card file's list of Projects tools
 * (`PROJECT_CARD_TOOLS`).
 */
export function turnIndex(
  events: readonly TurnEvent[] | undefined,
  cardTools: readonly string[],
): EntityIndex {
  const projects = new Set([...cardTools, ...OTHER_PROJECT_TOOLS]);
  const steps = (events ?? []).flatMap((e) => [e, ...(e.subAgentTools ?? [])]);
  return buildEntityIndex(
    steps.filter((s) => !("mcp" in s && s.mcp) && projects.has(s.name)),
  );
}
