/**
 * GET /api/integrations/mcp/[name]/model
 *
 * SEM-16a (task 3746, `semantic_model.md` §10.14): proxies to
 * GET /integrations/mcp/{name}/model on the FastAPI gateway, for the model
 * part of the side panel of an MCP server. The gateway takes the org and the
 * member from the session and needs `integrations:manage`. Only the name goes
 * upstream, through `refuseBadSegment`.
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
      `${GATEWAY_URL}/integrations/mcp/${encodeURIComponent(name)}/model`,
      { method: "GET", headers: await gatewayHeaders(), cache: "no-store", signal: AbortSignal.timeout(15_000) },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status, headers: { "Cache-Control": "no-store" } });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
