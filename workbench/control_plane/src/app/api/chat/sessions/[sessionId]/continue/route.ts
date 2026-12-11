/**
 * POST /api/chat/sessions/[sessionId]/continue — open a fresh chat that
 * continues a held chat (`one_assistant_context.md` §9, WT-2).
 *
 * The gateway answers 200 with `{session_id, text}`, 404 while the switch is
 * off or the chat is not open to the member, 409 when the chat holds no message
 * the member typed, and 503 on a fault. The server names the member, the org
 * and the words (R5). The status passes through.
 *
 * CO-19a (`chat_organization.md` §7.4): a body `{"mode": "move"}` asks for the
 * move. This route passes on that one field and nothing else. Any other body
 * goes on as no body, so WT-2 is unchanged.
 */
import { NextRequest, NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, requireIdentity, gatewayFetch } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

/** True when the browser asked for the move. Any other body is WT-2. */
async function asksMove(req: NextRequest): Promise<boolean> {
  try {
    const body = (await req.json()) as { mode?: unknown } | null;
    return !!body && typeof body === "object" && body.mode === "move";
  } catch {
    return false;
  }
}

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
    const move = await asksMove(req);
    const headers = await gatewayHeaders();
    const res = await gatewayFetch(
      `${GATEWAY_URL}/chat/sessions/${encodeURIComponent(sessionId)}/continue`,
      move
        ? {
          method: "POST",
          headers: { ...headers, "Content-Type": "application/json" },
          body: JSON.stringify({ mode: "move" }),
          signal: AbortSignal.timeout(15_000),
        }
        : {
          method: "POST",
          headers,
          signal: AbortSignal.timeout(15_000),
        },
    );
    const data = await res.json().catch(() => ({}));
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 503 });
  }
}
