import { changeSeatTier } from "@/lib/console";
import { proxyToConsole, readJsonBody } from "@/lib/route";

export const dynamic = "force-dynamic";

// POST /api/operator/seats/tier → Console POST /registry/seats/tier (PLN-5b).
// Body {org_slug, member_email, seat_tier}. The Console decides whether the move
// applies now or waits, and it refuses at the cap. Its audit row names the
// operator of the session, so no field of the body names an actor.
export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  return proxyToConsole((d) => changeSeatTier(body, d));
}
