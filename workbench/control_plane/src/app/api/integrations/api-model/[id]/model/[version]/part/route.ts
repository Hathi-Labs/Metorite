/**
 * POST /api/integrations/api-model/[id]/model/[version]/part
 *
 * SEM-18b-2 (task 6385, `semantic_model.md` §10.15): proxies to
 * POST /integrations/api/{id}/model/{version}/part on the FastAPI gateway,
 * the admin's Accept or Reject of one item of a draft of an API connection.
 * The body holds ids only: `section`, `key`, `item_id` and `verdict`. The
 * gateway refuses any other key with 422. Each segment goes upstream through
 * `refuseBadSegment`.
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

export async function POST(req: NextRequest, { params }: { params: Params }): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { id } = await params;
  const bad = refuseBadSegment(id);
  if (bad) return bad;
  const version = await versionOf(params);
  if (version instanceof NextResponse) return version;
  const body = await req.text();
  try {
    const res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/api/${encodeURIComponent(id)}/model/${encodeURIComponent(version)}/part`,
      {
        method: "POST",
        headers: await gatewayHeaders({ "Content-Type": "application/json" }),
        body,
        signal: AbortSignal.timeout(15_000),
      },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: `Gateway unreachable: ${msg}` }, { status: 502 });
  }
}
