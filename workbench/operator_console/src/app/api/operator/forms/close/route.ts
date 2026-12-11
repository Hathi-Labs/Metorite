// POST /api/operator/forms/close — take one public form off the forms host
// (task 5900). Body {org_slug, form_id, form, reason}.
//
// The order is the contract, and `route.test.ts` pins it:
//
//   0–1. `lib/formGate.ts`: the door is configured, and the caller is an
//        editor. The gateway door trusts this console's token for everyone.
//   2.   The gateway door closes the form. It goes FIRST, because the page is
//        public and each minute counts.
//   3.   Console `POST /orgs/forms/closed`: the audit row, with the person and
//        the reason. When it fails, the answer is 502 and says that a repeat
//        is safe: a second close changes nothing.

import { ConsoleUnconfigured, recordFormClosed } from "@/lib/console";
import { parseBody, readCloseRequest, recordFailure } from "@/lib/formClose";
import { DOOR_UNCONFIGURED, formCaller, own } from "@/lib/formGate";
import { gate, json, readJsonBody } from "@/lib/route";
import { closeTenantForm, TenantDoorUnconfigured } from "@/lib/tenantDoor";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  try {
    const caller = await formCaller(admitted.authToken);
    if (!caller.ok) return caller.refusal;
    const parsed = readCloseRequest(await readJsonBody(request));
    if (!parsed.ok) return own(400, parsed.error);
    const { slug, formId, form, reason } = parsed.req;

    const tenant = await closeTenantForm(slug, formId, reason);
    const tenantBody = parseBody(tenant.body);
    if (tenant.status !== 200) {
      return json(tenant.status, {
        error: `the gateway answered ${tenant.status}. The form is NOT closed.`,
        refused_by: "tenant",
        tenant: tenantBody,
      });
    }

    let status: number | null = null;
    try {
      status = (
        await recordFormClosed({ org_slug: slug, form_id: formId, form, reason }, caller.deps)
      ).status;
    } catch (e) {
      if (e instanceof ConsoleUnconfigured) throw e;
    }
    if (status !== 200) {
      return json(502, { error: recordFailure(status), retry: true, tenant: tenantBody });
    }
    return json(200, { tenant: tenantBody, recorded: true });
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) return own(503, "customer console is not configured");
    if (e instanceof TenantDoorUnconfigured) return own(503, DOOR_UNCONFIGURED);
    throw e;
  }
}
