/**
 * The two account acts of each screen that stands in place of the app: sign in
 * with another address, and sign out (tasks 6025, 6341 and 6615). They hold no
 * state, so each screen keeps its own busy and error state.
 *
 * Fence: `noMembershipActs.test.tsx`, `noMembershipChooserActs.aroh.test.tsx`
 * and `membershipStateActs.test.tsx`.
 */
import { addAccount, fetchAccounts, readAccounts, signOutAll, signOutThis, type Accounts } from "@/lib/accountSwitch";

export const SWITCH_FAILED = "Could not open the sign-in page. Check your connection, then try again.";
export const SIGN_OUT_FAILED = "Could not sign out. Check your connection, then try again.";

/** The other accounts of a read: those that are not this person's address. */
function othersOf(email: string, { enabled, others }: Accounts): Accounts["others"] {
  const mine = email.trim().toLowerCase();
  return enabled ? others.filter((o) => o.email.trim().toLowerCase() !== mine) : [];
}

/**
 * Open the sign-in page for another address. True when the page now leaves.
 * False when this browser already holds other accounts, and the screen must
 * show them (`OrglessAccounts`). It throws when nobody could answer.
 */
export async function openAnotherSignIn(email: string): Promise<boolean> {
  // ⚠️ The read that throws. A read that failed must not look like "no
  // switcher", because that arm signs out of every account.
  const held = await readAccounts();
  if (othersOf(email, held).length > 0) return false;
  // With no switcher there is no slot to keep this account in.
  if (!held.enabled) await signOutAll();
  else if (!(await addAccount())) throw new Error("the accounts route refused");
  return true;
}

/**
 * Open the sign-in page for the SAME address (SGN-2). An invitation opens the
 * company at a sign-in only. ⚠️ Not `signOutOf`: with another account held, that
 * one lands in the company of the other account, and no sign-in happens.
 * `addAccount` keeps the other accounts, and a second sign-in with one address
 * takes the slot that it has. With all slots full, the oldest one goes
 * (`stashIndex`). It throws when nobody could answer.
 */
export async function signInAgain(email: string): Promise<void> {
  const held = await readAccounts();
  if (othersOf(email, held).length === 0) await signOutAll();
  else if (!(await addAccount())) throw new Error("the accounts route refused");
}

/** Sign out of this address, and keep the other accounts of this browser. */
export async function signOutOf(email: string): Promise<void> {
  // A read that failed signs out of every account: a sign-out that leaves too
  // little is the safe fault (`signOutThis`).
  const others = othersOf(email, await fetchAccounts(false));
  if (others.length === 0) await signOutAll();
  else await signOutThis(email, others[0]);
}
