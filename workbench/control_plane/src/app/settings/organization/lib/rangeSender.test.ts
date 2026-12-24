// ORG-USAGE-2d fix rounds 2 and 3: a date that is still being typed shows no
// reason and sends no read. A good range reads after the quiet time or on
// blur, and the reason of a bad range waits for the same quiet time or blur.
// The tests drive the tab's own steps (`editRange`, then `sender.edit`) with
// an injected scheduler and fetch, so they use no real timer.
//
// Mutations (R7), each run on 2026-12-22, then restored:
// (d) No year guard: `stillTyping` is true only for "". Red: 2 of 192,
//     "a year still being typed" and "the draft check of the inputs".
// (e) No delay: `sender.edit` sends at once. Red: 5 of 192, "a full date
//     reads once", "the month", "a calendar pick", "a value still being
//     typed cancels" and "Last 7 days applies at once".
//
// Fix round 3: the reason of the client check waits for the quiet time, a
// blur or Download. Mutations, run on 2026-12-22, then restored:
// (f) A bad value shows its reason at once, at the key. Red: 2 of 199,
//     "typing 12/20/2026 in the end field" and "a truly invalid end shows
//     its reason after the quiet time".
// (g) The blur uses `checkDraft` and not the strict check. Red: 1 of 199,
//     "a cleared field shows its reason on blur".
// (h) `reader.setRange` keeps the old 422. Red: 1 of 199, "an old server 422
//     clears when a new valid range is sent".
import { describe, expect, it } from "vitest";

import { RANGE_QUIET_MS, createRangeSender, type Schedule } from "./rangeSender";
import { checkDraft, editRange, stillTyping, type UsageRange, type UsageReport } from "./usageTable";
import { createUsageReader } from "./useUsageReport";

const TODAY = "2026-12-23";

function report(start: string, end: string): UsageReport {
  return {
    window: { start, end, days: 7, tz: "Asia/Kolkata" },
    rows: [],
    company: { members: 0, used: 0, questions: 0, credits: "0.0000" },
    rest: { credits: "0.0000" },
    ai: { available: true },
  };
}

/** A clock that moves only when the test says so. */
function fakeScheduler() {
  let now = 0;
  let tasks: { at: number; fn: () => void; live: boolean }[] = [];
  const schedule: Schedule = (fn, ms) => {
    const task = { at: now + ms, fn, live: true };
    tasks.push(task);
    return () => {
      task.live = false;
    };
  };
  const advance = (ms: number) => {
    now += ms;
    const due = tasks.filter((t) => t.live && t.at <= now);
    tasks = tasks.filter((t) => !due.includes(t));
    for (const t of due) {
      t.live = false;
      t.fn();
    }
  };
  return { schedule, advance };
}

/**
 * The tab's steps for the inputs, with a reader over an injected fetch.
 * *statuses* gives the status of each read in turn, then 200.
 */
function harness(statuses: number[] = []) {
  const urls: string[] = [];
  const fetchImpl = ((url: string) => {
    urls.push(url);
    const status = statuses.shift() ?? 200;
    const body = status === 422 ? { detail: "a range is at most 365 days" } : report("2026-12-17", "2026-12-23");
    return Promise.resolve({
      status,
      ok: status === 200,
      json: () => Promise.resolve(body),
    } as unknown as Response);
  }) as unknown as typeof fetch;
  const noop = () => {};
  const server = { rangeError: "" };
  const reader = createUsageReader(
    {
      setLoading: noop,
      setReport: noop,
      setShownRange: noop,
      setRangeError: (text) => (server.rangeError = text),
      setError: noop,
      setLinkRead: () => {},
      setServerToday: () => {},
      setClosed: noop,
    },
    fetchImpl,
  );
  const clock = fakeScheduler();
  // The reason on screen, as `shownReason` in UsageTab.tsx holds it.
  const screen = { reason: "" };
  const sender = createRangeSender((reason) => (screen.reason = reason), clock.schedule);
  // The same path as `usage.setRange` in the hook.
  const onRange = (range: UsageRange | null) => void reader.setRange(range);
  let inputs: UsageRange = { start: "2026-12-17", end: "2026-12-23" };
  const reasons: string[] = [];
  // The same steps as `onEdit` in UsageTab.tsx. Each step records the reason
  // on screen after the key.
  const type = (field: "start" | "end", value: string) => {
    const edit = editRange(inputs, field, value, TODAY);
    inputs = edit.draft;
    sender.edit(edit.draft, TODAY, onRange);
    reasons.push(screen.reason);
  };
  return { urls, clock, sender, type, reasons, onRange, screen, server };
}

