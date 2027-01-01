/**
 * POST /api/shell/feed/open-chat: open the one chat of a My Day item (NDG-4,
 * `proactive_reach.md` §19.1).
 *
 * Proxies the gateway's `POST /shell/feed/open-chat`. The body holds the id of
 * the item and nothing else. The identity is the session's (R11), and the
 * server reads the item again as the member.
 */
import { NextResponse, type NextRequest } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

/** A signal id has at most 200 characters after its app. */
const MAX_BODY = 2048;

export async function POST(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const body = await req.text();
  if (body.length > MAX_BODY) {
    return NextResponse.json({ error: "too_large" }, { status: 413 });
  }
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/shell/feed/open-chat`, {
      method: "POST",
      headers: await gatewayHeaders({ "Content-Type": "application/json" }),
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(30_000),
    });
    if (res.ok) return NextResponse.json(await res.json());
    // A 404 is a closed item, and a 503 is a source that did not answer
    // (`lib/shell/itemChat.ts` says a different thing for each).
    return NextResponse.json({ error: "item_unavailable" }, { status: res.status });
  } catch {
    return NextResponse.json({ error: "item_unavailable" }, { status: 502 });
  }
}
