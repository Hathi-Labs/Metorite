/**
 * PUT /api/integrations/github/app/repos/{repoId} — turn the issues of one
 * repository on or off, and pick its intake project (WS-SF SF-7a, task 4380).
 *
 * Spec: `project-docs/specs/software_factory.md` §4.2 "The opt-in". The rules,
 * each with a case in `../route.test.ts`:
 *
 * 1. **Same origin only.** A write that another site sends gets 403.
 * 2. **The id is digits.** No other text reaches the gateway path.
 * 3. **Two body keys go upstream**, and no other: `issues_enabled` and
 *    `intake_project_id`. The org and the member come from the session (R5).
 */
import { NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/accountsServer";
import { requireIdentity } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";
import { refuseRepoCall, relayRepoCall } from "@/lib/githubReposBff";

export const dynamic = "force-dynamic";

const REPO_ID = /^[1-9][0-9]{0,18}$/;
const MAX_PROJECT_ID = 64;

export async function PUT(
  req: NextRequest,
  ctx: { params: Promise<{ repoId: string }> },
): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  if (!sameOrigin(req)) return refuseRepoCall("cross_origin", 403);
  const { repoId } = await ctx.params;
  const refused = refuseUnsafePath([repoId]);
  if (refused) return refused;
  if (!REPO_ID.test(repoId)) return refuseRepoCall("Repository not found", 404);

  const sent = (await req.json().catch(() => null)) as
    | { issues_enabled?: unknown; intake_project_id?: unknown }
    | null;
  const intake = sent?.intake_project_id ?? null;
  if (
    typeof sent?.issues_enabled !== "boolean" ||
    (intake !== null && (typeof intake !== "string" || intake.length > MAX_PROJECT_ID))
  ) {
    return refuseRepoCall("bad_request", 400);
  }
  const body = {
    issues_enabled: sent.issues_enabled,
    ...(intake ? { intake_project_id: intake } : {}),
  };
  return relayRepoCall(
    `/integrations/github/app/repos/${repoId}`,
    { method: "PUT", body: JSON.stringify(body) },
    (answer) => typeof (answer as { repo_id?: unknown } | null)?.repo_id === "number",
  );
}
