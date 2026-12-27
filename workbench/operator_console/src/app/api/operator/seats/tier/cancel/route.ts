import { cancelSeatTierChange } from "@/lib/console";
import { proxyToConsole, readJsonBody } from "@/lib/route";

export const dynamic = "force-dynamic";

// POST /api/operator/seats/tier/cancel → Console POST /registry/seats/tier/cancel
// (PLN-5b). Body {org_slug, member_email}. The member keeps the present seat.
export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  return proxyToConsole((d) => cancelSeatTierChange(body, d));
}
