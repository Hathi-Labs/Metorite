/**
 * GET /api/agent-guidance/effective?project_id= → gateway
 * `GET /agent-guidance/effective` (task 7329).
 *
 * The rules that an agent gets in one place, nearest first, with the built-in
 * rules last. No `project_id` is the whole organization. This hop forwards
 * the one key and keeps the status.
 */
import { NextResponse, type NextRequest } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest): Promise<Response> {
  const projectId = req.nextUrl.searchParams.get("project_id");
  const query = projectId ? `?${new URLSearchParams({ project_id: projectId })}` : "";
  try {
    return await proxyToGateway(`/agent-guidance/effective${query}`, { method: "GET" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
