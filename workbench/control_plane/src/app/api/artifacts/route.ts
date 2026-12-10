/**
 * GET /api/artifacts?session_id=&limit=
 * The artifact registry of one chat (WS-60 AM-10): the delete dialog counts the
 * files that stay. The gateway answers 404 while the registry is off.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const upstream = new URL(`${GATEWAY_URL}/artifacts`);
    for (const name of ["session_id", "limit"]) {
      const value = req.nextUrl.searchParams.get(name);
      if (value) upstream.searchParams.set(name, value);
    }
    const res = await gatewayFetch(upstream.toString(), {
      headers: await gatewayHeaders(),
      signal: AbortSignal.timeout(5_000),
    });
    if (!res.ok) return NextResponse.json({ error: "Not available" }, { status: res.status });
    return NextResponse.json(await res.json());
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 503 });
  }
}
