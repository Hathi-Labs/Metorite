/**
 * POST /api/integrations/api-model/[id]/model/[version]/approve
 *
 * SEM-18b-2 (task 6385, `semantic_model.md` §10.15): proxies to
 * POST /integrations/api/{id}/model/{version}/approve on the FastAPI
 * gateway. The browser sends no body: the gateway takes the role from the
 * session. Each segment goes upstream through `refuseBadSegment`.
 */

import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

type Params = Promise<{ id: string; version: string }>;

/** The version segment, or the 400 of an unsafe one. */
async function versionOf(params: Params): Promise<string | NextResponse> {
  const { version } = await params;
  const bad = refuseBadSegment(version);
  if (bad) return bad;
  return version;
}

export async function POST(_req: NextRequest, { params }: { params: Params }): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { id } = await params;
  const bad = refuseBadSegment(id);
  if (bad) return bad;
  const version = await versionOf(params);
  if (version instanceof NextResponse) return version;
  try {
    const res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/api/${encodeURIComponent(id)}/model/${encodeURIComponent(version)}/approve`,
      { method: "POST", headers: await gatewayHeaders(), signal: AbortSignal.timeout(15_000) },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
