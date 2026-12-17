// POST /api/operator/forms/find — whose form a public link opens (task 5900).
//
// Body {link}. It changes nothing. An operator sees the company and the form
// before the close. The order is in `lib/formGate.ts`: the rank comes first.

import { ConsoleUnconfigured } from "@/lib/console";
import { readLink } from "@/lib/formClose";
import { DOOR_UNCONFIGURED, formCaller, own } from "@/lib/formGate";
import { gate, readJsonBody, relay } from "@/lib/route";
import { findTenantForm, TenantDoorUnconfigured } from "@/lib/tenantDoor";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  try {
    const caller = await formCaller(admitted.authToken);
    if (!caller.ok) return caller.refusal;
    const link = readLink(await readJsonBody(request));
    if (link === null) return own(400, "link is required");
    return relay(await findTenantForm(link));
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) return own(503, "customer console is not configured");
    if (e instanceof TenantDoorUnconfigured) return own(503, DOOR_UNCONFIGURED);
    throw e;
  }
}
