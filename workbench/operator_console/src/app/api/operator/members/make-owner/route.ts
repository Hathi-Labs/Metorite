// POST /api/operator/members/make-owner — make one member an owner, BOTH
// planes. Task 6438 (AROH-OPS "Make owner").
//
// Body {org_slug, email, confirm}, where confirm must equal the email
// verbatim. The act ADDS an owner: it never demotes or removes anybody. The
// order is the contract, and `route.test.ts` pins it:
//
//   0. The Aroh brand only, and the tenant door must be configured. Else the
//      route answers 403 or 503 and touches NOTHING. On Metorite the gateway
//      leaves the act off, so a Console-only owner would be a half-done act.
//   1. Console `GET /operators/session`: the caller's rank (EDITOR). The
//      gateway door trusts this console's token, so the rank check must
//      happen here, BEFORE any write.
//   2. Console `POST /registry/members/make-owner`: the registry plane. It
//      refuses a person who is not an active or invited member (409). A
//      refusal stops the route, and the tenant plane is not called.
//   3. Gateway `POST /internal/operator/organizations/{slug}/members/{email}
//      /make-owner`: the tenant plane. It adds `owner` to the roles the
//      member holds. Both halves are idempotent, so after a tenant failure
//      the same press again finishes the job.
//
// The answer carries both results, `registry` and `tenant`. A refusal that is
// this route's own carries `refused_by: "operator-console"`, and a gateway
// refusal carries `refused_by: "tenant"` (`memberRemove.refusedBy`).

import {
  ConsoleUnconfigured,
  makeRegistryOwner,
  readOperatorSession,
} from "@/lib/console";
import {
  makeTenantOwner,
  tenantDoorConfigured,
  TenantDoorUnconfigured,
} from "@/lib/tenantDoor";
import { brand } from "@/lib/brand";
import { mayMakeOwner, readMakeOwnerRequest } from "@/lib/makeOwner";
import { OWN_REFUSAL } from "@/lib/memberRemove";
import { readWhoami } from "@/lib/whoami";
import { gate, json, readJsonBody, relay } from "@/lib/route";

export const dynamic = "force-dynamic";

const DOOR_UNCONFIGURED =
  "the gateway operator door is not configured — set the gateway URL, " +
  "internal token and operator-door token in the console's server env. " +
  "Nothing was changed.";

const NOT_AROH =
  "Make owner is an Aroh act. On this brand the customer's own admin gives " +
  "roles in the app. Nothing was changed.";

function readBody(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function own(status: number, body: Record<string, unknown>): Response {
  return json(status, { ...body, refused_by: OWN_REFUSAL });
}

/** The words of a gateway refusal, for the operator's sentence. */
function tenantReason(body: unknown): string {
  const detail =
    body && typeof body === "object" ? (body as { detail?: unknown }).detail : body;
  if (typeof detail === "string" && detail) return detail;
  if (detail && typeof detail === "object") {
    const m = (detail as { message?: unknown }).message;
    if (typeof m === "string" && m) return m;
  }
  return "no reason was given";
}

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  // The CALLER's session, forwarded to every Console call, so the audit row
  // names a person.
  const d = { authToken: admitted.authToken };

  const parsed = readMakeOwnerRequest(await readJsonBody(request));
  if (!parsed.ok) return own(400, { error: parsed.error });
  const { slug, email } = parsed.req;

  // 0 — fail closed before any upstream call.
  if (brand().key !== "aroh") return own(403, { error: NOT_AROH });
  if (!tenantDoorConfigured()) return own(503, { error: DOOR_UNCONFIGURED });

  try {
    // 1 — the caller's rank.
    const session = await readOperatorSession(d);
    if (session.status !== 200) return relay(session);
    const who = readWhoami(readBody(session.body));
    if (who === null) {
      return own(502, {
        error: "the Console's session read gave a shape this console cannot read",
      });
    }
    const refusal = mayMakeOwner(who);
    if (refusal !== null) return own(403, { error: refusal });

    // 2 — the registry plane. A refusal stops here, with nothing written.
    const registry = await makeRegistryOwner(
      { org_slug: slug, member_email: email },
      d,
    );
    if (registry.status !== 200) return relay(registry);

    // 3 — the tenant plane.
    let tenant;
    try {
      tenant = await makeTenantOwner(slug, email);
    } catch (e) {
      if (e instanceof TenantDoorUnconfigured) throw e;
      tenant = {
        status: 502,
        body: JSON.stringify({ detail: "the gateway did not answer" }),
      };
    }
    const tenantBody = readBody(tenant.body);
    if (tenant.status !== 200) {
      return json(tenant.status >= 500 ? 502 : tenant.status, {
        error:
          `the Console made ${email} a billing owner, but the app answered ` +
          `${tenant.status}: ${tenantReason(tenantBody)}. The app role did not ` +
          `change. Press Make owner again when the app can take it: a repeat ` +
          `is safe.`,
        refused_by: "tenant",
        registry: readBody(registry.body),
        tenant: tenantBody,
      });
    }

    return json(200, { registry: readBody(registry.body), tenant: tenantBody });
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) {
      return own(503, { error: "customer console is not configured" });
    }
    if (e instanceof TenantDoorUnconfigured) {
      return own(503, { error: DOOR_UNCONFIGURED });
    }
    throw e;
  }
}
