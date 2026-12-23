"use client";

/**
 * After a hand-off to claude.ai (CLD-3b), no run is here to poll. So the panel
 * asks for the runs of the task until the cloud session claims it, and then it
 * shows that run. It asks only while the hand-off card is open and the page is
 * in front. `known` is the run that the panel already holds.
 */

import { useEffect, useRef } from "react";

import { agentRunsApi } from "../lib/api";
import { type AgentRun, isOpenRun } from "../lib/agentRuns";

const WATCH_MS = 5_000;

/** The open run that a claim made, or null. */
export function claimedRun(runs: readonly AgentRun[] | null, known: string | null): AgentRun | null {
  return runs?.find((run) => isOpenRun(run) && run.id !== known) ?? null;
}

export function useHandoffWatch(
  active: boolean,
  taskId: string,
  known: string | null,
  onFound: (run: AgentRun) => void,
): void {
  const found = useRef(onFound);
  useEffect(() => {
    found.current = onFound;
  });
  useEffect(() => {
    if (!active) return;
    let live = true;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void agentRunsApi
        .list(taskId)
        .then((runs) => {
          const run = live ? claimedRun(runs, known) : null;
          if (run) found.current(run);
        })
        // A failed read tries again at the next turn.
        .catch(() => undefined);
    }, WATCH_MS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [active, taskId, known]);
}
