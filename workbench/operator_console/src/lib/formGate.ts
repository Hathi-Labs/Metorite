// The first steps of both form routes (task 5900). SERVER-SIDE ONLY.
//
//   0. The tenant door must be configured, or 503 with nothing touched.
//   1. Console `GET /operators/session`: the caller's rank, BEFORE the tenant
//      door, because that door trusts this console's token for every caller.

import { readOperatorSession, type Deps } from "./console";
import { mayCloseForm, parseBody } from "./formClose";
import { OWN_REFUSAL } from "./memberRemove";
import { json, relay } from "./route";
import { tenantDoorConfigured } from "./tenantDoor";
import { readWhoami } from "./whoami";
import { plain } from "./plain";

export const DOOR_UNCONFIGURED =
  plain("the gateway operator door is not configured — set the gateway URL, " +
  "internal token and operator-door token in the console's server env. " +
  "Nothing was changed.");

/** A refusal of this console itself, marked so the page names it right. */
export function own(status: number, error: string): Response {
  return json(status, { error, refused_by: OWN_REFUSAL });
}

/** The caller's session for the Console and the person, or the refusal. The
 *  route calls `gate()` first and passes the session that it admitted. */
export async function formCaller(
  authToken: string | undefined,
): Promise<{ ok: true; deps: Deps; staff: string } | { ok: false; refusal: Response }> {
  if (!tenantDoorConfigured()) return { ok: false, refusal: own(503, DOOR_UNCONFIGURED) };
  const deps: Deps = { authToken };
  const session = await readOperatorSession(deps);
  if (session.status !== 200) return { ok: false, refusal: relay(session) };
  const who = readWhoami(parseBody(session.body));
  if (who === null) {
    return {
      ok: false,
      refusal: own(502, "the Console's session read gave a shape this console cannot read"),
    };
  }
  const refusal = mayCloseForm(who);
  return refusal === null
    ? { ok: true, deps, staff: who.actor ?? "break-glass" }
    : { ok: false, refusal: own(403, refusal) };
}
