/**
 * POST /api/integrations/mcp/[name]/model/[version]/part
 *
 * SEM-16a (task 3746, `semantic_model.md` §10.14): proxies to
 * POST /integrations/mcp/{name}/model/{version}/part on the FastAPI gateway,
 * the admin's Accept or Reject of one item of a draft. The body holds ids
 * only: `section`, `key`, `item_id` and `verdict`. The gateway refuses any
 * other key with 422. Each segment goes upstream through `refuseBadSegment`.
 */

import { NextRequest, NextResponse } from "next/server";
import { refuseBadSegment } from "@/app/api/integrations/safeSegment";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

type Params = Promise<{ name: string; version: string }>;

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
  const { name } = await params;
  const bad = refuseBadSegment(name);
  if (bad) return bad;
  const version = await versionOf(params);
  if (version instanceof NextResponse) return version;
  const body = await req.text();
  try {
    const res = await gatewayFetch(
      `${GATEWAY_URL}/integrations/mcp/${encodeURIComponent(name)}/model/${encodeURIComponent(version)}/part`,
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
