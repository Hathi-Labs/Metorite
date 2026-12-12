"use client";

/**
 * useUsageReport: the two reads of the Usage tab (ORG-USAGE-1).
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §12.7 and §12.8.
 *
 * 1. **The check, on load.** For a holder of `admin:audit:read` only, the page
 *    asks `GET /api/admin/usage/status`. It has the gates of the report and
 *    runs no SQL. The tab draws only on its 200, so an org that the flag does
 *    not hold sees no tab: the web app fails closed.
 * 2. **The report, on open.** `GET /api/admin/usage/members` runs only when the
 *    admin opens the tab, and again on Refresh (fix round 1: a page open costs
 *    no read of the counts).
 *
 * A failed refresh over a report already on screen keeps the report and raises
 * the error beside it. A 401, a 403 or a 404 of either read takes the tab away.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { readUsageReport, type UsageReport } from "./usageTable";

export interface UsageReportState {
  /** True once the check answered 200 and no read since closed the tab. */
  shown: boolean;
  /** True while the check is in flight, so a `?tab=usage` link waits. */
  pending: boolean;
  /** The last report the read answered with a 200, or null. */
  report: UsageReport | null;
  /** True while a report read is in flight. */
  loading: boolean;
  /** The words of a failed refresh over a report on screen, or "". */
  error: string;
  refresh: () => void;
}

/** The answers that take the tab off the screen (§12.7: fail closed). */
const FAIL_CLOSED = new Set([401, 403, 404]);

/**
 * @param enabled the viewer holds `admin:audit:read`.
 * @param open the Usage tab is the open tab. The report reads only then.
 */
export function useUsageReport(enabled: boolean, open: boolean): UsageReportState {
  const [checked, setChecked] = useState<boolean | null>(null);
  const [closed, setClosed] = useState(false);
  const [report, setReport] = useState<UsageReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const hasReport = useRef(false);
  const asked = useRef(false);
  const seq = useRef(0);

  const check = useCallback(async () => {
    try {
      const res = await fetch("/api/admin/usage/status", { cache: "no-store" });
      setChecked(res.ok);
    } catch {
      setChecked(false);
    }
  }, []);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    asked.current = true;
    setLoading(true);
    try {
      const res = await fetch("/api/admin/usage/members", { cache: "no-store" });
      if (mine !== seq.current) return;
      const parsed = res.ok ? readUsageReport(await res.json().catch(() => null)) : null;
      if (parsed) {
        hasReport.current = true;
        setReport(parsed);
        setError("");
        return;
      }
      // A 404 (the flag went off), a 401 or a 403 (the right went away) takes
      // the tab away, so it fails closed. So does a first read that gave no
      // report.
      if (FAIL_CLOSED.has(res.status) || !hasReport.current) {
        hasReport.current = false;
        setReport(null);
        setClosed(true);
        setError("");
        return;
      }
      setError(
        `Could not refresh the usage counts (${res.status}). The table shows the last counts. Try again.`
      );
    } catch {
      if (mine !== seq.current) return;
      if (hasReport.current) {
        setError("Could not refresh the usage counts. The connection failed. Try again.");
      } else {
        setClosed(true);
      }
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, []);

  // The check, once, when the viewer holds the right.
  useEffect(() => {
    if (!enabled) return;
    // Wrapped, so the effect reaches no setState synchronously.
    const run = async () => {
      await check();
    };
    void run();
  }, [enabled, check]);

  // The report, the first time the tab opens after a 200 of the check.
  useEffect(() => {
    if (!enabled || !open || checked !== true || asked.current) return;
    const run = async () => {
      await load();
    };
    void run();
  }, [enabled, open, checked, load]);

  const shown = enabled && checked === true && !closed;
  return {
    shown,
    pending: enabled && checked === null,
    report: shown ? report : null,
    loading: shown && loading,
    error: shown ? error : "",
    refresh: () => void load(),
  };
}
