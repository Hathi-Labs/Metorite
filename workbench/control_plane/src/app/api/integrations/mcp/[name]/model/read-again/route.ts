/**
 * POST /api/integrations/mcp/[name]/model/read-again
 *
 * SEM-16a (task 3746, `semantic_model.md` §10.14): proxies to
 * POST /integrations/mcp/{name}/model/read-again on the FastAPI gateway, the
 * admin's "Read it again". The browser sends no body. The gateway takes the
 * org from the session and the connection from the server name.
 */

import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function POST(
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
      `${GATEWAY_URL}/integrations/mcp/${encodeURIComponent(name)}/model/read-again`,
      { method: "POST", headers: await gatewayHeaders(), signal: AbortSignal.timeout(15_000) },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
