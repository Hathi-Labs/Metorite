/**
 * POST /api/usage/presence → gateway `POST /usage/presence` (USG-2, task 7035).
 *
 * Spec: `project-docs/specs/operator_usage_analytics.md` §5.1. The hook
 * `src/lib/shell/usePresence.ts` is the one caller. The body is `{module,
 * app_id?}`, and the gateway refuses each other field with 422. So this hop
 * passes the body on as it came, and it logs nothing.
 *
 * The gateway takes the member and the org from the session only (R11).
 */
import { NextResponse, type NextRequest } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

/** The limit of the hook. A longer wait holds a connection for nobody. */
const TIMEOUT_MS = 3_000;

export async function POST(req: NextRequest): Promise<Response> {
  try {
    return await proxyToGateway("/usage/presence", {
      method: "POST",
      body: await req.text(),
      signal: AbortSignal.any([req.signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
