/**
 * GET /api/me/usage/status → gateway `GET /auth/me/usage/status` (ORG-USAGE-3a).
 *
 * Spec: `project-docs/specs/launch_surface.md` §12.8, slice ORG-USAGE-3.
 *
 * The check that the account menu asks on each load of the shell. It says
 * only whether the own usage page is on for this org and this member. The
 * gateway runs no SQL and makes no Console call for it. The gateway takes the
 * member and the org from the session only (R11), so this hop forwards no
 * query and no body. A 404 means that `MEMBER_USAGE_ORGS` does not hold the
 * org, and the menu then draws no row.
 */
import { NextResponse } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(): Promise<Response> {
  try {
    return await proxyToGateway("/auth/me/usage/status", { method: "GET" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
