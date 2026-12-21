/**
 * GET /api/integrations/api-model/[id]/model
 *
 * SEM-18b-2 (task 6385, `semantic_model.md` §10.15): proxies to
 * GET /integrations/api/{id}/model on the FastAPI gateway, for the model part
 * of the side panel of an API connection. `id` is the uuid of the registry
 * row. The gateway takes the org and the member from the session, needs
 * `integrations:manage`, and answers 404 for a row of another org. Only the
 * id goes upstream, through `refuseBadSegment`.
 *
 * The folder is `api-model`, not `api/[id]`: the static folders
 * `api/zoho_books` and `api/salesforce` sit under `api`.
 */

import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(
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
      `${GATEWAY_URL}/integrations/api/${encodeURIComponent(id)}/model`,
      { method: "GET", headers: await gatewayHeaders(), cache: "no-store", signal: AbortSignal.timeout(15_000) },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status, headers: { "Cache-Control": "no-store" } });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
