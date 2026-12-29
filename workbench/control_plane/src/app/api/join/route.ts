/**
 * POST /api/join: the press on **Join** (SGN-4d-1, task 7269).
 * `lib/signinJoin.ts` holds the call.
 *
 * The browser sends `company` and nothing else. The address, the name and the
 * proof come from the session token, so any other field of the body is dropped.
 * `join` is one word of the gateway, `off` or `could-not-check` (a 503). No
 * component calls this before SGN-4d-2.
 */
import { NextResponse, type NextRequest } from "next/server";
import { jsonBody, sameOrigin } from "@/lib/accountsServer";
import { unauthenticated } from "@/lib/gateway";
import { COULD_NOT_CHECK, joinCompany, joinSession } from "@/lib/signinJoin";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest): Promise<NextResponse> {
  if (!sameOrigin(req)) return NextResponse.json({ detail: "cross-origin" }, { status: 403 });
  const who = await joinSession(req);
  if (!who) return unauthenticated();
  const { company } = await jsonBody(req);
  // The bound of the gateway (`JoinRequest.company`).
  if (typeof company !== "string" || !company.trim() || company.length > 64) {
    return NextResponse.json({ detail: "company is missing" }, { status: 400 });
  }
  const said = await joinCompany(who, company.trim());
  return NextResponse.json(said, {
    status: said.join === COULD_NOT_CHECK ? 503 : 200,
    headers: { "Cache-Control": "no-store" },
  });
}