describe("a date that is still being typed (fix round 2)", () => {
  it("a year still being typed shows no reason and sends no read", () => {
    const h = harness();
    // A keyboard types 2026 into the year of the start: 0002, 0020, 0202.
    for (const value of ["0002-12-17", "0020-12-17", "0202-12-17"]) h.type("start", value);
    expect(h.reasons).toEqual(["", "", ""]);
    // The quiet time keeps the year guard: still no reason.
    h.clock.advance(RANGE_QUIET_MS * 4);
    expect(h.screen.reason).toBe("");
    expect(h.urls).toEqual([]);
  });

  it("the draft check of the inputs keeps quiet, and a full year still meets the rules", () => {
    expect(stillTyping("")).toBe(true);
    expect(stillTyping("0002-12-17")).toBe(true);
    expect(stillTyping("0999-01-01")).toBe(true);
    expect(stillTyping("1999-12-31")).toBe(false);
    expect(stillTyping("2026-12-17")).toBe(false);
    expect(checkDraft("0202-12-17", "2026-12-23", TODAY)).toEqual({ range: null, reason: "" });
    expect(checkDraft("", "2026-12-23", TODAY)).toEqual({ range: null, reason: "" });
    // The rules of the gateway still bind a full date.
    expect(checkDraft("1999-12-31", "2026-12-23", TODAY).reason).toBe(
      "The start day is before 1 Jan 2000. Choose a later start day.",
    );
    expect(checkDraft("2026-12-10", "2026-12-09", TODAY).reason).toContain("before the start day");
  });

  it("a full date reads once, after the quiet time", () => {
    const h = harness();
    for (const value of ["0002-12-17", "0020-12-17", "0202-12-17", "2026-12-17"]) {
      h.type("start", value);
    }
    h.type("start", "2026-12-01");
    h.clock.advance(RANGE_QUIET_MS - 1);
    expect(h.urls).toEqual([]);
    h.clock.advance(1);
    expect(h.urls).toEqual(["/api/admin/usage/members?start=2026-12-01&end=2026-12-23"]);
  });

  it("the month: a half-typed month sends no read of its own", () => {
    const h = harness();
    // 1, then 2, in the month of the start: 2026-01-17 is a real day on the way.
    h.type("start", "2026-01-17");
    h.clock.advance(RANGE_QUIET_MS / 2);
    h.type("start", "2026-12-17");
    h.clock.advance(RANGE_QUIET_MS);
    expect(h.urls).toEqual(["/api/admin/usage/members?start=2026-12-17&end=2026-12-23"]);
  });

  it("a calendar pick reads after the same short delay", () => {
    const h = harness();
    h.type("end", "2026-12-20");
    expect(h.urls).toEqual([]);
    h.clock.advance(RANGE_QUIET_MS);
    expect(h.urls).toEqual(["/api/admin/usage/members?start=2026-12-17&end=2026-12-20"]);
  });

  it("a blur reads the range that waits at once, and only once", () => {
    const h = harness();
    h.type("start", "2026-12-01");
    h.sender.flush();
    expect(h.urls).toHaveLength(1);
    h.clock.advance(RANGE_QUIET_MS * 2);
    h.sender.flush();
    expect(h.urls).toHaveLength(1);
  });

  it("a value still being typed cancels the read that waits", () => {
    const h = harness();
    h.type("start", "2026-12-01");
    h.type("start", "0002-12-01");
    h.clock.advance(RANGE_QUIET_MS * 2);
    expect(h.urls).toEqual([]);
  });

  it("Last 7 days applies at once, and drops the read that waits", () => {
    const h = harness();
    h.type("start", "2026-12-01");
    // The same steps as `onReset` in UsageTab.tsx.
    h.sender.cancel();
    h.onRange(null);
    h.clock.advance(RANGE_QUIET_MS * 2);
    expect(h.urls).toEqual(["/api/admin/usage/members"]);
  });

  it("the version goes up at each edit and each cancel, so an old download answer is dropped", () => {
    const h = harness();
    const asked = h.sender.version();
    h.type("start", "2026-12-01");
    expect(h.sender.version()).not.toBe(asked);
    const before = h.sender.version();
    h.sender.flush();
    expect(h.sender.version()).toBe(before);
    h.sender.cancel();
    expect(h.sender.version()).not.toBe(before);
  });
});

