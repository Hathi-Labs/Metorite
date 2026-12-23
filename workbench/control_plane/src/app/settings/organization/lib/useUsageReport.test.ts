// ORG-USAGE-2d fix round 1: the reads of the Usage tab, with an injected fetch.
//
// Mutations (R7), each run on 2026-12-22, then restored:
// (a) Refresh and Try again read the range of the report on screen
//     (`shownRange.current`) and not the wanted range. Red: 4 of 181, the
//     three tests of item 1 here, and the refresh fence in usageTable.test.ts.
// (c) No sequence check after `await res.json()` on the 200 path.
//     Red: 1 of 181, "a body of an older read that lands late draws nothing".
import { describe, expect, it } from "vitest";

import type { UsageRange, UsageReport } from "./usageTable";
import { createUsageReader, type UsageReaderSink } from "./useUsageReport";

const WEEK = { start: "2026-12-16", end: "2026-12-22" };
const NOV: UsageRange = { start: "2026-11-01", end: "2026-11-30" };

function report(start: string, end: string, days: number): UsageReport {
  return {
    window: { start, end, days, tz: "Asia/Kolkata" },
    rows: [],
    company: { members: 0, used: 0, questions: 0, credits: "0.0000" },
    rest: { credits: "0.0000" },
    ai: { available: true },
  };
}

const WEEK_REPORT = report(WEEK.start, WEEK.end, 7);
const NOV_REPORT = report(NOV.start, NOV.end, 30);

/** The state that the sink holds after each write, as the hook holds it. */
function recorder() {
  const state = {
    loading: false,
    report: null as UsageReport | null,
    range: null as UsageRange | null,
    rangeError: "",
    error: "",
    closed: false,
  };
  const sink: UsageReaderSink = {
    setLoading: (v) => (state.loading = v),
    setReport: (v) => (state.report = v),
    setShownRange: (v) => (state.range = v),
    setRangeError: (v) => (state.rangeError = v),
    setError: (v) => (state.error = v),
    setLinkRead: () => {},
    setServerToday: () => {},
    setClosed: (v) => (state.closed = v),
  };
  return { state, sink };
}

/** A promise with its resolve outside, so the test sets the order. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

/** A fake answer. Its body resolves when the test says so. */
function answer(status: number, body: Promise<unknown> | unknown): Response {
  return {
    status,
    ok: status >= 200 && status < 300,
    json: () => Promise.resolve(body),
  } as unknown as Response;
}

/** A fetch that answers from a queue of answers, and records each URL. */
function queuedFetch(answers: (Response | Promise<Response>)[]) {
  const urls: string[] = [];
  const fetchImpl = ((url: string) => {
    urls.push(url);
    const next = answers.shift();
    if (!next) throw new Error(`no answer queued for ${url}`);
    return Promise.resolve(next);
  }) as unknown as typeof fetch;
  return { urls, fetchImpl };
}

describe("Try again after a failed range read (fix round 1, item 1)", () => {
  it("reads the wanted range, so the heading, the table and the inputs agree", async () => {
    const { state, sink } = recorder();
    const { urls, fetchImpl } = queuedFetch([
      answer(200, WEEK_REPORT),
      answer(502, null),
      answer(200, NOV_REPORT),
    ]);
    const reader = createUsageReader(sink, fetchImpl);

    await reader.load(null);
    expect(state.report).toBe(WEEK_REPORT);

    // The admin picks 1 to 30 Nov, and the gateway answers 502.
    await reader.load(NOV);
    expect(state.report).toBe(WEEK_REPORT);
    expect(state.range).toBeNull();
    expect(state.error).toContain("busy or restarting");

    // Try again (mutation (a)): it reads 1 to 30 Nov, not the 7 days on screen.
    await reader.refresh();
    expect(urls[2]).toBe("/api/admin/usage/members?start=2026-11-01&end=2026-11-30");
    expect(state.report).toBe(NOV_REPORT);
    expect(state.range).toEqual(NOV);
    expect(state.error).toBe("");
  });

  it("a connection fault on a range also retries that range", async () => {
    const { state, sink } = recorder();
    let calls = 0;
    const urls: string[] = [];
    const fetchImpl = ((url: string) => {
      urls.push(url);
      calls += 1;
      if (calls === 2) return Promise.reject(new TypeError("network"));
      return Promise.resolve(answer(200, calls === 1 ? WEEK_REPORT : NOV_REPORT));
    }) as unknown as typeof fetch;
    const reader = createUsageReader(sink, fetchImpl);
    await reader.load(null);
    await reader.load(NOV);
    expect(state.error).toContain("The connection failed.");
    await reader.refresh();
    expect(urls[2]).toContain("start=2026-11-01&end=2026-11-30");
    expect(state.range).toEqual(NOV);
  });

  it("after Last 7 days, Try again reads the default", async () => {
    const { state, sink } = recorder();
    const { urls, fetchImpl } = queuedFetch([
      answer(200, NOV_REPORT),
      answer(502, null),
      answer(200, WEEK_REPORT),
    ]);
    const reader = createUsageReader(sink, fetchImpl);
    await reader.load(NOV);
    await reader.load(null);
    await reader.refresh();
    expect(urls[2]).toBe("/api/admin/usage/members");
    expect(state.range).toBeNull();
    expect(state.report).toBe(WEEK_REPORT);
  });
});

describe("an older read never draws over a newer one (fix round 1, item 3)", () => {
  it("a body of an older read that lands late draws nothing", async () => {
    const { state, sink } = recorder();
    const oldBody = deferred<unknown>();
    let parsing = false;
    const slow = {
      status: 200,
      ok: true,
      json: () => {
        parsing = true;
        return oldBody.promise;
      },
    } as unknown as Response;
    const { fetchImpl } = queuedFetch([slow, answer(200, NOV_REPORT)]);
    const reader = createUsageReader(sink, fetchImpl);

    // Read A (the default) gets its answer, and its body is still in flight.
    const first = reader.load(null);
    for (let i = 0; i < 10 && !parsing; i += 1) await Promise.resolve();
    expect(parsing).toBe(true);
    // Read B (1 to 30 Nov) starts and lands.
    await reader.load(NOV);
    expect(state.report).toBe(NOV_REPORT);

    // The body of A lands last (mutation (c)): B stays on screen.
    oldBody.resolve(WEEK_REPORT);
    await first;
    expect(state.report).toBe(NOV_REPORT);
    expect(state.range).toEqual(NOV);
    expect(state.loading).toBe(false);
  });

  it("an answer of an older read that lands late draws nothing", async () => {
    const { state, sink } = recorder();
    const oldAnswer = deferred<Response>();
    const { fetchImpl } = queuedFetch([oldAnswer.promise, answer(200, NOV_REPORT)]);
    const reader = createUsageReader(sink, fetchImpl);
    const first = reader.load(null);
    await reader.load(NOV);
    oldAnswer.resolve(answer(200, WEEK_REPORT));
    await first;
    expect(state.report).toBe(NOV_REPORT);
  });
});
