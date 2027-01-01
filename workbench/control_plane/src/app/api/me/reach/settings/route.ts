/**
 * GET and PUT /api/me/reach/settings → gateway `/reach/settings` (WS-59 WN-3).
 *
 * Spec: `project-docs/specs/proactive_reach.md` §20.4.
 *
 * The settings of the signed-in member for the messages that the product starts.
 * A PUT sends only the keys that change, and null gives back the default. The
 * gateway takes the member from the session only (R11) and refuses any other key.
 */
import { NextResponse, type NextRequest } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

/** Each group with a channel, and each other key, stay under this. */
const MAX_BODY = 1_024;

export async function GET(): Promise<Response> {
  try {
    return await proxyToGateway("/reach/settings");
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
    return await proxyToGateway("/reach/settings", { method: "PUT", body: body || "null" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
