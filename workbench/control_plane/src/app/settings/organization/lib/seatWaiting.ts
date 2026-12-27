/**
 * The members who wait for a seat (SGN-7, task 6620, `signin_and_joining.md`
 * §3.2). The gateway answers `GET /api/admin/members/waiting` from its own
 * tables, so each admin reads it, also when the Console seat plane refuses them.
 *
 * Fence: `seatWaiting.test.tsx`.
 */
/** Each person who waits: the address in lower case, and the ISO time of the first refusal. */
export type SeatWaiting = { count: number; since: ReadonlyMap<string, string> };

/** Nobody waits, the flag is off, or the first read did not answer. */
export const NOBODY_WAITS: SeatWaiting = { count: 0, since: new Map() };

export const WAITING_URL = "/api/admin/members/waiting";

/** The longest time that the seat rows wait for the first waiting read. */
export const WAITING_HOLD_MS = 2000;

/** The mark of a person who waits, on their row of the Seat assignments tab. */
export const WAITS_LABEL = "Waits for a seat";

/** The answer of the route, or null for a shape that this build cannot read. */
export function readWaiting(payload: unknown): SeatWaiting | null {
  const people = (payload as { people?: unknown } | null)?.people;
  if (!Array.isArray(people)) return null;
  const since = new Map<string, string>();
  for (const p of people as ({ email?: unknown; waiting_since?: unknown } | null)[]) {
    if (typeof p?.email !== "string" || !p.email) continue;
    since.set(p.email.toLowerCase(), typeof p.waiting_since === "string" ? p.waiting_since : "");
  }
  return { count: since.size, since };
}

/**
 * One read. Null when it failed, and the page then keeps the last answer that it
 * has. It must never take the roster down, so it never throws.
 */
export async function fetchWaiting(): Promise<SeatWaiting | null> {
  try {
    const res = await fetch(WAITING_URL, { cache: "no-store" });
    return res.ok ? readWaiting(await res.json()) : null;
  } catch {
    return null;
  }
}

export function waitsFor(waiting: SeatWaiting, email: string): boolean {
  return waiting.since.has(email.toLowerCase());
}

/** The ISO time from which this person waits, or "" when the answer has none. */
export function waitingSince(waiting: SeatWaiting, email: string): string {
  return waiting.since.get(email.toLowerCase()) ?? "";
}

/** "1 person waits for a seat", "2 people wait for a seat". */
export function waitingTitle(count: number): string {
  return count === 1 ? "1 person waits for a seat" : `${count} people wait for a seat`;
}
