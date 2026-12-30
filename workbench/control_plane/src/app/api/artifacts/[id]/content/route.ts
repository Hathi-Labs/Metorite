/**
 * GET /api/artifacts/<id>/content
 * The bytes of one kept file (WS-60 AM-2a). The viewer of the library reads it.
 * The gateway checks the member and the tenant, and it sends a type that a
 * browser runs as a download. This relay passes the type and the name through.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

export async function GET(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const { id } = await params;
    const refused = refuseUnsafePath([id]);
    if (refused) return refused;
    const upstream = new URL(`${GATEWAY_URL}/artifacts/${encodeURIComponent(id)}/content`);
    // Only the three parsed views pass. The gateway answers 422 for any other value.
    const format = req.nextUrl.searchParams.get("format");
    if (format) upstream.searchParams.set("format", format);
    const res = await gatewayFetch(upstream.toString(), {
      headers: await gatewayHeaders(),
      signal: AbortSignal.timeout(30_000),
    });
    if (res.status === 422) {
      // The reader's reason, in its own words: the viewer shows it as it stands.
      return new NextResponse(await res.text(), {
        status: 422,
        headers: fileHeaders({ "content-type": res.headers.get("content-type") ?? "application/json" }),
      });
    }
    if (!res.ok) return NextResponse.json({ error: "Not available" }, { status: res.status });
    const headers = new Headers();
    for (const name of ["content-type", "content-disposition", "x-content-type-options"]) {
      const v = res.headers.get(name);
      if (v) headers.set(name, v);
    }
    return new NextResponse(res.body, { status: 200, headers: fileHeaders(headers) });
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 503 });
  }
}
