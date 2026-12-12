/**
 * GET /api/artifacts?q=&kind=&by=&session_id=&sort=&limit=&offset=
 * The artifact registry (WS-60 AM-10, AM-2a). The delete dialog counts the files
 * of one chat that stay, and the library page lists and searches the member's own
 * files. `/api/artifacts/[id]` reads one row, and `/api/artifacts/[id]/content`
 * reads its bytes. The gateway answers 404 while the registry is off.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const upstream = new URL(`${GATEWAY_URL}/artifacts`);
    for (const name of ["session_id", "limit", "offset", "q", "kind", "by", "sort"]) {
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
