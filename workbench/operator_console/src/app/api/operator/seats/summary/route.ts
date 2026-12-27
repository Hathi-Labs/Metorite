import { billingSummary } from "@/lib/console";
import { proxyToConsole } from "@/lib/route";

export const dynamic = "force-dynamic";

// GET /api/operator/seats/summary?org_slug=… → Console GET /billing/summary
// (PLN-5b). The customer page reads the seats again with it after a seat write.
// A reload of the page would drop the words that say what the write did.
export async function GET(request: Request): Promise<Response> {
  const slug = new URL(request.url).searchParams.get("org_slug") ?? "";
  return proxyToConsole((d) => billingSummary(slug, d));
}
