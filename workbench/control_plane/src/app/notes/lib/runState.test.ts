import { describe, expect, it } from "vitest";
import { canRetranscribe, failureWords, isBusy, isStalled } from "./runState";
import type { MeetingStatus, Recording, SummaryRun } from "./types";

const run = (o: Partial<SummaryRun>): SummaryRun => ({
  id: "r", kind: "transcribe", status: "running", stage: null, chunk_done: 0, chunk_total: 0,
  model: null, error: null, created_at: null, finished_at: null, stalled: false, ...o,
});
const audio = (byte_size = 10): Recording => ({
  id: "a", channel: "mic", mime: "audio/webm", duration_s: 1, byte_size, created_at: null,
});
const meeting = (status: MeetingStatus, runs: SummaryRun[], recordings = [audio()]) => ({
  status, runs, recordings,
});

describe("the runs of a meeting", () => {
  it("offers Re-transcribe on a failed meeting that has audio", () => {
    const m = meeting("failed", [run({ status: "failed", error: "x" })]);
    expect(isBusy(m)).toBe(false);
    expect(canRetranscribe(m, false)).toBe(true);
  });

  it("offers nothing without audio, or with an empty file", () => {
    expect(canRetranscribe(meeting("failed", [], []), false)).toBe(false);
    expect(canRetranscribe(meeting("failed", [], [audio(0)]), false)).toBe(false);
  });

  it("is busy while a job works, and offers no second run", () => {
    const m = meeting("processing", [run({})]);
    expect(isBusy(m)).toBe(true);
    expect(isStalled(m, true)).toBe(false);
    expect(canRetranscribe(m, true)).toBe(false);
  });

  it("is busy on a processing meeting whose run is not listed yet", () => {
    expect(isBusy(meeting("processing", []))).toBe(true);
  });

  it("stops the spinner of a run that a restart killed, and offers a new one", () => {
    const m = meeting("processing", [run({ stalled: true })]);
    const busy = isBusy(m, [run({ stalled: true })]);
    expect(busy).toBe(false);
    expect(isStalled(m, busy)).toBe(true);
    expect(canRetranscribe(m, busy)).toBe(true);
  });

  it("is busy again when a new run follows a dead one", () => {
    expect(isBusy(meeting("processing", [run({ status: "queued" }), run({ stalled: true })]))).toBe(true);
    expect(isBusy(meeting("processing", [run({ stalled: true })]), [run({})])).toBe(true);
  });

  it("offers nothing on a ready or a recording meeting", () => {
    for (const s of ["ready", "recording", "draft"] as const)
      expect(canRetranscribe(meeting(s, [run({ status: "done" })]), false)).toBe(false);
  });

  it("shows the words of the newest failure", () => {
    const m = meeting("failed", [
      run({ status: "failed", error: "Your organization is suspended or closed" }),
      run({ kind: "summary", status: "failed", error: "old notes error" }),
    ]);
    expect(failureWords(m)).toMatch(/suspended or closed/);
    expect(failureWords(meeting("failed", []))).toBeNull();
  });
});
