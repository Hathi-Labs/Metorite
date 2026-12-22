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
 * 3. **The range** (ORG-USAGE-2d). The first read sends no dates, so it reads
 *    the default 7 days. `setRange` reads a chosen range with both dates, or
 *    the default again for null. A 422 keeps the report on screen, and its
 *    reason goes in `rangeError`. Refresh reads the range of the report on
 *    screen.
 *
 * A 401, a 403 or a 404 of either read takes the tab away (`afterRead`). Any
 * other fault keeps the tab, and it says what happened, with Try again (fix
 * round 2). Over a report on screen, the report stays under the error.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  afterRead,
  rangeRefusalText,
  readErrorText,
  readUsageReport,
  usageReportUrl,
  type UsageRange,
  type UsageReport,
} from "./usageTable";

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
  /** The range of the report on screen, or null for the default 7 days. */
  range: UsageRange | null;
  /** The reason of a range that the server refused (422), or "". */
  rangeError: string;
  /** Read a chosen range, or the default 7 days for null. */
  setRange: (range: UsageRange | null) => void;
}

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
  const [range, setShownRange] = useState<UsageRange | null>(null);
  const [rangeError, setRangeError] = useState("");
  const shownRange = useRef<UsageRange | null>(null);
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

  const load = useCallback(async (want: UsageRange | null) => {
    const mine = ++seq.current;
    asked.current = true;
    setLoading(true);
    try {
      const res = await fetch(usageReportUrl(want), { cache: "no-store" });
      if (mine !== seq.current) return;
      if (res.status === 422) {
        // A refused range keeps the last good table, with the reason.
        const body = await res.json().catch(() => null);
        if (mine === seq.current) setRangeError(rangeRefusalText(body));
        return;
      }
      const parsed = res.ok ? readUsageReport(await res.json().catch(() => null)) : null;
      const next = afterRead(res.status, parsed);
      if (next === "show" && parsed) {
        hasReport.current = true;
        shownRange.current = want;
        setReport(parsed);
        setShownRange(want);
        setRangeError("");
        setError("");
      } else if (next === "close") {
        // A 404 (the flag went off), a 401 or a 403 (the right went away)
        // takes the tab away, so it fails closed.
        hasReport.current = false;
        setReport(null);
        setClosed(true);
        setError("");
      } else {
        // Any other fault keeps the tab, with words and Try again.
        setError(readErrorText(res.status, hasReport.current));
      }
    } catch {
      if (mine !== seq.current) return;
      setError(readErrorText(null, hasReport.current));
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
      await load(null);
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
    refresh: () => void load(shownRange.current),
    range: shown ? range : null,
    rangeError: shown ? rangeError : "",
    setRange: (next) => {
      setRangeError("");
      void load(next);
    },
  };
}
