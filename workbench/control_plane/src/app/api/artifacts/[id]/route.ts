/**
 * GET /api/artifacts/<id>
 * One row of the artifact registry (WS-60 AM-2a). The gateway answers 404 for a
 * row that the member may not read, and while the registry is off.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(
  _req: NextRequest,
  ctx: { params: Promise<{ id: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const { id } = await ctx.params;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/artifacts/${encodeURIComponent(id)}`, {
      headers: await gatewayHeaders(),
      signal: AbortSignal.timeout(5_000),
    });
    if (!res.ok) return NextResponse.json({ error: "Not available" }, { status: res.status });
    return NextResponse.json(await res.json());
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 503 });
  }
}
