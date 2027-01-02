/**
 * The pause of the nudges (WS-59 NDG-6, `proactive_reach.md` §19.4).
 *
 * A member pauses the messages that the product sends first, for 30 minutes,
 * 1 hour, 2 hours or until 09:00 tomorrow. The menu hangs from the chat
 * header, the chat's "…" control on a phone, and the Chat row of the sidebar.
 * The chat tool `pause_nudges` sends the same route.
 *
 * The server computes the end and holds the cap of its length. This file sends
 * only the name of a length, and it shows the end in the zone of the member,
 * as the server wrote it. It draws nothing: `NudgePause.tsx` draws.
 *
 * Fence (R7): `pauseRules.test.ts`.
 */

import { put } from "@/lib/dataCache";

/** The route. The path is the key of the read cache too. */
export const PAUSE_PATH = "/api/me/reach/pause";

export type PauseLength = "30m" | "1h" | "2h" | "tomorrow";

export interface NudgePause {
  /** False while `REACH_PAUSE_ORGS` does not name the org. Then no control shows. */
  available: boolean;
  /** An ISO time with the offset of the member's own zone, or null. */
  paused_until: string | null;
}

/** The lengths, in the order of the menu. */
export const PAUSE_LENGTHS: readonly { length: PauseLength; label: string }[] = [
  { length: "30m", label: "For 30 minutes" },
  { length: "1h", label: "For 1 hour" },
  { length: "2h", label: "For 2 hours" },
  { length: "tomorrow", label: "Until 09:00 tomorrow" },
];

export const PAUSE_HEADING = "Pause nudges";
export const RESUME_LABEL = "Resume nudges";
export const PAUSE_FAILED = "The pause was not saved. Try again.";

/** The body of the route, or null for a shape that is not ours. */
export function asPause(body: unknown): NudgePause | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Partial<NudgePause>;
  if (typeof b.available !== "boolean") return null;
  const end = typeof b.paused_until === "string" && !Number.isNaN(Date.parse(b.paused_until))
    ? b.paused_until : null;
  return { available: b.available, paused_until: end };
}

/** The end of the pause that runs at `now`, or null. */
export function runningUntil(pause: NudgePause | undefined, now: number): string | null {
  const end = pause?.available ? pause.paused_until : null;
  return end && Date.parse(end) > now ? end : null;
}

/** Minutes east of UTC in an ISO time, 0 for "Z". */
function offsetMinutes(iso: string): number {
  const m = /([+-])(\d{2}):(\d{2})$/.exec(iso);
  return m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : 0;
}

/** "15:30", or "09:00 tomorrow" when the pause ends on a later day of the member. */
export function untilWords(iso: string, now: number): string {
  const today = new Date(now + offsetMinutes(iso) * 60_000).toISOString().slice(0, 10);
  const clock = iso.slice(11, 16);
  return iso.slice(0, 10) === today ? clock : `${clock} tomorrow`;
}

/**
 * How long until the words change: the end of the pause, or the midnight of the
 * member before it. After midnight, "09:00 tomorrow" is "09:00".
 */
export function nextChange(iso: string, now: number): number {
  const shift = offsetMinutes(iso) * 60_000;
  const day = 24 * 60 * 60_000;
  const midnight = (Math.floor((now + shift) / day) + 1) * day - shift;
  return Math.max(0, Math.min(Date.parse(iso), midnight) - now);
}

/** Read the pause. A failure throws, so the cache keeps the last answer. */
export async function fetchPause(): Promise<NudgePause> {
  const res = await fetch(PAUSE_PATH, { cache: "no-store" });
  const got = res.ok ? asPause(await res.json()) : null;
  if (!got) throw new Error("pause unavailable");
  return got;
}

/** Pause for a length, or resume with null. True when the server saved it. */
export async function savePause(length: PauseLength | null): Promise<boolean> {
  try {
    const res = await fetch(PAUSE_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ length }),
    });
    const got = res.ok ? asPause(await res.json()) : null;
    if (!got) return false;
    put(PAUSE_PATH, got);
    return true;
  } catch {
    return false;
  }
}
