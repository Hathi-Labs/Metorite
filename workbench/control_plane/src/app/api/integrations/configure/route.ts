/**
 * POST /api/integrations/configure
 *
 * Proxies to POST /integrations/configure on the FastAPI gateway.
 * Body: { vars: [{ key: string; value: string }] }
 *
 * The gateway validates against an allowlist and stores each value in the
 * credential store of the caller's organization. It writes nothing to .env
 * or to the process env (WS-54 IN-0).
 */

import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { writeFailureText } from "@/app/integrations/lib/honest";
import { describeFailure } from "@/lib/apiError";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  let body: unknown;
  try {
    body = await req.json();
  } catch (_e) {
    return NextResponse.json({ error: "Invalid JSON body" }, { status: 400 });
  }

  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/integrations/configure`, {
      method: "POST",
      headers: await gatewayHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(8_000),
    });
    if (res.ok) {
      return NextResponse.json(await res.json());
    }
    const text = await res.text().catch(() => "");
    // Task 4624: the raw gateway body never reaches the member.
    return NextResponse.json(
      { error: writeFailureText(res.status, text) },
      { status: res.status }
    );
  } catch (err) {
    // The cause stays in the server log. The member reads what to do.
    console.warn("integrations.gateway_unreachable", err instanceof Error ? err.name : "unknown");
    return NextResponse.json({ error: describeFailure(502) }, { status: 502 });
  }
}
