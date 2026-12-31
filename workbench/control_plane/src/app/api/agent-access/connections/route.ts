/**
 * GET /api/agent-access/connections — the member's own live agent connections
 * (WS-55 EA-4b). The rules are in `./relay.ts`. `task_id` or `project_id` names
 * the work of a start (rule 5).
 */
import type { NextRequest, NextResponse } from "next/server";
import { relayList } from "./relay";

export const dynamic = "force-dynamic";

export async function GET(req?: NextRequest): Promise<NextResponse> {
  return relayList("/agent-access/connections", req?.nextUrl.searchParams);
}
