"use client";

/**
 * Ask once per page load whether the milestone words are on (WS-39 EM-3).
 *
 * The words must be right before a member opens a project: My tasks, the
 * settings of types and a chat card all write one. So the Projects page and
 * the chat trail ask here. The answer is one plan read of the first node of
 * the tree, and a 404 means the flag is off. A failure keeps today's word and
 * lets the next caller ask again.
 */
import { useEffect } from "react";

import { setMilestoneFlag, useMilestoneFlag } from "@/lib/planFlag";

import { projectsApi } from "./api";
import { probePlan } from "./planView";

let asked: Promise<void> | null = null;

export function askMilestoneFlag(): Promise<void> {
  asked ??= (async () => {
    try {
      const node = (await projectsApi.tree()).rows[0]?.id;
      if (!node) {
        asked = null;
        return;
      }
      setMilestoneFlag((await probePlan(() => projectsApi.projectPlan(node))).on);
    } catch {
      asked = null;
    }
  })();
  return asked;
}

/** The flag, and the question when *wanted*. */
export function useMilestoneProbe(wanted: boolean): boolean {
  useEffect(() => {
    if (wanted) void askMilestoneFlag();
  }, [wanted]);
  return useMilestoneFlag();
}
