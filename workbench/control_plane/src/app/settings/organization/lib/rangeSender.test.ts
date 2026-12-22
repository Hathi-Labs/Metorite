// ORG-USAGE-2d fix round 2: a date that is still being typed shows no reason
// and sends no read, and a good range reads after the quiet time or on blur.
// The tests drive the tab's own steps (`editRange`, then `sender.edit`) with
// an injected scheduler and fetch, so they use no real timer.
//
// Mutations (R7), each run on 2026-12-22, then restored:
// (d) No year guard: `stillTyping` is true only for "". Red: 2 of 192,
//     "a year still being typed" and "the draft check of the inputs".
// (e) No delay: `sender.edit` sends at once. Red: 5 of 192, "a full date
//     reads once", "the month", "a calendar pick", "a value still being
//     typed cancels" and "Last 7 days applies at once".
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

/** The tab's steps for one input, with a reader over an injected fetch. */
function harness() {
  const urls: string[] = [];
  const fetchImpl = ((url: string) => {
    urls.push(url);
    return Promise.resolve({
      status: 200,
      ok: true,
      json: () => Promise.resolve(report("2026-12-17", "2026-12-23")),
    } as unknown as Response);
  }) as unknown as typeof fetch;
  const noop = () => {};
  const reader = createUsageReader(
    {
      setLoading: noop,
      setReport: noop,
      setShownRange: noop,
      setRangeError: noop,
      setError: noop,
      setClosed: noop,
    },
    fetchImpl,
  );
  const clock = fakeScheduler();
  const sender = createRangeSender(clock.schedule);
  const onRange = (range: UsageRange | null) => void reader.load(range);
  let inputs: UsageRange = { start: "2026-12-17", end: "2026-12-23" };
  const reasons: string[] = [];
  // The same steps as `onEdit` in UsageTab.tsx.
  const type = (field: "start" | "end", value: string) => {
    const edit = editRange(inputs, field, value, TODAY);
    inputs = edit.draft;
    reasons.push(checkDraft(inputs.start, inputs.end, TODAY).reason);
    sender.edit(edit.send, onRange);
  };
  return { urls, clock, sender, type, reasons, onRange };
}

describe("a date that is still being typed (fix round 2)", () => {
  it("a year still being typed shows no reason and sends no read", () => {
    const h = harness();
    // A keyboard types 2026 into the year of the start: 0002, 0020, 0202.
    for (const value of ["0002-12-17", "0020-12-17", "0202-12-17"]) h.type("start", value);
    h.clock.advance(RANGE_QUIET_MS * 4);
    expect(h.reasons).toEqual(["", "", ""]);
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
