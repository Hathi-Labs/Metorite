/**
 * GET and DELETE /api/integrations/api/salesforce/mirror — the state of the
 * org's Salesforce mirror, and the delete of its copy (MIR-2a,
 * `project-docs/specs/crm_connectors.md` §4.8 and §7.6).
 *
 * The gateway routes need `integrations:manage`. Each answers 404 for an org
 * that `SALESFORCE_MIRROR_ORGS` or `API_CONNECTIONS_ORGS` does not hold, and
 * this route passes the 404 on. The console reads that 404 as "not open to
 * this org", so the connection sheet shows no mirror section (S1).
 *
 * The rules, each with a case in `route.test.ts`:
 *
 * 1. Nothing goes upstream from the browser. No route takes a body, and the
 *    org and the member come from the session at the gateway (R5).
 * 2. The DELETE is same origin only. Another site gets 403.
 * 3. A refusal carries a short code only. A 404 with no code reads
 *    `not_available`. A redirect of the gateway is a 502.
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { GATEWAY_URL, requireIdentity } from "@/lib/gateway";

import { refuse, relay } from "./relay";

export const dynamic = "force-dynamic";

const UPSTREAM = `${GATEWAY_URL}/integrations/api/salesforce/mirror`;

export async function GET(): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  return relay(UPSTREAM, "GET");
}

export async function DELETE(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) return refuse("cross_origin", 403);
  return relay(UPSTREAM, "DELETE");
}
