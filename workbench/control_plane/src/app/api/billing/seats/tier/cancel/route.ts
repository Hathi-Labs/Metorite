/**
 * BFF: cancel the seat tier change that waits for a member (PLN-5a).
 *
 * Spec: `project-docs/specs/seat_plans.md` §5.4 · `subscription_console.md`
 * SC-2a (the gateway-tier transport).
 *
 * The twin of `tier/route.ts`, minus the tier: a member has one waiting change
 * at most, so the member alone names it (R11).
 */
import { NextRequest } from "next/server";
import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<Response> {
  let raw: Record<string, unknown> = {};
  try {
    raw = (await req.json()) as Record<string, unknown>;
  } catch {
    raw = {};
  }
  // R11: name only the target member. The acting admin and the org are
  // established server-side, never from the browser body.
  const body: Record<string, unknown> = { member_email: raw.member_email };
  try {
    return await proxyToGateway("/seats/tier/cancel", {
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
