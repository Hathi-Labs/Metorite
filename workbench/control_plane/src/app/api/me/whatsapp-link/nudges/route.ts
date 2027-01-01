/**
 * PUT /api/me/whatsapp-link/nudges → gateway `PUT /me/whatsapp-link/nudges`
 * (WS-59 WN-1 and WN-3).
 *
 * Spec: `project-docs/specs/proactive_reach.md` §20.3.
 *
 * The yes or the no of the signed-in member to the WhatsApp messages that the
 * product starts. The body is `{nudges}` and names no member and no phone: the
 * gateway takes both from the session (R11).
 */
import { NextResponse, type NextRequest } from "next/server";

import { proxyToGateway } from "@/lib/gateway";

export const dynamic = "force-dynamic";

/** `{"nudges":false}` is the longest body. */
const MAX_BODY = 64;

export async function PUT(req: NextRequest): Promise<Response> {
  const body = await req.text();
  if (body.length > MAX_BODY) {
    return NextResponse.json({ detail: "The body is too large." }, { status: 413 });
  }
  try {
    return await proxyToGateway("/me/whatsapp-link/nudges", { method: "PUT", body: body || "null" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
