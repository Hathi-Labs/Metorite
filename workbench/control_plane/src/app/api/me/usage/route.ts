/**
 * GET /api/me/usage → gateway `GET /auth/me/usage` (ORG-USAGE-3a).
 *
 * Spec: `project-docs/specs/launch_surface.md` §12.8, slice ORG-USAGE-3.
 *
 * The signed-in member's own usage counts for the last 7 days. The page
 * `/settings/usage` and the "Your usage" row of the account menu read it.
 * The gateway takes the member and the org from the session only (R11), so
 * this hop forwards no query and no body. A 404 means that
 * `MEMBER_USAGE_ORGS` does not hold the org, and the menu then draws no row.
 */
import { NextResponse } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(): Promise<Response> {
  try {
    return await proxyToGateway("/auth/me/usage", { method: "GET" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
