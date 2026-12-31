"use client";

/**
 * The plan read of one node, through the one cache (WS-39 EM-4).
 *
 * A write through the Projects client drops each cached Projects read, so this
 * one reads again after a change from the task card. A 404 means the flag is
 * off. Each answer goes into `planFlag`, so the words of the app agree with it.
 */
import { useEffect } from "react";

import { setMilestoneFlag } from "@/lib/planFlag";
import { useCachedResource } from "@/lib/useCachedResource";

import { projectsApi, projectsKey } from "../lib/api";
import { type PlanProbe, probePlan } from "../lib/planView";

export function usePlanRead(nodeId: string | null) {
  const read = useCachedResource<PlanProbe>(
    nodeId ? projectsKey(`nodes/${nodeId}/plan`) : null,
    () => probePlan(() => projectsApi.projectPlan(nodeId as string)),
  );
  const answered = read.data ? read.data.on : null;
  useEffect(() => {
    if (answered !== null) setMilestoneFlag(answered);
  }, [answered]);
  return read;
}
