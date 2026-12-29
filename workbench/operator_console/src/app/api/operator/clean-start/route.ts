import { cleanStart } from "@/lib/console";
import { proxyToConsole, readJsonBody } from "@/lib/route";

export const dynamic = "force-dynamic";

// POST /api/operator/clean-start → Console POST /orgs/clean-start (OPC-8). Admin
// only, and the Console checks it. The answer is one row for each customer.
export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  return proxyToConsole((d) => cleanStart(body, d));
}
