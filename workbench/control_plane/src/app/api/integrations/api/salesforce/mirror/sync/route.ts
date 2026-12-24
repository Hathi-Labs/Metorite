/**
 * POST /api/integrations/api/salesforce/mirror/sync — start a run of the
 * org's Salesforce mirror (MIR-2a, `project-docs/specs/crm_connectors.md`
 * §4.8 and §7.6).
 *
 * The gateway answers 202 `{"started": true}`, 409 `no_connection`, 409
 * `run_active`, 429 `too_many_runs`, or 404 for a dark org. This route passes
 * each status on with its short code. It sends no body, and it is same origin
 * only. The cases are in `../route.test.ts`.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, requireIdentity } from "@/lib/gateway";

import { NO_STORE, relay } from "../relay";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) {
    return NextResponse.json({ detail: "cross_origin" }, { status: 403, headers: NO_STORE });
  }
  return relay(`${GATEWAY_URL}/integrations/api/salesforce/mirror/sync`, "POST");
}
