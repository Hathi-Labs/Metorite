/**
 * BFF: move a member of the signed-in admin's own organization to another seat
 * tier (PLN-5a).
 *
 * Spec: `project-docs/specs/seat_plans.md` §5.4 · `subscription_console.md`
 * SC-2a (the gateway-tier transport).
 *
 * The same hop as `assign/route.ts`. Its header says why a seat WRITE goes
 * through the gateway, and why this file builds the outbound body again. The
 * browser names the member and the tier, and nothing else (R11). The Console
 * decides whether the move applies now or waits.
 */
import { NextRequest } from "next/server";
import { proxyToGateway } from "@/lib/gateway";

// Resolves the signed-in member (through `proxyToGateway`), so it can never be
// statically evaluated during `next build`.
export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<Response> {
  let raw: Record<string, unknown> = {};
  try {
    raw = (await req.json()) as Record<string, unknown>;
  } catch {
    raw = {};
  }
  // R11: name only the target member and the tier. The acting admin and the org
  // are established server-side, never from the browser body.
  const body: Record<string, unknown> = {
    member_email: raw.member_email,
    seat_tier: raw.seat_tier,
  };
  try {
    return await proxyToGateway("/seats/tier", {
      method: "POST",
      body: JSON.stringify(body),
    });
  } catch {
    return new Response(JSON.stringify({ detail: "Gateway unreachable." }), {
      status: 502,
      headers: { "Content-Type": "application/json" },
    });
  }
}
