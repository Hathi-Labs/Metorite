/**
 * POST /api/shell/feed/open-item: where the link of a WhatsApp message goes
 * (WN-4, `proactive_reach.md` §9.4).
 *
 * Proxies the gateway's `POST /shell/feed/open-item`. The body holds the key of
 * the link and nothing else. The identity is the session's (R11), so the key
 * opens only an item that Reach sent to this member. The page `/open` is the
 * one client.
 */
import { NextResponse, type NextRequest } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

/** The key has 32 characters. */
const MAX_BODY = 256;

export async function POST(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const body = await req.text();
  if (body.length > MAX_BODY) {
    return NextResponse.json({ error: "too_large" }, { status: 413 });
  }
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/shell/feed/open-item`, {
      method: "POST",
      headers: await gatewayHeaders({ "Content-Type": "application/json" }),
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(30_000),
    });
    if (res.ok) return NextResponse.json(await res.json());
    // A 404 is a closed item, and a 503 is a source that did not answer. The
    // page says a different thing for each.
    return NextResponse.json({ error: "item_unavailable" }, { status: res.status });
  } catch {
    return NextResponse.json({ error: "item_unavailable" }, { status: 502 });
  }
}
