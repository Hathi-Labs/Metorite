/**
 * DELETE /api/agent-access/cloud-places/[id] — remove one cloud place of the
 * member (CLD-3b). Same origin only. The rules are in
 * `../../connections/relay.ts`.
 */
import type { NextRequest, NextResponse } from "next/server";
import { CLOUD_PLACES, relayRevoke } from "../../connections/relay";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

export async function DELETE(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
): Promise<NextResponse> {
  const { id } = await params;
  const refused = refuseUnsafePath([id]);
  if (refused) return refused;
  return relayRevoke(req, CLOUD_PLACES, id);
}
