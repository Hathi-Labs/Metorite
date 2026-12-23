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
 *    reason goes in `rangeError`.
 * 4. **Refresh and Try again read the wanted range** (fix round 1). That is
 *    the range of the last read that the admin asked for, not the range of
 *    the report on screen. So after a failed read of 1 to 30 Nov, Try again
 *    reads 1 to 30 Nov, and the inputs, the heading, the table and Download
 *    come back to one range. A read that a newer read passed draws nothing,
 *    also when its body lands late.
 * 5. **The range of a link** (ORG-USAGE-4b). The first read takes the range
 *    of `?start=&end=`, and a new range in the query reads again. A query
 *    with no good range reads nothing over a report that was asked for. "Last
 *    7 days" leaves the URL alone, and the same query does not read it again.
 *    A 422 of a link with no report on screen reads the default 7 days under
 *    the reason, so the tab does not wait for ever. Try again after a failed
 *    first read of a link does the same. Each start of a read of a link
 *    gives a new `linkRead` number, which the page keys the tab on.
 * 6. **The server's today** is the end day of the last default report. A
 *    chosen range does not change it (`rangeToday`).
 *
 * A 401, a 403 or a 404 of either read takes the tab away (`afterRead`). Any
 * other fault keeps the tab, and it says what happened, with Try again (fix
 * round 2). Over a report on screen, the report stays under the error.
 */

import { useCallback, useEffect, useState } from "react";

import {
  afterRead,
  rangeRefusalText,
  readErrorText,
  readUsageReport,
  usageRangeFromSearch,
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
  /** A new number at each start of a read of a link. It keys the tab. */
  linkRead: number;
  /** The end day of the last default report, or "". */
  serverToday: string;
}

/** The setters that a read of the report writes. */
export interface UsageReaderSink {
  setLoading: (loading: boolean) => void;
  setReport: (report: UsageReport | null) => void;
  setShownRange: (range: UsageRange | null) => void;
  setRangeError: (text: string) => void;
  setError: (text: string) => void;
  setClosed: (closed: boolean) => void;
  setLinkRead: (count: number) => void;
  setServerToday: (day: string) => void;
}

export interface UsageReader {
  /** Read one range, or the default 7 days for null. */
  load: (want: UsageRange | null) => Promise<void>;
  /**
   * Refresh and Try again: read the wanted range again. With no report on
   * screen, a 422 reads the default, as the first read of a link does.
   */
  refresh: () => Promise<void>;
  /** A new range from the tab: an old 422 reason goes at once, then it reads. */
  setRange: (range: UsageRange | null) => Promise<void>;
  /**
   * The range of the link in the query, or null. It reads only when the range
   * changes, and only after the first read.
   */
  link: (range: UsageRange | null) => Promise<void>;
  /** The first read, once: the range of the link, else the default. */
  open: () => Promise<void>;
  /** True once a read of the report started. */
  asked: { current: boolean };
}

/**
 * The reads of the report, apart from React, so a test drives them with an
 * injected fetch. The hook makes one reader for each mount.
 */
