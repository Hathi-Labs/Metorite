"use client";

/**
 * The "new" and "changed" marks of the file tree (STU-CF-R2). No event says that the agent saved a
 * file, so the page asks, as `draftWatch.ts` does for the manifest: it reads the files again while
 * a chat run is live, and once when the run ends. The files before the run are the base of each
 * mark. The marks stay until the next run starts. The rule is `turnMarks` of `ideShell.ts`.
 *
 * It only listens to the chat runs. It starts none and it changes none.
 */
import { useEffect, useRef, useState } from "react";

import { getActiveSessionIds, subscribeAllSessions } from "@/lib/chatStore";

import { turnMarks, type FileMark } from "./ideShell";
import type { DraftFiles } from "./useDraftFiles";

/** How often the files are read while a run is live. */
export const FILES_POLL_MS = 4_000;

export function useTurnMarks(files: DraftFiles, enabled: boolean): { marks: Readonly<Record<string, FileMark>>; building: boolean } {
  const [marks, setMarks] = useState<Readonly<Record<string, FileMark>>>({});
  const [building, setBuilding] = useState(false);
  const latest = useRef(files);
  useEffect(() => { latest.current = files; });

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    let was = false;
    let before: Readonly<Record<string, string>> | null = null;
    let timer: ReturnType<typeof setInterval> | null = null;
    const read = async () => {
      const after = await latest.current.refresh();
      if (!alive || !after) return;
      // A run that was live before the first read: that read is the base.
      if (before === null) before = after;
      else setMarks(turnMarks(before, after));
    };
    const check = () => {
      const now = getActiveSessionIds().size > 0;
      if (now === was) return;
      was = now;
      setBuilding(now);
      if (now) {
        before = latest.current.state.loaded?.files ?? null;
        setMarks({});
        timer = setInterval(() => { if (document.visibilityState === "visible") void read(); }, FILES_POLL_MS);
        return;
      }
      if (timer) clearInterval(timer);
      timer = null;
      void read();
    };
    check();
    const stop = subscribeAllSessions(check);
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
      stop();
    };
  }, [enabled]);

  return { marks, building };
}
