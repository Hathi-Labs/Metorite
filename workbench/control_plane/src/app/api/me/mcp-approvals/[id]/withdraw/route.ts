/**
 * POST /api/me/mcp-approvals/{id}/withdraw → gateway
 * `POST /me/mcp-approvals/{id}/withdraw` (task 6229).
 *
 * The gateway withdraws the row only when it belongs to the member of the
 * session (R5). This hop sends no body. It sends the id as one encoded path
 * segment, so an id cannot add a segment.
 */
import { NextResponse } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function POST(
  _req: Request,
  ctx: { params: Promise<{ id: string }> },
): Promise<Response> {
  const { id } = await ctx.params;
  try {
    return await proxyToGateway(`/me/mcp-approvals/${encodeURIComponent(id)}/withdraw`, {
      method: "POST",
    });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
