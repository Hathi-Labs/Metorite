// POST /api/operator/forms/find — whose form a public link opens (task 5900).
//
// Body {link}. It changes nothing. An operator sees the company and the form
// before the close. The order is in `lib/formGate.ts`: the rank comes first.

import { ConsoleUnconfigured } from "@/lib/console";
import { parseBody, readLink } from "@/lib/formClose";
import { DOOR_UNCONFIGURED, formCaller, own } from "@/lib/formGate";
import { gate, json, readJsonBody, relay } from "@/lib/route";
import { scopeRefusal } from "@/lib/scopeGate";
import { findTenantForm, TenantDoorUnconfigured } from "@/lib/tenantDoor";

export const dynamic = "force-dynamic";

/** ⚠️ The words of the gateway for a link that opens no form. So a person with
 *  assigned customers cannot tell the form of another customer from none. */
const NO_FORM = { detail: "No form is open at this link." };

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  try {
    const caller = await formCaller(admitted.authToken);
    if (!caller.ok) return caller.refusal;
    const link = readLink(await readJsonBody(request));
    if (link === null) return own(400, "link is required");
    // Only the tenant knows whose link it is. So the scope comes after this
    // read, and before the answer.
    const found = await findTenantForm(link);
    if (found.status !== 200) return relay(found);
    const slug = (parseBody(found.body) as { slug?: unknown } | null)?.slug;
    const outside = await scopeRefusal(typeof slug === "string" ? slug : "", caller.deps);
    if (outside !== null) return outside.status === 404 ? json(404, NO_FORM) : outside;
    return relay(found);
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) return own(503, "customer console is not configured");
    if (e instanceof TenantDoorUnconfigured) return own(503, DOOR_UNCONFIGURED);
    throw e;
  }
}
