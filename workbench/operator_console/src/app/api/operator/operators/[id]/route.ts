import { updateOperator } from "@/lib/console";
import { proxyToConsole, readJsonBody } from "@/lib/route";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ id: string }> };

// PATCH /api/operator/operators/{id} → Console PATCH /operators/{id}.
// Changes a role or a status, with an optional reason. Admin only.
//
// ⚠️ **`status: "deactivated"` seals. Nothing deletes the row** (D63). The row
// stays so the person's `control_audit` history stays readable, and removing it
// would orphan the audit trail that naming them was for.
export async function PATCH(
  request: Request,
  ctx: Ctx,
): Promise<Response> {
  const { id } = await ctx.params;
  const body = await readJsonBody(request);
  return proxyToConsole((d) => updateOperator(id, body, d));
}
