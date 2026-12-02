/**
 * PUT /api/integrations/api/salesforce/mirror/include — choose the objects of
 * the Salesforce mirror (MIR-2c, `project-docs/specs/crm_connectors.md` §7.8).
 *
 * The body is `{"objects": [names]}`. An empty list means every object. This
 * route sends only that key on, and it refuses a body of another shape with
 * 422 `bad_body` before the gateway. The gateway answers 200, 409 `run_first`,
 * 422, or 404 for a dark org. Each status passes on with its short code. The
 * route is same origin only. The cases are in `route.test.ts`.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, requireIdentity } from "@/lib/gateway";

import { NO_STORE, refuse, relay } from "../relay";

export const dynamic = "force-dynamic";

export async function PUT(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) {
    return NextResponse.json({ detail: "cross_origin" }, { status: 403, headers: NO_STORE });
  }
  const body: unknown = await req.json().catch(() => null);
  const objects = (body as { objects?: unknown } | null)?.objects;
  if (!Array.isArray(objects) || !objects.every((o) => typeof o === "string")) {
    return refuse("bad_body", 422);
  }
  return relay(`${GATEWAY_URL}/integrations/api/salesforce/mirror/include`, "PUT", { objects });
}
