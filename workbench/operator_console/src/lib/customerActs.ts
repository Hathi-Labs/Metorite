// The last acts of OUR staff on one customer, for its overview (G21). The words
// of an act come from `activityWords.ts`.

import { actionWords } from "./activityWords";
import { formatWhen } from "./format";

export type StaffAct = { id: string; words: string; who: string; when: string };

/** Writers of the audit log that are no person. */
const MACHINES = new Set(["system", "organization", "deployment", "razorpay"]);

/**
 * The newest `most` acts of our staff.
 *
 * ⚠️ The log names a writer by its address only. So an act of the customer's
 * own admin is one whose address is on the roster of the customer.
 */
export function staffActs(body: unknown, roster: string[], now: Date, most = 6): StaffAct[] | null {
  const raw = (body as { activity?: unknown } | null)?.activity;
  if (!Array.isArray(raw)) return null;
  const theirs = new Set(roster.map((e) => e.toLowerCase()));
  return (raw as Record<string, unknown>[])
    .filter((r) => r && typeof r.action === "string")
    .filter((r) => !MACHINES.has(String(r.actor)) && !theirs.has(String(r.actor).toLowerCase()))
    .slice(0, most)
    .map((r) => ({
      id: String(r.id),
      words: actionWords(r.action as string),
      who: r.actor === "breakglass" ? "Shared token" : String(r.actor ?? "Not known"),
      when: formatWhen(typeof r.created_at === "string" ? r.created_at : null, now),
    }));
}
