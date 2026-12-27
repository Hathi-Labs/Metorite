/**
 * GET /foreman/<name>. The installer of the Foreman for Linux and macOS, the one
 * for Windows, and the program that both download (FORGE-8b, task 6829).
 *
 * ⚠️ PUBLIC (`proxy.ts`), because the terminal of a person has no session. It
 * serves the fixed text of this build (`lib/foremanInstallFiles.ts`): no secret,
 * no member data and no value of the request. `name` must be on the fixed
 * allow-list (`lib/foremanInstallNames.ts`), `dynamicParams = false` makes any
 * other name a 404, and `force-static` makes `next build` write each answer.
 */
import { foremanInstallResponse } from "@/lib/foremanInstallFiles";
import { FOREMAN_INSTALL_NAMES } from "@/lib/foremanInstallNames";

export const dynamic = "force-static";
export const dynamicParams = false;

export function generateStaticParams(): { name: string }[] {
  return FOREMAN_INSTALL_NAMES.map((name) => ({ name }));
}

export async function GET(_req: Request, ctx: { params: Promise<{ name: string }> }): Promise<Response> {
  const { name } = await ctx.params;
  return foremanInstallResponse(name);
}
