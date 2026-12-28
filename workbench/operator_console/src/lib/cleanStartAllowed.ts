// May this person run a clean start? The server refuses it again on each call.
// So a page never shows a form that its own route refuses for the rank.

import { readOperatorSession } from "./console";
import { dangerSight } from "./dangerActs";
import { readWhoami } from "./whoami";

/** False when the Console does not say who this is. */
export async function cleanStartAllowed(deps: { authToken?: string }): Promise<boolean> {
  try {
    const res = await readOperatorSession(deps);
    return res.status === 200 && dangerSight(readWhoami(JSON.parse(res.body))).account;
  } catch {
    return false;
  }
}
