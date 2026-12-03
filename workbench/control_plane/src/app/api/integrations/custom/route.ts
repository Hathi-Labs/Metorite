/**
 * GET  /api/integrations/custom  — list custom API definitions
 * POST /api/integrations/custom  — save a custom API definition
 * DELETE /api/integrations/custom/[serviceId] is at route ../custom/[serviceId]
 *
 * Proxies to /integrations/custom on the FastAPI gateway.
 */

import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { writeFailureText } from "@/app/integrations/lib/honest";
import { describeFailure } from "@/lib/apiError";

export const dynamic = "force-dynamic";

export async function GET(_req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/integrations/custom`, {
      headers: await gatewayHeaders(),
      signal: AbortSignal.timeout(8_000),
    });
    if (res.ok) return NextResponse.json(await res.json());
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

export async function POST(req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body" }, { status: 400 });
  }

  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/integrations/custom`, {
      method: "POST",
      headers: await gatewayHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(10_000),
    });
    if (res.ok) return NextResponse.json(await res.json());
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