describe("the reason of the client check waits too (fix round 3)", () => {
  const BEFORE = "The end day is before the start day. Choose an end day on or after the start day.";

  it("typing 12/20/2026 in the end field shows no reason at any step, and reads once", () => {
    const h = harness();
    // The keys that the verifier typed, each in less than the quiet time.
    for (const value of ["2026-01-23", "2026-12-23", "2026-12-02", "2026-12-20"]) {
      h.type("end", value);
      h.clock.advance(RANGE_QUIET_MS / 5);
    }
    expect(h.reasons).toEqual(["", "", "", ""]);
    expect(h.urls).toEqual([]);
    h.clock.advance(RANGE_QUIET_MS);
    expect(h.screen.reason).toBe("");
    expect(h.urls).toEqual(["/api/admin/usage/members?start=2026-12-17&end=2026-12-20"]);
  });

  it("a truly invalid end shows its reason after the quiet time", () => {
    const h = harness();
    h.type("end", "2026-12-02");
    expect(h.screen.reason).toBe("");
    h.clock.advance(RANGE_QUIET_MS - 1);
    expect(h.screen.reason).toBe("");
    h.clock.advance(1);
    expect(h.screen.reason).toBe(BEFORE);
    expect(h.urls).toEqual([]);
  });

  it("a truly invalid end shows its reason at once on blur", () => {
    const h = harness();
    h.type("end", "2026-12-02");
    h.sender.flush();
    expect(h.screen.reason).toBe(BEFORE);
    // The timer that waited is gone, so nothing more happens.
    h.clock.advance(RANGE_QUIET_MS * 2);
    expect(h.urls).toEqual([]);
  });

  it("a shown reason stays through bad keys, and a good value clears it at once", () => {
    const h = harness();
    h.type("end", "2026-12-02");
    h.clock.advance(RANGE_QUIET_MS);
    expect(h.screen.reason).toBe(BEFORE);
    // A second bad value: no flicker, the reason stays.
    h.type("end", "2026-12-03");
    expect(h.screen.reason).toBe(BEFORE);
    // A good value: the reason goes at once, before the read.
    h.type("end", "2026-12-20");
    expect(h.screen.reason).toBe("");
    expect(h.urls).toEqual([]);
  });

  it("a cleared field shows its reason on blur (mutation g)", () => {
    const h = harness();
    h.type("start", "");
    h.clock.advance(RANGE_QUIET_MS * 2);
    // Quiet time: an empty input is still being typed.
    expect(h.screen.reason).toBe("");
    h.sender.flush();
    expect(h.screen.reason).toBe("Choose a start day and an end day.");
  });

  it("Last 7 days clears a shown reason at once", () => {
    const h = harness();
    h.type("end", "2026-12-02");
    h.sender.flush();
    expect(h.screen.reason).toBe(BEFORE);
    h.sender.cancel();
    h.onRange(null);
    expect(h.screen.reason).toBe("");
  });

  it("an old server 422 clears when a new valid range is sent (mutation h)", async () => {
    const h = harness([422]);
    h.type("start", "2026-12-01");
    h.sender.flush();
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
    expect(h.server.rangeError).toBe(
      "The server refused this range: a range is at most 365 days. Choose two other days.",
    );
    // A new valid range goes out: the old 422 goes at once, before its answer.
    h.type("start", "2026-12-10");
    h.clock.advance(RANGE_QUIET_MS);
    expect(h.urls).toHaveLength(2);
    expect(h.server.rangeError).toBe("");
  });
});
