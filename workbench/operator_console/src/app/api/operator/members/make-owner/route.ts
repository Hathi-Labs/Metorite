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
//   2. Gateway `.../members/{email}/make-owner?check=true`: the tenant
//      plane's no-write check (review P1). It runs the gate, the act list
//      and the member rules of the write. Any refusal or no answer stops the
//      route, and NOTHING has changed on either plane. Without this step, a
//      tenant refusal after the Console write left the planes split for good.
//   3. Console `POST /registry/members/make-owner`: the registry plane. It
//      refuses a person who is not an active or invited member (409). A
//      refusal stops the route, and the tenant write is not called.
//   4. Gateway `POST .../members/{email}/make-owner`: the tenant write. It
//      adds `owner` to the roles the member holds.
//
// The one split left: the check passed, the Console wrote, and the tenant
// write then failed (a 5xx, no answer, or a change between the check and the
// write). The answer then says so plainly, with `split: true`, and the roster
// keeps the button on that row, so the operator presses again at once. Both
// halves are idempotent, so the repeat finishes the job.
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
  checkTenantOwner,
  makeTenantOwner,
  tenantDoorConfigured,
  TenantDoorUnconfigured,
} from "@/lib/tenantDoor";
import { brand } from "@/lib/brand";
import { mayMakeOwner, readMakeOwnerRequest } from "@/lib/makeOwner";
import { OWN_REFUSAL } from "@/lib/memberRemove";
import { askTicket, withTicket } from "@/lib/operatorTicket";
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

    // 2 — the tenant check. A refusal stops here, with nothing written.
    let check;
    try {
      check = await checkTenantOwner(slug, email);
    } catch (e) {
      if (e instanceof TenantDoorUnconfigured) throw e;
      check = {
        status: 502,
        body: JSON.stringify({ detail: "the gateway did not answer" }),
      };
    }
    if (check.status !== 200) {
      const checkBody = readBody(check.body);
      return json(check.status >= 500 ? 502 : check.status, {
        error:
          `the app cannot make ${email} an owner (${check.status}: ` +
          `${tenantReason(checkBody)}). Nothing was changed on the Console ` +
          `or in the app.`,
        refused_by: "tenant",
        tenant: checkBody,
      });
    }

    // 3 — the ticket of the tenant write, then the registry plane. A refusal of
    // either one stops here, with nothing written.
    const asked = await askTicket(
      { org_slug: slug, act: "member_make_owner", target: email },
      d,
    );
    if (!asked.ok) return own(asked.status, { error: asked.error });
    let registry;
    try {
      registry = await makeRegistryOwner({ org_slug: slug, member_email: email }, d);
    } catch (e) {
      await asked.ticket.close("failed");
      throw e;
    }
    if (registry.status !== 200) {
      await asked.ticket.close("failed");
      return relay(registry);
    }

    // 4 — the tenant write.
    let tenant;
    try {
      tenant = await withTicket(asked.ticket, (...door) =>
        makeTenantOwner(slug, email, ...door),
      );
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
          `the Console made ${email} a billing owner, but the app did not ` +
          `give the owner role (${tenant.status}: ${tenantReason(tenantBody)}). ` +
          `The two planes differ now. Press Make owner on this row again now: ` +
          `a repeat is safe. After a reload this row reads owner and the ` +
          `button is gone.`,
        refused_by: "tenant",
        split: true,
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
