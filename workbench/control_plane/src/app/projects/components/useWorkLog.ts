"use client";

/**
 * The reads of the work log of one agent session (SRV-5d, task 7396,
 * `metorite_forge.md` §23.5 D and E).
 *
 * - While the run is open, it reads with the `after` cursor on the poll of the
 *   run panel. A hidden page reads nothing.
 * - When the run ends, it waits `WORK_LOG_LATE_MS` and reads the whole log
 *   again, because a late batch can sit below the cursor.
 * - A 404 means off, and so does `on: false` of the organization: it holds no
 *   line, and it reads no more until the card opens again.
 * - Each other failed read waits longer than the one before it, up to
 *   `WORK_LOG_RETRY_MAX_MS`. A failure shows only after an answer said `on`.
 * - The card draws first with the first answer, so the block moves nothing
 *   when it arrives (DESIGN_SYSTEM.md M1). `waiting` says that, for at most
 *   `WORK_LOG_HOLD_MS`.
 * - The panel closes, and each timer ends.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { agentRunsApi } from "../lib/api";
import { mergeLogRows, type WorkLogRow } from "../lib/workLog";

/** The poll of the run panel (`AGENT_RUN_POLL_MS`). The panel passes it in. */
const DEFAULT_POLL_MS = 5_000;
/** §23.5 D: a Foreman sends one call a minute, so a late batch needs that long. */
export const WORK_LOG_LATE_MS = 60_000;
/** The longest wait between two reads that failed. */
export const WORK_LOG_RETRY_MAX_MS = 120_000;
/** The longest time that the first draw of the card waits for the first read. */
export const WORK_LOG_HOLD_MS = 800;
/** A stop for a server that always says `more`. One run holds far fewer. */
const MAX_PAGES = 50;

interface Held {
  runId: string;
  rows: WorkLogRow[];
  tool: string | null;
  /** The `after` of the next read. */
  after: string | null;
}

const NONE: WorkLogRow[] = [];

export function useWorkLog(
  runId: string | null,
  open: boolean,
  pollMs: number = DEFAULT_POLL_MS,
  /** The task of the card. The wait of the first draw starts anew for each. */
  card = "",
  /** The card knows its runs, so with no `runId` it draws with no log. */
  cardReady = false,
) {
  const held = useRef<Held | null>(null);
  /** The run whose last good answer said `on`. */
  const on = useRef<string | null>(null);
  const [shown, setShown] = useState<{ runId: string; rows: WorkLogRow[]; tool: string | null } | null>(null);
  /** The card drew once, so nothing waits for a read any more. */
  const [drawn, setDrawn] = useState<string | null>(null);
  const [failedFor, setFailedFor] = useState<string | null>(null);
  /** A press of "Try again" starts the reads anew. */
  const [attempt, setAttempt] = useState(0);

  // Set in the render, as React asks for a value that follows from the props.
  if (cardReady && !runId && drawn !== card) setDrawn(card);

  useEffect(() => {
    if (!runId) return;
    let live = true;
    let off = false;
    let busy = false;
    let late: ReturnType<typeof setTimeout> | undefined;
    let waiting: (() => void) | undefined;
    /** Reads that failed in a row, and the ticks of the poll to let pass. */
    let fails = 0;
    let skip = 0;
    const hold = setTimeout(() => setDrawn(card), WORK_LOG_HOLD_MS);
    const hidden = () => typeof document !== "undefined" && document.hidden;
    const stop = () => {
      off = true;
      clearInterval(interval);
      clearTimeout(late);
    };
    const keep = (next: Held) => {
      held.current = next;
      setShown({ runId, rows: next.rows, tool: next.tool });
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
        let tool = have?.tool ?? null;
        for (let i = 0; i < MAX_PAGES; i++) {
          const page = await agentRunsApi.log(runId, after ?? undefined);
          if (!live) return;
          if (!page?.on) {
            stop();
            on.current = null;
            return keep({ runId, rows: [], tool: null, after: null });
          }
          on.current = runId;
          tool = page.tool;
          rows = mergeLogRows(rows, page.rows);
          after = page.next ?? after;
          if (!page.more) break;
        }
        fails = 0;
        keep({ runId, rows, tool, after });
      } catch {
        // A failed read keeps the lines that show. A later read tries again.
        if (!live) return;
        fails += 1;
        skip = Math.min(2 ** fails, Math.floor(WORK_LOG_RETRY_MAX_MS / pollMs)) - 1;
        if (on.current === runId) setFailedFor(runId);
      } finally {
        busy = false;
        if (live) setDrawn(card);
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
    // An ended run polls only to try a failed read again.
    const interval = setInterval(() => {
      if (hidden() || (!open && fails === 0)) return;
      if (skip > 0) skip -= 1;
      else void read(!open);
    }, pollMs);
    if (!open) late = setTimeout(readLate, WORK_LOG_LATE_MS);
    return () => {
      live = false;
      clearTimeout(hold);
      stop();
      if (waiting) document.removeEventListener("visibilitychange", waiting);
    };
  }, [runId, open, pollMs, attempt, card]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const mine = runId && shown?.runId === runId ? shown : null;
  const rows = mine?.rows ?? NONE;
  // A failure shows only while there is no line to show.
  const failed = runId !== null && failedFor === runId && rows.length === 0;
  return { rows, tool: mine?.tool ?? null, failed, retry, waiting: runId !== null && drawn !== card };
}
