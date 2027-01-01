"use client";

/**
 * The reads of the work log of one agent session (SRV-5d, task 7396,
 * `metorite_forge.md` §23.5 D and E).
 *
 * - While the run is open, it reads with the `after` cursor on the poll of the
 *   run panel. A hidden page reads nothing.
 * - When the run ends, it waits `WORK_LOG_LATE_MS` and reads the whole log
 *   again, because a late batch can sit below the cursor.
 * - A 404 means off: it stops, and it holds no line. "Off" of the
 *   organization (`on: false`) also drops the lines.
 * - The panel closes, and each timer ends.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { agentRunsApi } from "../lib/api";
import { mergeLogRows, type WorkLogRow } from "../lib/workLog";

/** The poll of the run panel (`AGENT_RUN_POLL_MS`). The panel passes it in. */
const DEFAULT_POLL_MS = 5_000;
/** §23.5 D: a Foreman sends one call a minute, so a late batch needs that long. */
export const WORK_LOG_LATE_MS = 60_000;
/** A stop for a server that always says `more`. One run holds far fewer. */
const MAX_PAGES = 50;

interface Held {
  runId: string;
  rows: WorkLogRow[];
  /** The `after` of the next read. */
  after: string | null;
}

const NONE: WorkLogRow[] = [];

export function useWorkLog(runId: string | null, open: boolean, pollMs: number = DEFAULT_POLL_MS) {
  const held = useRef<Held | null>(null);
  const [shown, setShown] = useState<{ runId: string; rows: WorkLogRow[] } | null>(null);
  const [failedFor, setFailedFor] = useState<string | null>(null);
  /** A press of "Try again" starts the reads anew. */
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!runId) return;
    let live = true;
    let off = false;
    let busy = false;
    let interval: ReturnType<typeof setInterval> | undefined;
    let late: ReturnType<typeof setTimeout> | undefined;
    let waiting: (() => void) | undefined;
    const hidden = () => typeof document !== "undefined" && document.hidden;
    const stop = () => {
      off = true;
      clearInterval(interval);
      clearTimeout(late);
    };
    const keep = (next: Held) => {
      held.current = next;
      setShown({ runId, rows: next.rows });
      setFailedFor(null);
    };

    /** Read to the last page. `whole` starts at the first line, and replaces. */
    const read = async (whole: boolean) => {
      if (busy || off) return;
      busy = true;
      try {
        const have = !whole && held.current?.runId === runId ? held.current : null;
        let after = have?.after ?? null;
        let rows = have?.rows ?? [];
        for (let i = 0; i < MAX_PAGES; i++) {
          const page = await agentRunsApi.log(runId, after ?? undefined);
          if (!live) return;
          if (!page) stop();
          if (!page?.on) return keep({ runId, rows: [], after: null });
          rows = mergeLogRows(rows, page.rows);
          after = page.next ?? after;
          if (!page.more) break;
        }
        keep({ runId, rows, after });
      } catch {
        // A failed read keeps the lines that show. The next read tries again.
        if (live) setFailedFor(runId);
      } finally {
        busy = false;
      }
    };

    /** The read of the whole log, now or on the next time the page shows. */
    const readLate = () => {
      if (!hidden()) return void read(true);
      waiting = () => {
        if (hidden()) return;
        document.removeEventListener("visibilitychange", waiting!);
        void read(true);
      };
      document.addEventListener("visibilitychange", waiting);
    };

    void read(!open);
    if (open) {
      interval = setInterval(() => {
        if (!hidden()) void read(false);
      }, pollMs);
    } else {
      late = setTimeout(readLate, WORK_LOG_LATE_MS);
    }
    return () => {
      live = false;
      stop();
      if (waiting) document.removeEventListener("visibilitychange", waiting);
    };
  }, [runId, open, pollMs, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const rows = runId && shown?.runId === runId ? shown.rows : NONE;
  // A failure shows only while there is no line to show.
  const failed = runId !== null && failedFor === runId && rows.length === 0;
  return { rows, failed, retry };
}
