/** WB-46b-2: the idle end of a conversation shows as words, not as a code. */
import { describe, expect, it } from "vitest";

import { didNotRun, runErrorText, safeStep, safeTestWords, shownStatus, withNoData } from "./RunConsole";

describe("the error of a run", () => {
  it("maps the idle end to words, and keeps each other error", () => {
    expect(runErrorText("timed_out")).toBe("Timed out");
    expect(runErrorText("node x failed")).toBe("node x failed");
    expect(runErrorText(null)).toBe("");
    expect(runErrorText(undefined)).toBe("");
  });
});

/** FO-61a (workflows_app.md §16.5): what a safe test shows. */
describe("a safe test in the console", () => {
  it("names a step that did not run, and no other step", () => {
    expect(didNotRun({ test_stub: true, approved: true })).toBe(true);
    for (const output of [{ test_stub: "true" }, { approved: true }, "test_stub", null, undefined, 1]) {
      expect(didNotRun(output)).toBe(false);
    }
  });

  it("never shows such a step as done", () => {
    expect(shownStatus({ status: "ok", output: { test_stub: true } }, true)).toBe("skipped");
    expect(shownStatus({ status: "ok", output: { result: 1 } }, true)).toBe("ok");
    expect(shownStatus({ status: "error" }, true)).toBe("error");
    expect(shownStatus(undefined, true)).toBeUndefined();
    // A real run can hold the same key in its own data.
    expect(shownStatus({ status: "ok", output: { test_stub: true } }, false)).toBe("ok");
  });

  /** FO-61b. Mutation: read `test_stub` before the mark of the sample data. */
  it("tells sample data from no data by the mark beside the output", () => {
    for (const output of [{ result: "x" }, { test_stub: true }, null, 0, false, ""]) {
      expect(safeStep({ output, sample_data: true }, true)).toBe("sample");
      expect(shownStatus({ status: "ok", output, sample_data: true }, true)).toBe("skipped");
    }
    // The key in the member's own data is no mark, and a real run has none.
    expect(safeStep({ output: { sample_data: true } }, true)).toBe("ran");
    expect(safeStep({ output: null, sample_data: true }, false)).toBe("ran");
    expect(safeStep({ output: { test_stub: true } }, true)).toBe("no data");
  });

  it("says that nothing was sent only at the end of the run", () => {
    expect(safeTestWords("succeeded")).toBe("Safe test done. Nothing was sent.");
    expect(safeTestWords("failed")).toBe("Safe test stopped. Nothing was sent.");
    expect(safeTestWords("running")).toBe("safe test running");
  });

  it("adds the steps that gave no data, and keeps the order of the events", () => {
    const live = [
      { event: "node" as const, node_id: "z", status: "ok" },
      { event: "node" as const, node_id: "check", status: "ok" },
      { event: "run" as const, status: "succeeded" },
    ];
    const events = withNoData(live, {
      id: "r1", version: 0, trigger_kind: "manual", run_mode: "safe", status: "succeeded",
      error: null, started_by: "a@b.test", started_at: null, finished_at: null,
      workflow_id: "w1", workflow_name: "Booking", trigger_payload: {}, output: null,
      node_results: { check: { status: "ok", no_data_from: ["agent"] } },
    });
    expect(events).toEqual([live[0], { ...live[1], no_data_from: ["agent"] }, live[2]]);
  });
});
