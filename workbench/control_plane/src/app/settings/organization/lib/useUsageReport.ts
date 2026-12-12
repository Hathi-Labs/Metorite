"use client";

/**
 * useUsageReport: the one read of the Usage tab (ORG-USAGE-1).
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §12.7 and §12.8.
 *
 * The page asks the read once on load, and only for a holder of
 * `admin:audit:read`. The tab draws only on a 200 answer, so a 404 (the flag
 * is off for the org), a 403 or a fault draws nothing: the web app fails
 * closed. A failed refresh over a report already on screen keeps the report
 * and raises the error beside it. A 401, a 403 or a 404 always takes the
 * report away.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { readUsageReport, type UsageReport } from "./usageTable";

export interface UsageReportState {
  /** The last report the read answered with a 200, or null. */
  report: UsageReport | null;
  /** True while a read is in flight. */
  loading: boolean;
  /** The words of a failed refresh over a report on screen, or "". */
  error: string;
  /** False once a read with no report on screen failed: no tab draws. */
  available: boolean;
  refresh: () => void;
}

/** The answers that take a report off the screen (§12.7: fail closed). */
const FAIL_CLOSED = new Set([401, 403, 404]);

export function useUsageReport(enabled: boolean): UsageReportState {
  const [report, setReport] = useState<UsageReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [available, setAvailable] = useState(true);
  const hasReport = useRef(false);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    try {
      const res = await fetch("/api/admin/usage/members", { cache: "no-store" });
      if (mine !== seq.current) return;
      const parsed = res.ok ? readUsageReport(await res.json().catch(() => null)) : null;
      if (parsed) {
        hasReport.current = true;
        setReport(parsed);
        setError("");
        setAvailable(true);
        return;
      }
      // A 404 (the flag went off), a 401 or a 403 (the right went away) takes
      // the report away, so the tab fails closed. So does a first read that
      // gave no report.
      if (FAIL_CLOSED.has(res.status) || !hasReport.current) {
        hasReport.current = false;
        setReport(null);
        setAvailable(false);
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
        setAvailable(false);
      }
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!enabled) return;
    // Wrapped, so the effect reaches no setState synchronously.
    const run = async () => {
      await load();
    };
    void run();
  }, [enabled, load]);

  return {
    report: enabled ? report : null,
    loading: enabled && loading,
    error: enabled ? error : "",
    available: enabled && available,
    refresh: () => void load(),
  };
}
