/**
 * The members who wait for a seat (SGN-7, task 6620, `signin_and_joining.md`
 * §3.2). The gateway answers `GET /api/admin/members/waiting` from its own
 * tables, so each admin reads it, also when the Console seat plane refuses them.
 *
 * Fence: `seatWaiting.test.tsx`.
 */
export type SeatWaiting = { count: number; emails: ReadonlySet<string> };

/** Nobody waits, the flag is off, or the first read did not answer. */
export const NOBODY_WAITS: SeatWaiting = { count: 0, emails: new Set() };

export const WAITING_URL = "/api/admin/members/waiting";

/** The answer of the route, or null for a shape that this build cannot read. */
export function readWaiting(payload: unknown): SeatWaiting | null {
  const people = (payload as { people?: unknown } | null)?.people;
  if (!Array.isArray(people)) return null;
  const emails = new Set<string>();
  for (const p of people) {
    const email = (p as { email?: unknown } | null)?.email;
    if (typeof email === "string" && email) emails.add(email.toLowerCase());
  }
  return { count: emails.size, emails };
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
  return waiting.emails.has(email.toLowerCase());
}

/** "1 person waits for a seat", "2 people wait for a seat". */
export function waitingTitle(count: number): string {
  return count === 1 ? "1 person waits for a seat" : `${count} people wait for a seat`;
}
