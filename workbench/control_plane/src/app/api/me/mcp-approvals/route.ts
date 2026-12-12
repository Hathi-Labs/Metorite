/**
 * GET /api/me/mcp-approvals → gateway `GET /me/mcp-approvals` (task 6229).
 *
 * Spec: `project-docs/specs/agent_architecture.md` §12.2, WS-8c item 38.
 *
 * The signed-in member's own approved MCP operations. The gateway takes the
 * member and the organization from the session only (R5), so this hop forwards
 * no query and no body.
 */
import { NextResponse } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(): Promise<Response> {
  try {
    return await proxyToGateway("/me/mcp-approvals", { method: "GET" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
