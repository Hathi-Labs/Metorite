import { updateOperatorScope } from "@/lib/console";
import { proxyToConsole, readJsonBody } from "@/lib/route";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ id: string }> };

// PATCH /api/operator/operators/{id}/scope → Console PATCH /operators/{id}/scope.
// Gives a person all customers, or only these. The Console holds each guard.
export async function PATCH(request: Request, ctx: Ctx): Promise<Response> {
  const { id } = await ctx.params;
  const body = await readJsonBody(request);
  return proxyToConsole((d) => updateOperatorScope(id, body, d));
}
