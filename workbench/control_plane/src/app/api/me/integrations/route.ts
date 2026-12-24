/**
 * GET /api/me/integrations → gateway `GET /auth/me/integrations` (ACC-3b).
 *
 * Spec: `project-docs/specs/integrations_console.md` §3.9.4 and §3.9.5.
 *
 * May the signed-in member use each integration of the org, and why. The
 * "My access" tab of the People app reads it. The gateway takes the member
 * and the org from the session only (R11), so this hop forwards no query and
 * no body. A 404 means `INTEGRATION_ACCESS_ORGS` does not hold the org, and
 * the tab then draws no section.
 */
import { NextResponse } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(): Promise<Response> {
  try {
    return await proxyToGateway("/auth/me/integrations", { method: "GET" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
