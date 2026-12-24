/**
 * GET /api/shell/setup — the setup steps of the member (OB-1b).
 *
 * Proxies the gateway's `GET /shell/setup` (`onboarding.md` §7.1), which holds
 * the one `setup_status` function. The Get started card on My Day reads it.
 *
 * ⚠️ A failure is an error, never an empty list. An empty list reads as "no
 * steps", and the card would then say nothing about a fault. An unreachable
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
    const res = await gatewayFetch(`${GATEWAY_URL}/shell/setup`, {
      headers: await gatewayHeaders(),
      cache: "no-store",
      signal: AbortSignal.any([req.signal, AbortSignal.timeout(6_000)]),
    });
    if (res.ok) return NextResponse.json(await res.json());
    return NextResponse.json({ error: "setup_unavailable" }, { status: res.status });
  } catch {
    return NextResponse.json({ error: "setup_unavailable" }, { status: 502 });
  }
}
