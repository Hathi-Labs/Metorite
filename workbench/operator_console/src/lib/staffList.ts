// The staff list: the roles, the state of a person, and a refusal in words.
//
// ⚠️ **Nothing here decides who may act.** The Console holds the guards (no
// change of your own row, never the last admin, a known role). A copy of them
// here would go stale and then lie.

import type { StatusTone } from "./tone";

export type StaffRow = {
  id: string;
  email: string;
  role: string;
  status: string;
  has_signed_in: boolean;
  live_sessions: number;
  /** Absent from a Console of before OPC-ID-9b. */
  customer_scope?: string;
  /** Null when the reader may not see them. */
  customers?: Customer[] | null;
};
export type Customer = { slug: string; name: string };

/** The answer of `GET /operators`. The Console says what the reader may do.
 *  With `super_admin` off, the screen of before the role stays (D277). */
export type StaffList = {
  operators: StaffRow[];
  me?: string | null;
  super_admin?: boolean;
  may_write?: boolean;
  may_scope?: boolean;
  scope_enforced?: boolean;
};

/** The choices of the picker while the role `super_admin` is off. The Console
 *  refuses that role then. `staffEdit.ts` holds the choices for when it is on. */
export const ROLES = ["viewer", "editor", "admin"] as const;

/** The choices for a person who holds *held*. A role that the picker does not
 *  offer still shows for that person, or the field would name a wrong role. */
export const roleChoices = (held: string): string[] =>
  (ROLES as readonly string[]).includes(held) ? [...ROLES] : [...ROLES, held];

/** What a role may do, in one short line. */
export const ROLE_SAYS: Record<string, string> = {
  viewer: "Reads everything. Changes nothing.",
  editor: "Runs customers: seats, plans and credits.",
  admin: "Also staff, prices, keys, suspend and delete.",
  super_admin: "Everything an admin does, and who is staff.",
};

/** A code of the Console as a word: "super_admin" is "Super admin". */
export const capital = (word: string): string => (word.charAt(0).toUpperCase() + word.slice(1)).replace(/_/g, " ");

/** The state of a person. ⚠️ A row that is not active is sealed, and it is
 *  never deleted: the activity log still names this person. */
export function staffState(r: StaffRow): { tone: StatusTone; text: string; tip: string } {
  if (r.status === "active") {
    return r.has_signed_in
      ? { tone: "ok", text: "Active", tip: "" }
      : { tone: "off", text: "Invited", tip: "Added, and never signed in" };
  }
  return {
    tone: r.status === "suspended" ? "warn" : "off",
    text: capital(r.status),
    tip: "Cannot sign in. The history stays",
  };
}

export function filterStaff(rows: StaffRow[], query: string): StaffRow[] {
  const q = query.trim().toLowerCase();
  return q ? rows.filter((r) => `${r.email} ${capital(r.role)} ${staffState(r).text}`.toLowerCase().includes(q)) : rows;
}

/** Why "Add" cannot run, before the call. The Console answers 409 for a person
 *  who is not active, and it ignores a second add of an active one. */
export function addBlocked(rows: StaffRow[], email: string): string | null {
  const want = email.trim().toLowerCase();
  const had = rows.find((r) => r.email.toLowerCase() === want);
  if (!had) return null;
  return had.status === "active" ? "Already on the list" : `Already here, ${had.status}. Use Reactivate`;
}

/** The refusal of the Console, word for word. Two answers hold no sentence, so
 *  they get one: a role that is too low is only "forbidden", and a new Console
 *  with no staff table is only a 500. */
export function staffRefusal(status: number, said: string): string {
  if (status === 403 && /^(forbidden|The Console answered 403\.)$/i.test(said)) return "Only an admin can do that.";
  if (status === 500) return `${said} On a new Console, the staff list may not be set up.`;
  return said;
}
