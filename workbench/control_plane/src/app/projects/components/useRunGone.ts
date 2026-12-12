"use client";

import { useEffect, useRef } from "react";

import { type AgentRun, goneReport, runIsGone } from "../lib/agentRuns";

/**
 * SW-121e3. Report to the task panel whether nobody can answer the open
 * question of *run* (`runIsGone`). It reports on a change only: true when the
 * run turns gone, false when it ends, is answered, shows a live question, the
 * task changes, or the panel unmounts. A new callback with the same facts
 * reports nothing. The ref holds the newest callback, and it is written in an
 * effect that is declared before the reporting effect.
 */
export function useRunGone(
  run: Pick<AgentRun, "task_id" | "status" | "open_elicitation"> | null | undefined,
  taskId: string,
  enabled: boolean,
  onRunGone?: (taskId: string, gone: boolean) => void,
): void {
  const callback = useRef(onRunGone);
  useEffect(() => {
    callback.current = onRunGone;
  }, [onRunGone]);
  const gone = enabled && runIsGone(run, taskId);
  useEffect(() => goneReport(() => callback.current, taskId, gone), [gone, taskId]);
}
