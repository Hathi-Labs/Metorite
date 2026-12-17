/**
 * GET /api/artifacts/<id>
 * One row of the artifact registry (WS-60 AM-2a). The gateway answers 404 for a
 * row that the member may not read, and while the registry is off.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

export async function GET(
  _req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const { id } = await params;
    const refused = refuseUnsafePath([id]);
    if (refused) return refused;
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
