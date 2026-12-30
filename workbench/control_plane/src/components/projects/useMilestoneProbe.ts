"use client";

/**
 * Ask once whether the milestone words are on (WS-39 EM-3).
 *
 * The chat can open before any Projects page. A card that writes the word then
 * probes one plan read, as `usePlanRead` does. A 404 means the flag is off. A
 * failure keeps the old word, which is what a member reads today.
 */
import { useEffect } from "react";

import { projectsApi } from "@/app/projects/lib/api";
import { probePlan } from "@/app/projects/lib/planView";
import { setMilestoneFlag, useMilestoneFlag } from "@/lib/planFlag";

export function useMilestoneProbe(wanted: boolean): boolean {
  useEffect(() => {
    if (!wanted) return;
    void (async () => {
      try {
        const node = (await projectsApi.tree()).rows[0]?.id;
        if (node) setMilestoneFlag((await probePlan(() => projectsApi.projectPlan(node))).on);
      } catch {
        // The card keeps today's word.
      }
    })();
  }, [wanted]);
  return useMilestoneFlag();
}
