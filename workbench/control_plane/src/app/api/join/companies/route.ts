/**
 * GET /api/join/companies: the companies that the signed-in person can join by
 * the mail domain (SGN-4d-1, task 7269). `lib/signinJoin.ts` holds the call.
 *
 * It takes nothing from the browser. `answer` is `choose`, `none`,
 * `sign-in-again`, `off` or `could-not-check`. The last one is a 503, so a fault
 * never reads as "no company". No component calls this before SGN-4d-2.
 */
import { NextResponse, type NextRequest } from "next/server";
import { unauthenticated } from "@/lib/gateway";
import { COULD_NOT_CHECK, companiesToJoin, joinSession } from "@/lib/signinJoin";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest): Promise<NextResponse> {
  const who = await joinSession(req);
  if (!who) return unauthenticated();
  const said = await companiesToJoin(who);
  return NextResponse.json(said, {
    status: said.answer === COULD_NOT_CHECK ? 503 : 200,
    headers: { "Cache-Control": "no-store" },
  });
}
