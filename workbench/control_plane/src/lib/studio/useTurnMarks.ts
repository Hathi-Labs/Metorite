"use client";

/**
 * The "new" and "changed" marks of the file tree, and "Mira is working" (STU-CF-R2). The rules are
 * in `turnWatch.ts`. This file wires them to React and to the chat runs.
 *
 * It only LISTENS to the chat runs and READS the build threads of the app (`buildThreadsOf`). It
 * starts no run and it changes no thread.
 */
import { useEffect, useRef, useState } from "react";

import { getActiveSessionIds, subscribeAllSessions } from "@/lib/chatStore";
import { buildThreadsOf } from "@/lib/sessions";

import type { FileMark } from "./ideShell";
import { buildRunning, watchTurns } from "./turnWatch";
import type { DraftFiles } from "./useDraftFiles";

export function useTurnMarks(pkg: string, files: DraftFiles): { marks: Readonly<Record<string, FileMark>>; building: boolean } {
  const [marks, setMarks] = useState<Readonly<Record<string, FileMark>>>({});
  const [building, setBuilding] = useState(false);
  const latest = useRef(files);
  useEffect(() => { latest.current = files; });

  useEffect(() => watchTurns({
    running: () => {
      const active = getActiveSessionIds();
      return active.size > 0 && buildRunning(buildThreadsOf(pkg), active);
    },
    subscribe: subscribeAllSessions,
    stored: () => latest.current.state.loaded?.files ?? null,
    refresh: () => latest.current.refresh(),
    onOwnSave: (fn) => latest.current.onOwnSave(fn),
    every: (fn, ms) => {
      const timer = setInterval(() => { if (document.visibilityState === "visible") fn(); }, ms);
      return () => clearInterval(timer);
    },
    marks: setMarks,
    building: setBuilding,
  }), [pkg]);

  return { marks, building };
}
