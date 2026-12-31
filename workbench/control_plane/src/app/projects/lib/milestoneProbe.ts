"use client";

/**
 * Ask whether the milestone words are on (WS-39 EM-3).
 *
 * The words must be right before a member opens a project: My tasks, the
 * settings of types and a chat card all write one. So the Projects page and
 * the chat trail ask here. The answer goes through the one read cache, so one
 * question serves every caller, and a change of member or org asks again. A
 * failure keeps today's word.
 *
 * The signal is one that the server already gives (EM-6): the built-in type
 * "Epic" carries the label "Milestone" while the flag holds the org. So the
 * question is one small read of the types of a project, and no request fails
 * while the flag is off. Only an org with no project asks `readPlanFlag`.
 */
import { useEffect } from "react";

import { read } from "@/lib/dataCache";
import { setMilestoneFlag } from "@/lib/planFlag";
import { useMilestoneFlag } from "@/lib/useMilestoneFlag";
import { useCachedResource } from "@/lib/useCachedResource";

import { type TaskTypeRow, projectsApi, projectsKey } from "./api";
import { PROBE_CURSOR, PROBE_NODE, flagFromTypes, readPlanFlag } from "./planView";

/** Not under `projects/`: a write of a task must not ask again. */
export const FLAG_KEY = "milestone-flag";

export async function askPlanFlag(): Promise<{ on: boolean }> {
  // The page reads the same tree, so the cache serves one of us.
  const tree = await read(projectsKey("tree"), () => projectsApi.tree());
  const node = tree.rows[0]?.id ?? tree.personal?.[0]?.id;
  if (node) {
    const told = flagFromTypes(((await projectsApi.types(node)).rows as TaskTypeRow[]));
    if (told !== null) return { on: told };
  }
  return { on: await readPlanFlag(() => projectsApi.projectPlan(PROBE_NODE, PROBE_CURSOR)) };
}

/** The flag, and the question when *wanted*. */
export function useMilestoneProbe(wanted: boolean): boolean {
  const { data } = useCachedResource(wanted ? FLAG_KEY : null, askPlanFlag);
  useEffect(() => {
    if (data) setMilestoneFlag(data.on);
  }, [data]);
  return useMilestoneFlag();
}
