/** What the runs of a meeting mean for its page (task 6836).
 *
 *  The gateway names a run `stalled` when a restart killed its job: the row still
 *  reads "running", and nothing works on it. Such a run is not work in progress, and
 *  the member needs a way to start again. `notes_due` is the opposite case: no run is
 *  active, and the notes of a finished transcription start in a moment.
 *
 *  The gateway sends the newest run first. */
import type { MeetingDetail, MeetingEvent, MeetingStatus, SummaryRun } from "./types";

type MeetingBit = { status: MeetingStatus; runs: SummaryRun[]; notes_due?: boolean } & Pick<
  MeetingDetail,
  "recordings"
>;
type Stream = Pick<MeetingEvent, "runs" | "notes_due">;

const active = (r: { status: string }) => r.status === "queued" || r.status === "running";
const live = (r: { status: string; stalled?: boolean }) => active(r) && !r.stalled;
const lastTranscribe = (m: MeetingBit) => m.runs.find((r) => r.kind === "transcribe");

/** Busy reads the meeting's own runs too, not just the stream: a regenerate makes a
 *  queued run that the stream can miss. */
export function isBusy(meeting: MeetingBit | null, stream: Stream | null = null): boolean {
  if (stream?.notes_due || stream?.runs.some(live)) return true;
  if (!meeting) return false;
  if (meeting.notes_due || meeting.runs.some(live)) return true;
  return meeting.status === "processing" && !meeting.runs.some((r) => active(r) && r.stalled);
}

/** The transcription stopped with the server, and no newer run replaced it. */
export function isStalled(meeting: MeetingBit | null, busy: boolean): boolean {
  return !!meeting && !busy && meeting.status === "processing";
}

/** The meeting has audio, and the last try gave no transcript. A notetaker that fails
 *  after a good transcription also makes the meeting "failed", and a new run would
 *  then pay for a transcript that is there. */
export function canRetranscribe(meeting: MeetingBit | null, busy: boolean): boolean {
  if (!meeting || busy || !meeting.recordings.some((r) => r.byte_size > 0)) return false;
  if (isStalled(meeting, busy)) return true;
  return meeting.status === "failed" && lastTranscribe(meeting)?.status !== "done";
}

/** The title and the words of the card of a failed or stopped meeting. `other` is the
 *  error of the notetaker. A vendor timeout can leave an empty error text. */
export function failureCard(
  meeting: MeetingBit | null,
  stalled: boolean,
  other?: string | null,
): { title: string; words: string } {
  if (stalled)
    return {
      title: "Transcription stopped",
      words: "The server restarted during the transcription. The recording is saved.",
    };
  const run = meeting ? lastTranscribe(meeting) : undefined;
  const failed = !!run && run.status !== "done";
  return {
    title: failed ? "Transcription failed" : "Recording failed",
    words: (failed && run.error) || other || "No error detail recorded.",
  };
}

/** Whether the work in progress is the notes and not the transcript. The stream can be
 *  closed, so the meeting's own runs count too. */
export function isWritingNotes(meeting: MeetingBit | null, stream: Stream | null = null): boolean {
  if (stream?.notes_due || meeting?.notes_due) return true;
  return (stream?.runs.find(live) ?? meeting?.runs.find(live))?.kind === "summary";
}
