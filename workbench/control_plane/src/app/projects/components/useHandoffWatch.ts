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

/**
 * The run that a claim made, or null. An open run that the panel does not hold
 * is one. So is a run that was not there when the card opened: a session can
 * claim and finish while the member is on claude.ai. `before` is null until the
 * first read answers.
 */
export function claimedRun(
  runs: readonly AgentRun[] | null,
  known: string | null,
  before: ReadonlySet<string> | null,
): AgentRun | null {
  const open = runs?.find((run) => isOpenRun(run) && run.id !== known);
  if (open) return open;
  return (before && runs?.find((run) => !before.has(run.id))) || null;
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
    let before: ReadonlySet<string> | null = null;
    void agentRunsApi
      .list(taskId)
      .then((runs) => {
        if (runs) before = new Set(runs.map((run) => run.id));
      })
      .catch(() => undefined);
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void agentRunsApi
        .list(taskId)
        .then((runs) => {
          const run = live ? claimedRun(runs, known, before) : null;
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
