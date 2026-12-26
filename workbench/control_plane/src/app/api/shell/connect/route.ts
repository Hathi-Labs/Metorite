/**
 * GET /api/shell/connect — the rows of "Connect your work" (OB-15a).
 *
 * Proxies the gateway's `GET /shell/connect` (`onboarding.md` §12.4). The states come
 * from the one connection registry. An org off the flag gets 404.
 *
 * ⚠️ A failure is an error, never an empty list. An empty list reads as "nothing
 * to connect", and the panel would then hide a fault. An unreachable
 * gateway answers 502.
 *
 * The identity is the session's. The request names no member and no tenant
 * (R11).
 */
import { NextResponse, type NextRequest } from "next/server";
import { GATEWAY_URL, gatewayFetch, gatewayHeaders, requireIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/shell/connect`, {
      headers: await gatewayHeaders(),
      cache: "no-store",
      signal: AbortSignal.any([req.signal, AbortSignal.timeout(6_000)]),
    });
    if (res.ok) return NextResponse.json(await res.json());
    return NextResponse.json({ error: "connect_unavailable" }, { status: res.status });
  } catch {
    return NextResponse.json({ error: "connect_unavailable" }, { status: 502 });
  }
}
