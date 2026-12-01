/**
 * GET /api/integrations/api/salesforce — the status of the org's Salesforce
 * connection (API-11, `project-docs/specs/api_connections.md` §2.13).
 *
 * The gateway route (`GET /integrations/api/salesforce`) needs
 * `integrations:manage`. It answers 404 for an org that `API_CONNECTIONS_ORGS`
 * does not hold, and this route passes the 404 on. The console reads that 404
 * as "not open to this org", so it shows no Salesforce form.
 *
 * Nothing goes upstream from the browser: the org and the member come from the
 * session at the gateway (R5). The answer holds the status and the domain,
 * and no token or secret. It passes on with `no-store`. Cases: `route.test.ts`.
 */
import { NextResponse } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

const NO_STORE = { "Cache-Control": "no-store" };

export async function GET(): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/integrations/api/salesforce`, {
      headers: await gatewayHeaders(),
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
    });
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status, headers: NO_STORE });
  } catch {
    return NextResponse.json({ detail: "unreachable" }, { status: 502, headers: NO_STORE });
  }
}