export function createUsageReader(
  outer: UsageReaderSink,
  // Resolved at each call, so a fetch that a test stubs on the global still reaches it.
  fetch: typeof globalThis.fetch = (input, init) => globalThis.fetch(input, init),
): UsageReader {
  // The reader keeps the reason on screen, so the read of a link can see a 422.
  const refusal = { current: "" };
  const sink: UsageReaderSink = {
    ...outer,
    setRangeError: (text) => {
      refusal.current = text;
      outer.setRangeError(text);
    },
  };
  const seq = { current: 0 };
  const asked = { current: false };
  const hasReport = { current: false };
  // The range of the newest read, set before its fetch (fix round 1).
  const wanted: { current: UsageRange | null } = { current: null };
  const linked: { current: UsageRange | null } = { current: null };

  const load = async (want: UsageRange | null) => {
    const mine = ++seq.current;
    asked.current = true;
    wanted.current = want;
    sink.setLoading(true);
    try {
      const res = await fetch(usageReportUrl(want), { cache: "no-store" });
      if (mine !== seq.current) return;
      if (res.status === 422) {
        // A refused range keeps the last good table, with the reason.
        const body = await res.json().catch(() => null);
        if (mine === seq.current) sink.setRangeError(rangeRefusalText(body));
        return;
      }
      const body = res.ok ? await res.json().catch(() => null) : null;
      // A newer read started while this body was in flight, so it wins.
      if (mine !== seq.current) return;
      const parsed = res.ok ? readUsageReport(body) : null;
      const next = afterRead(res.status, parsed);
      if (next === "show" && parsed) {
        hasReport.current = true;
        sink.setReport(parsed);
        sink.setShownRange(want);
        // Only a default report ends on the server's today.
        if (want === null) sink.setServerToday(parsed.window.end);
        sink.setRangeError("");
        sink.setError("");
      } else if (next === "close") {
        // A 404 (the flag went off), a 401 or a 403 (the right went away)
        // takes the tab away, so it fails closed.
        hasReport.current = false;
        sink.setReport(null);
        sink.setClosed(true);
        sink.setError("");
      } else {
        // Any other fault keeps the tab, with words and Try again.
        sink.setError(readErrorText(res.status, hasReport.current));
      }
    } catch {
      if (mine !== seq.current) return;
      sink.setError(readErrorText(null, hasReport.current));
    } finally {
      if (mine === seq.current) sink.setLoading(false);
    }
  };

  const setRange = (next: UsageRange | null) => {
    sink.setRangeError("");
    return load(next);
  };

  // The read of a link. A link can name a range that the server refuses before
  // a table is on screen. Then the default 7 days read under the reason.
  const follow = async (want: UsageRange | null) => {
    const mine = seq.current + 1;
    await setRange(want);
    const reason = refusal.current;
    if (seq.current !== mine || !reason || hasReport.current || want === null) return;
    await load(null);
    // Only that read ran since, so no newer choice owns the reason.
    if (seq.current === mine + 1) sink.setRangeError(reason);
  };

  // A read of a link starts, so the tab drops the dates that the admin typed.
  const linkReads = { current: 0 };
  const startLinkRead = () => sink.setLinkRead(++linkReads.current);

  const link = async (next: UsageRange | null) => {
    const same = next?.start === linked.current?.start && next?.end === linked.current?.end;
    linked.current = next;
    if (same || !asked.current || next === null) return;
    startLinkRead();
    await follow(next);
  };

  const open = async () => {
    if (asked.current) return;
    if (linked.current) startLinkRead();
    await follow(linked.current);
  };

  // With no report on screen, the wanted range is the range of a link. A range
  // that the admin typed needs the inputs, and they draw with a report only.
  const refresh = () =>
    hasReport.current || wanted.current === null ? load(wanted.current) : follow(wanted.current);

  return { load, refresh, setRange, link, open, asked };
}

/**
 * @param enabled the viewer holds `admin:audit:read`.
 * @param open the Usage tab is the open tab. The report reads only then.
 * @param search the query of the page, which can name a range (ORG-USAGE-4b).
 */
export function useUsageReport(enabled: boolean, open: boolean, search: string): UsageReportState {
  const [checked, setChecked] = useState<boolean | null>(null);
  const [closed, setClosed] = useState(false);
  const [report, setReport] = useState<UsageReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [range, setShownRange] = useState<UsageRange | null>(null);
  const [rangeError, setRangeError] = useState("");
  const [linkRead, setLinkRead] = useState(0);
  const [serverToday, setServerToday] = useState("");
  // The setters of useState do not change, so one reader serves the mount.
  const [reader] = useState(() =>
    createUsageReader({
      setLoading,
      setReport,
      setShownRange,
      setRangeError,
      setError,
      setClosed,
      setLinkRead,
      setServerToday,
    }),
  );

  const check = useCallback(async () => {
    try {
      const res = await fetch("/api/admin/usage/status", { cache: "no-store" });
      setChecked(res.ok);
    } catch {
      setChecked(false);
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

  // The range of the link. This effect stays above the first read, which uses it.
  useEffect(() => {
    const run = async () => {
      await reader.link(usageRangeFromSearch(search));
    };
    void run();
  }, [search, reader]);

  const { asked } = reader;

  // The report, the first time the tab opens after a 200 of the check.
  useEffect(() => {
    if (!enabled || !open || checked !== true || asked.current) return;
    const run = async () => {
      await reader.open();
    };
    void run();
  }, [enabled, open, checked, reader, asked]);

  const shown = enabled && checked === true && !closed;
  return {
    shown,
    pending: enabled && checked === null,
    report: shown ? report : null,
    loading: shown && loading,
    error: shown ? error : "",
    refresh: () => void reader.refresh(),
    range: shown ? range : null,
    rangeError: shown ? rangeError : "",
    setRange: (next) => void reader.setRange(next),
    linkRead,
    serverToday,
  };
}
