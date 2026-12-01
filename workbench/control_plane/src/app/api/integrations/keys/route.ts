/**
 * GET /api/integrations/keys
 *
 * Proxies to GET /integrations/keys on the FastAPI gateway.
 * Returns which integration credentials are stored in the encrypted DB.
 */

import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { writeFailureText } from "@/app/integrations/lib/honest";
import { describeFailure } from "@/lib/apiError";

export const dynamic = "force-dynamic";

export interface IntegrationKeysResponse {
  services: Record<string, string[]>;  // service → [key_names]
  total_keys: number;
  storage: string;
}

export async function GET(_req: NextRequest): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/integrations/keys`, {
      headers: await gatewayHeaders(),
      signal: AbortSignal.timeout(5_000),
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
