// The last acts of OUR staff on one customer, for its overview (G21). The words
// of an act come from `activityWords.ts`.

import { actionWords } from "./activityWords";
import { formatWhen } from "./format";

export type StaffAct = { id: string; words: string; who: string; when: string };

/** The addresses of our own staff, or null when the answer is not a list. */
export function staffEmails(body: unknown): string[] | null {
  const raw = (body as { operators?: unknown } | null)?.operators;
  if (!Array.isArray(raw)) return null;
  return raw.flatMap((o) => (typeof (o as { email?: unknown } | null)?.email === "string" ? [(o as { email: string }).email] : []));
}

/**
 * The newest `most` acts of our staff.
 *
 * 🔴 The log names a writer by its address only, and the customer's own admins
 * write to it too. So an act is ours only when its address is on the list of our
 * staff and NOT on the roster of the customer. An admin who left is on no
 * roster, and the first half still keeps them out.
 */
export function staffActs(
  body: unknown,
  staff: readonly string[],
  roster: readonly string[],
  now: Date,
  most = 6,
): StaffAct[] | null {
  const raw = (body as { activity?: unknown } | null)?.activity;
  if (!Array.isArray(raw)) return null;
  const low = (list: readonly string[]) => new Set(list.map((e) => e.toLowerCase()));
  const ours = low(staff);
  const theirs = low(roster);
  return (raw as (Record<string, unknown> | null)[])
    .filter((r): r is Record<string, unknown> => typeof r?.action === "string")
    .filter((r) => {
      const who = String(r.actor).toLowerCase();
      return who === "breakglass" || (ours.has(who) && !theirs.has(who));
    })
    .slice(0, most)
    .map((r) => ({
      id: String(r.id),
      words: actionWords(r.action as string, r.detail),
      who: r.actor === "breakglass" ? "Shared token" : String(r.actor),
      when: formatWhen(typeof r.created_at === "string" ? r.created_at : null, now),
    }));
}
