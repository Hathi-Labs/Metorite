// May this staff person see this customer? SERVER-SIDE ONLY (OPC-ID-9c,
// `operator_signin_and_record.md` §11.4).
//
// 🔴 The gateway door trusts this console's token and knows no scope. So each
// route that reaches the tenant before the Console judges the customer asks
// here first. `tenantDoor.order.test.ts` is the fence.
//
// ⚠️ While the scope binds nobody, the routes answer as before it. So the own
// scope comes first, and a customer that only the app knows still passes.

import { readScope, type ConsoleResult, type Deps } from "./console";
import { OWN_REFUSAL } from "./memberRemove";
import { json, relay } from "./route";

type Own = { scope: "all" | "assigned"; enforced: boolean };

function readOwn(res: ConsoleResult): Own | null {
  try {
    const b = JSON.parse(res.body) as Partial<Own> | null;
    const known = (b?.scope === "all" || b?.scope === "assigned") && typeof b.enforced === "boolean";
    return known ? (b as Own) : null;
  } catch {
    return null;
  }
}

/** The refusal, or null when the act may go on. With no slug the act is for all
 *  customers, such as a new one. */
export async function scopeRefusal(slug: string | null, deps: Deps): Promise<Response | null> {
  const first = await readScope(null, deps);
  if (first.status !== 200) return relay(first);
  const own = readOwn(first);
  if (own === null) {
    return json(502, { error: "The Console did not say which customers you may see.", refused_by: OWN_REFUSAL });
  }
  if (own.scope === "all") return null;
  if (slug === null) {
    return own.enforced
      ? json(403, { error: "Only a person with all customers can do this.", refused_by: OWN_REFUSAL })
      : null;
  }
  // Also when it does not bind yet: the Console then logs what it would refuse.
  const one = await readScope(slug, deps);
  return own.enforced && one.status !== 200 ? relay(one) : null;
}
