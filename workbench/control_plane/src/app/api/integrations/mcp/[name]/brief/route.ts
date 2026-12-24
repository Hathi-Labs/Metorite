/**
 * GET /api/integrations/mcp/[name]/brief
 *
 * CSY-9 (task 3409): proxies to GET /integrations/mcp/{name}/brief on the
 * FastAPI gateway, for the side panel of an MCP server. The gateway takes the
 * org and the member from the session and needs `integrations:manage`. Only
 * the name goes upstream, through `refuseBadSegment`.
 */

import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(
  _req: NextRequest,
  { params }: { params: Promise<{ name: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { name } = await params;
  const bad = refuseBadSegment(name);
  if (bad) return bad;
  try {
    const res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/mcp/${encodeURIComponent(name)}/brief`,
      { method: "GET", headers: await gatewayHeaders(), cache: "no-store", signal: AbortSignal.timeout(15_000) },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status, headers: { "Cache-Control": "no-store" } });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
