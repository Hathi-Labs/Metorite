// The People tab: the words of a row, and the filter. The seat rules are in
// `seatTiers.ts`.

import { memberTally, type MemberRow } from "./format";
import type { StatusTone } from "./tone";

/**
 * The state of a person on the BILLING record.
 *
 * ⚠️ It is not the app. The record marks an owner active at the create, before
 * the first sign-in. It can also keep a person `invited` after a sign-in. The
 * tip of the column says so (SGN-8, `signin_and_joining.md` §4.6).
 */
export function personState(status: string): { tone: StatusTone; text: string } {
  switch (status) {
    case "active":
      return { tone: "ok", text: "Joined" };
    case "invited":
      return { tone: "off", text: "Invited" };
    case "suspended":
      return { tone: "warn", text: "Suspended" };
    case "removed":
      return { tone: "off", text: "Removed" };
    default:
      return { tone: "neutral", text: status || "Not known" };
  }
}
export const STATE_TIP = "From billing. The app can differ.";

export const roleWords = (role: string): string =>
  role ? role.charAt(0).toUpperCase() + role.slice(1).replace(/_/g, " ") : "Not known";

/** People to match a filter: by address, role or state. */
export function findPeople(rows: MemberRow[], query: string): MemberRow[] {
  const q = query.trim().toLowerCase();
  if (!q) return rows;
  return rows.filter((m) =>
    [m.email, m.role, personState(m.status).text].some((t) => t.toLowerCase().includes(q)),
  );
}

/** The foot of the list. A removed person is on it, and is not one of theirs,
 *  so "with no seat" never counts them. */
export function peopleFoot(shown: number, all: MemberRow[]): string[] {
  const waiting = memberTally(all).unassigned;
  return [`${shown} / ${all.length}`, ...(waiting ? [`${waiting} with no seat`] : [])];
}
