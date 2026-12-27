/**
 * POST /api/agent-access/cloud-places — add the Claude cloud place of the
 * member (CLD-3b, `metorite_forge.md` §19.3). Same origin only. The rules are
 * in `../connections/relay.ts`.
 */
import type { NextRequest, NextResponse } from "next/server";
import { relayAddCloudPlace } from "../connections/relay";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<NextResponse> {
  return relayAddCloudPlace(req);
}
