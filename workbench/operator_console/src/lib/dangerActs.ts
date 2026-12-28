// Which staff role SEES an act that takes something away (task 7049).
//
// ⚠️ This decides what to DRAW, and never what a caller may do. The BFF and the
// Console check the rank again on each write.
//
// The rules are the ones of the write routes: `mayRemove` and `mayPurgeOrg`.
// So a screen cannot offer an act that its own route refuses for the rank.

import { mayRemove } from "./memberRemove";
import { mayPurgeOrg } from "./orgPurge";
import type { Whoami } from "./whoami";

export type DangerSight = {
  /** Remove a person, or revoke an invite. */
  remove: boolean;
  /** Delete a person for good. */
  purge: boolean;
  /** Move the state of the account, and purge its data. */
  account: boolean;
};

/** A closed elevation window hides nothing: the person can open it, and the
 *  refusal of the server says so. Only the rank hides an act. */
const OPEN = { elevated: true, required: false };

/** Null: the Console did not say who this is. Then nothing shows. */
export function dangerSight(who: Whoami | null): DangerSight {
  if (who === null) return { remove: false, purge: false, account: false };
  return {
    remove: mayRemove(who, "remove", OPEN) === null,
    purge: mayRemove(who, "purge", OPEN) === null,
    // `POST /orgs/lifecycle` and `POST /orgs/purge` have the same rank in
    // `operator_roles.py`. `dangerActs.test.ts` reads that file.
    account: mayPurgeOrg(who, OPEN) === null,
  };
}
