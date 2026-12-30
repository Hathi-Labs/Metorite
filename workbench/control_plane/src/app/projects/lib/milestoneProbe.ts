"use client";

/**
 * Ask whether the milestone words are on (WS-39 EM-3).
 *
 * The words must be right before a member opens a project: My tasks, the
 * settings of types and a chat card all write one. So the Projects page and
 * the chat trail ask here. The answer goes through the one read cache, so one
 * request serves every caller, and a change of member or org asks again. The
 * request costs the server no SQL (`readPlanFlag`). A failure keeps today's
 * word.
 */
import { useEffect } from "react";

import { setMilestoneFlag, useMilestoneFlag } from "@/lib/planFlag";
import { useCachedResource } from "@/lib/useCachedResource";

import { projectsApi } from "./api";
import { PROBE_CURSOR, PROBE_NODE, readPlanFlag } from "./planView";

/** Not under `projects/`: a write of a task must not ask again. */
export const FLAG_KEY = "milestone-flag";

export async function askPlanFlag(): Promise<{ on: boolean }> {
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
