/** What the runs of a meeting mean for its page (task 6836).
 *
 *  The gateway names a run `stalled` when a restart killed its job: the row still
 *  reads "running", and nothing works on it. Such a run is not work in progress, and
 *  the member needs a way to start again. */
import type { MeetingDetail, MeetingStatus, SummaryRun } from "./types";

type RunBit = { status: string; stalled?: boolean };
type MeetingBit = { status: MeetingStatus; runs: SummaryRun[] } & Pick<MeetingDetail, "recordings">;

const active = (r: RunBit) => r.status === "queued" || r.status === "running";
const live = (r: RunBit) => active(r) && !r.stalled;

/** Busy reads the meeting's own runs too, not just the stream: a regenerate makes a
 *  queued run that the stream can miss. */
export function isBusy(meeting: MeetingBit | null, progressRuns: RunBit[] = []): boolean {
  if (progressRuns.some(live)) return true;
  if (!meeting) return false;
  if (meeting.runs.some(live)) return true;
  return meeting.status === "processing" && !meeting.runs.some((r) => active(r) && r.stalled);
}

/** The transcription stopped with the server, and no newer run replaced it. */
export function isStalled(meeting: MeetingBit | null, busy: boolean): boolean {
  return !!meeting && !busy && meeting.status === "processing";
}

/** The meeting has audio, and the last try gave no transcript. */
export function canRetranscribe(meeting: MeetingBit | null, busy: boolean): boolean {
  if (!meeting || busy || !meeting.recordings.some((r) => r.byte_size > 0)) return false;
  return meeting.status === "failed" || isStalled(meeting, busy);
}

/** The words of the newest failed run. The gateway sends the newest run first. */
export function failureWords(meeting: MeetingBit | null): string | null {
  return meeting?.runs.find((r) => r.status === "failed" && r.error)?.error ?? null;
}
