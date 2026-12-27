import { describe, expect, it } from "vitest";
import { canRetranscribe, failureCard, isBusy, isStalled, isWritingNotes } from "./runState";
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

const stream = (runs: SummaryRun[], notes_due = false) => ({ runs, notes_due });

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
    const busy = isBusy(m, stream([run({ stalled: true })]));
    expect(busy).toBe(false);
    expect(isStalled(m, busy)).toBe(true);
    expect(canRetranscribe(m, busy)).toBe(true);
  });

  it("is busy again when a new run follows a dead one", () => {
    expect(isBusy(meeting("processing", [run({ status: "queued" }), run({ stalled: true })]))).toBe(true);
    expect(isBusy(meeting("processing", [run({ stalled: true })]), stream([run({})]))).toBe(true);
  });

  it("offers nothing on a ready or a recording meeting", () => {
    for (const s of ["ready", "recording", "draft"] as const)
      expect(canRetranscribe(meeting(s, [run({ status: "done" })]), false)).toBe(false);
  });

  it("stays busy between a transcription and its notes", () => {
    const m = meeting("ready", [run({ status: "done" })]);
    expect(isBusy(m)).toBe(false);
    expect(isBusy({ ...m, notes_due: true })).toBe(true);
    expect(isBusy(m, stream([run({ status: "done" })], true))).toBe(true);
  });

  it("offers no paid second run when a late notetaker failed a good meeting", () => {
    expect(canRetranscribe(meeting("failed", [run({ status: "done" })]), false)).toBe(false);
  });

  it("shows the words of the last transcription, and of no other run", () => {
    const old = run({ kind: "summary", status: "failed", error: "old notes error" });
    const closed = run({ status: "failed", error: "Your organization is suspended or closed" });
    expect(failureCard(meeting("failed", [closed, old]), false)).toEqual({
      title: "Transcription failed", words: "Your organization is suspended or closed",
    });
    expect(failureCard(meeting("failed", [old, run({ status: "done" })]), false, "bot left")).toEqual({
      title: "Recording failed", words: "bot left",
    });
  });

  it("never shows an empty card, and names a stopped run", () => {
    const timeout = meeting("failed", [run({ status: "failed", error: "" })]);
    expect(failureCard(timeout, false)).toEqual({
      title: "Transcription failed", words: "No error detail recorded.",
    });
    const dead = meeting("processing", [run({ stalled: true })]);
    expect(failureCard(dead, true).title).toBe("Transcription stopped");
  });

  it("says that it writes notes, also when the stream is closed", () => {
    const notes = run({ kind: "summary" });
    expect(isWritingNotes(meeting("ready", [notes, run({ status: "done" })]))).toBe(true);
    expect(isWritingNotes(null, stream([notes]))).toBe(true);
    expect(isWritingNotes({ ...meeting("ready", []), notes_due: true })).toBe(true);
    expect(isWritingNotes(meeting("processing", [run({})]))).toBe(false);
  });
});
