/**
 * GET and PUT /api/me/reach/pause → gateway `/reach/pause` (WS-59 NDG-6).
 *
 * Spec: `project-docs/specs/proactive_reach.md` §19.4.
 *
 * The pause of the signed-in member's own nudges. A PUT sends `{length}`: the
 * name of a length, or null to resume. The gateway takes the member from the
 * session only (R11), computes the end, and refuses any other key.
 */
import { NextResponse, type NextRequest } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

/** `{"length":"tomorrow"}` is the longest body. */
const MAX_BODY = 256;

export async function GET(): Promise<Response> {
  try {
    return await proxyToGateway("/reach/pause");
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}

export async function PUT(req: NextRequest): Promise<Response> {
  const body = await req.text();
  if (body.length > MAX_BODY) {
    return NextResponse.json({ detail: "The body is too large." }, { status: 413 });
  }
  try {
    return await proxyToGateway("/reach/pause", { method: "PUT", body: body || "null" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
