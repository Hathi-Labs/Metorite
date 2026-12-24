/**
 * GET /machine-health/<name>. The five files that a box fetches to report its
 * health (MCAP-5a, task 5122). The copy command of the Connect a box dialog
 * names these paths (`MACHINE_HEALTH_SOURCE_PATH`).
 *
 * ⚠️ PUBLIC (`proxy.ts`), because a fresh box has no session. It serves the
 * fixed text of this build (`lib/machineHealthFiles.ts`): no secret, no member
 * data and no value of the request. `name` must be on the fixed allow-list
 * (`lib/machineHealthNames.ts`), `dynamicParams = false` makes any other name a
 * 404, and `force-static` makes `next build` write each answer one time.
 */
import { machineHealthResponse } from "@/lib/machineHealthFiles";
import { MACHINE_HEALTH_NAMES } from "@/lib/machineHealthNames";

export const dynamic = "force-static";
export const dynamicParams = false;

export function generateStaticParams(): { name: string }[] {
  return MACHINE_HEALTH_NAMES.map((name) => ({ name }));
}

export async function GET(_req: Request, ctx: { params: Promise<{ name: string }> }): Promise<Response> {
  const { name } = await ctx.params;
  return machineHealthResponse(name);
}
