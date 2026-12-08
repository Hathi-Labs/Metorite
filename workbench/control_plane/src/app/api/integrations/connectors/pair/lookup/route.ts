/**
 * POST /api/integrations/connectors/pair/lookup (LNK-4). It relays to
 * POST /integrations/connectors/pair/lookup on the gateway. See `../relay.ts`.
 */
import { NextRequest, NextResponse } from "next/server";

import { relayPair } from "../relay";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<NextResponse> {
  return relayPair(req, "lookup");
}
