// The staff list: the roles, the state of a person, and a refusal in words.
//
// ⚠️ **Nothing here decides who may act.** The Console holds the guards (no
// change of your own row, never the last admin, a known role). A copy of them
// here would go stale and then lie.

import { formatWhen } from "./format";
import type { StatusTone } from "./tone";

export type StaffRow = {
  id: string;
  email: string;
  role: string;
  status: string;
  has_signed_in: boolean;
  live_sessions: number;
  /** Live passkeys. Absent while the passkey sign-in is off. */
  passkeys?: number;
  /** The end of the time in which a code by mail lets the person set one up. */
  setup_open_until?: string | null;
};

/** The choices of the picker. ⚠️ `super_admin` is not one of them: the Console
 *  refuses it while its flag is off. OPC-ID-9c adds the choice (D277). */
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
export function staffState(r: StaffRow, now = new Date()): { tone: StatusTone; text: string; tip: string } {
  // Who has no passkey cannot come in with one. The reason can be a new person or a
  // reset, and this answer does not say which. So the words name neither.
  if (r.status === "active" && r.passkeys === 0) {
    return Date.parse(r.setup_open_until ?? "") > now.getTime()
      ? { tone: "off", text: `Set-up open until ${formatWhen(r.setup_open_until, now)}`, tip: "A code by mail lets them make a passkey" }
      : { tone: "warn", text: "Set-up closed", tip: "Cannot sign in. Reset passkeys opens it again" };
  }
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

/** Why "Add" cannot run. The Console ignores a second add of the same address
 *  and answers 200, so a deactivated person would look added and stay locked
 *  out. */
export function addBlocked(rows: StaffRow[], email: string): string | null {
  const want = email.trim().toLowerCase();
  const had = rows.find((r) => r.email.toLowerCase() === want);
  if (!had) return null;
  return had.status === "active" ? "Already on the list" : `Already here, ${had.status}`;
}

/** The refusal of the Console, word for word. Two answers hold no sentence, so
 *  they get one: a role that is too low is only "forbidden", and a new Console
 *  with no staff table is only a 500. */
export function staffRefusal(status: number, said: string): string {
  if (status === 403 && /^(forbidden|The Console answered 403\.)$/i.test(said)) return "Only an admin can do that.";
  if (status === 500) return `${said} On a new Console, the staff list may not be set up.`;
  return said;
}

/** With the setting of THIS app off, the list is the list of before. The two settings
 *  change one after the other, and a Reset without a route would only fail. */
export const withoutPasskeys = (rows: StaffRow[]): StaffRow[] =>
  rows.map(({ passkeys: _passkeys, setup_open_until: _until, ...row }) => row);
/** The passkeys show only while the Console has that sign-in on. */
export const showsPasskeys = (rows: StaffRow[]): boolean => rows.some((r) => r.passkeys !== undefined);
/** Reset is for another person who may sign in. The Console decides again. */
export const mayReset = (r: StaffRow, me: string | null | undefined): boolean =>
  r.passkeys !== undefined && r.status === "active" && r.id !== me;
/** The Console has one text for each act on the own row, and it names the role. */
export function resetRefusal(status: number, said: string): string {
  // The session of the writer can end during the write.
  if (status === 401) return "You are signed out. Sign in again.";
  return status === 409 && /their own role/.test(said) ? "You cannot reset your own passkeys. Ask another admin." : staffRefusal(status, said);
}
