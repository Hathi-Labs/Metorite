/**
 * The status line of the copilot strip on the recording screen (task 5060).
 *
 * When the copilot cannot read the data of its meeting at the start, the
 * gateway stops the run. It posts one `status` event with `refs.stopped`.
 * The switch of the meeting stays on, so the strip must not say "Listening".
 */
import type { CopilotEvent } from "./types";

/** Whether this event says that the run stopped at its start reads. */
export function isStopEvent(
  e: Pick<CopilotEvent, "kind" | "refs"> | null | undefined,
): boolean {
  return e?.kind === "status" && e.refs?.stopped === true;
}

/** The one muted line under "Meeting copilot". */
export function stripLine(on: boolean, stopped: boolean, count: number): string {
  if (!on) return "Off for this meeting.";
  if (stopped) return "Stopped. It could not start. Turn it off and on to try again.";
  if (count > 0) return `Listening · ${count} suggestion${count === 1 ? "" : "s"} so far`;
  return "Listening — it stays quiet unless it has something specific.";
}
