/**
 * POST /api/integrations/api-model/[id]/model/read-again
 *
 * SEM-18b-2 (task 6385, `semantic_model.md` §10.15): proxies to
 * POST /integrations/api/{id}/model/read-again on the FastAPI gateway, the
 * admin's "Read it again" of an API connection. The browser sends no body.
 * The gateway takes the org from the session and the row from the id.
 */

import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function POST(
  _req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { id } = await params;
  const bad = refuseBadSegment(id);
  if (bad) return bad;
  try {
    const res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/api/${encodeURIComponent(id)}/model/read-again`,
      { method: "POST", headers: await gatewayHeaders(), signal: AbortSignal.timeout(15_000) },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
