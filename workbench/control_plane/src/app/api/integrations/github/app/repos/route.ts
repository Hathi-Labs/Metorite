/**
 * GET /api/integrations/github/app/repos — the repositories of the GitHub App
 * installation, with their settings (WS-SF SF-7a, task 4380).
 *
 * Spec: `project-docs/specs/software_factory.md` §4.2. The gateway route
 * (`GET /integrations/github/app/repos`) needs `integrations:manage`. With the
 * flag off it answers 404, and so does this route. Fence: `route.test.ts`.
 */
import { NextResponse } from "next/server";
import { requireIdentity } from "@/lib/gateway";
import { asRepoList } from "@/lib/githubRepos";
import { relayRepoCall } from "@/lib/githubReposBff";

export const dynamic = "force-dynamic";

export async function GET(): Promise<NextResponse> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  return relayRepoCall(
    "/integrations/github/app/repos",
    { method: "GET" },
    (body) => asRepoList(body) !== null,
  );
}
