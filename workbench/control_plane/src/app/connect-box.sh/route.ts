/**
 * GET /connect-box.sh. The one command that connects a fresh box (BOX-ON-0,
 * task 4779). Runbook: `docs/box_connect.md`, "Fresh box".
 *
 * ⚠️ PUBLIC (`proxy.ts`), because a fresh box has no session. It serves the
 * fixed text of this build (`lib/connectBoxScripts.ts`): no secret, no member
 * data and no value of the request. GET takes NO argument, and `force-static`
 * makes `next build` write the answer one time.
 */
import { connectBoxScript, scriptResponse } from "@/lib/connectBoxScripts";

export const dynamic = "force-static";

export function GET(): Response {
  return scriptResponse(connectBoxScript());
}
