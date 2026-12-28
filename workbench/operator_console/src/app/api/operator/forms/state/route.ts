// POST /api/operator/forms/state — one form as it is now (task 5900).
//
// Body {org_slug, form_id}. It changes nothing. The page reads it when the
// answer of a close got lost, so it never says "not done" of a form that is
// down.

import { ConsoleUnconfigured } from "@/lib/console";
import { readTarget } from "@/lib/formClose";
import { DOOR_UNCONFIGURED, formCaller, own } from "@/lib/formGate";
import { gate, readJsonBody, relay } from "@/lib/route";
import { scopeRefusal } from "@/lib/scopeGate";
import { readTenantForm, TenantDoorUnconfigured } from "@/lib/tenantDoor";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  try {
    const caller = await formCaller(admitted.authToken);
    if (!caller.ok) return caller.refusal;
    const target = readTarget(await readJsonBody(request));
    if (target === null) return own(400, "org_slug and form_id are required");
    const outside = await scopeRefusal(target.slug, caller.deps);
    if (outside !== null) return outside;
    return relay(await readTenantForm(target.slug, target.formId));
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) return own(503, "customer console is not configured");
    if (e instanceof TenantDoorUnconfigured) return own(503, DOOR_UNCONFIGURED);
    throw e;
  }
}
