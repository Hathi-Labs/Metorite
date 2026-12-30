/**
 * DELETE /api/me/whatsapp-link/{id} → gateway `DELETE /me/whatsapp-link/{id}`
 * (WS-59 WN-2 and WN-3).
 *
 * Spec: `project-docs/specs/proactive_reach.md` §20.4.
 *
 * Remove one linked phone of the signed-in member. The gateway checks that the
 * link is the member's own in the open organization, and answers 404 else.
 */
import { NextResponse, type NextRequest } from "next/server";

import { proxyToGateway } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

export async function DELETE(
  _req: NextRequest,
  { params }: { params: Promise<{ linkId: string }> },
): Promise<Response> {
  const { linkId } = await params;
  const refused = refuseUnsafePath([linkId]);
  if (refused) return refused;
  try {
    return await proxyToGateway(`/me/whatsapp-link/${encodeURIComponent(linkId)}`, { method: "DELETE" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
