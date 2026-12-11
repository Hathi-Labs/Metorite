/**
 * POST /api/chat/sessions/[sessionId]/supersede — remove the member's newest
 * turn and its replies, before its words move to a new chat (CO-19a,
 * `chat_organization.md` §7.3 and §7.4).
 *
 * The gateway route is the existing undo of an edit (`gateway/chat_supersede.py`).
 * The body passes on `superseded_id` only. The server names the member and the
 * org from the session (R5). The status passes through.
 *
 * The handler names its gateway path as a literal, so the chat parity fence
 * reads it (`tests/unit/_chat_parity_reader.py`).
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

export async function POST(
  req: NextRequest,
  { params }: { params: Promise<{ sessionId: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const { sessionId } = await params;
    const refused = refuseUnsafePath([sessionId]);
    if (refused) return refused;
    const body = (await req.json().catch(() => null)) as { superseded_id?: unknown } | null;
    const id = typeof body?.superseded_id === "string" ? body.superseded_id : "";
    if (!id) return NextResponse.json({ error: "superseded_id is required" }, { status: 400 });
    const headers = await gatewayHeaders();
    const res = await gatewayFetch(
      `${GATEWAY_URL}/chat/sessions/${encodeURIComponent(sessionId)}/supersede`,
      {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ superseded_id: id }),
        signal: AbortSignal.timeout(15_000),
      },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 503 });
  }
}
