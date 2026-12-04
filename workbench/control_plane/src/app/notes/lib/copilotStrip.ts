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

/**
 * Whether the run of this ring stopped (task 5075). The ring can still hold
 * suggestions of an earlier run, so only the LAST status says. A new start
 * drops the old stop, and then a later status takes its place.
 */
export function ringStopped(
  events: ReadonlyArray<Pick<CopilotEvent, "kind" | "refs">>,
): boolean {
  for (let i = events.length - 1; i >= 0; i--) {
    if (events[i].kind === "status") return isStopEvent(events[i]);
  }
  return false;
}

/** The classes of the strip frame: on, off, or stopped with the switch on. */
export function stripFrame(on: boolean, stopped: boolean): string {
  if (!on) return "border-border bg-card";
  if (stopped) return "border-warning/40 bg-warning/[0.06]";
  return "border-primary/35 bg-primary/[0.06]";
}

/**
 * The identity of one copilot event (task 5132). The stream replays its ring
 * on every reconnect, so a surface that counts or lists events dedupes by
 * this key. The recording strip and the live console share it.
 */
export function eventKey(e: Pick<CopilotEvent, "ts" | "kind" | "text">): string {
  return `${e.ts ?? ""}|${e.kind}|${e.text}`;
}

/** Whether this event is new to `seen`. It records the event as seen. */
export function takeNew(
  seen: Set<string>,
  e: Pick<CopilotEvent, "ts" | "kind" | "text">,
): boolean {
  const key = eventKey(e);
  if (seen.has(key)) return false;
  seen.add(key);
  return true;
}
