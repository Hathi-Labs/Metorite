// POST /api/operator/purge — destroy an organization, BOTH planes. (CP-2g)
//
// The one BFF route that touches two upstreams, in a fixed order the tests
// pin (`route.test.ts`):
//
//   0. Console `GET /operators/session` (and `GET /operators/elevate`): the
//      caller's rank. The gateway door trusts this console's token, so the
//      rank check must happen here, BEFORE any other call and before the
//      tenant act (H-313). ADMIN, with an open elevation window when the
//      Console requires one: the `/orgs/purge` row of the matrix.
//   1. Console `GET /orgs` — the AUTHORITY check: the org must already be
//      `deleted` on the lifecycle graph. `deleted` is terminal (nothing
//      transitions out of it), so the check cannot be invalidated between
//      here and step 3.
//   2. Gateway `DELETE /internal/operator/organizations/{slug}` — the tenant
//      plane. Idempotent (`already_absent` on a retry).
//   3. Console `POST /orgs/purge` — the registry plane; re-checks `deleted`
//      itself, strips personal data, tombstone-renames the slug.
//
// Tenant before registry, deliberately: the registry purge renames the slug,
// and the gateway door is addressed BY slug — the other order would strand
// the tenant data under a name nobody can type. A failure between 2 and 3
// leaves the Console row intact and the whole action retryable as-is.

import {
  listOrganizations,
  purgeOrgRegistry,
  readElevation,
  readOperatorSession,
} from "@/lib/console";
import { purgeTenantOrg, TenantDoorUnconfigured } from "@/lib/tenantDoor";
import { OWN_REFUSAL, type ElevationRead } from "@/lib/memberRemove";
import { mayPurgeOrg } from "@/lib/orgPurge";
import { REASON_MAX, typedReason } from "@/lib/reason";
import { askTicket, withTicket } from "@/lib/operatorTicket";
import { readWhoami } from "@/lib/whoami";
import { gate, json, readJsonBody, relay } from "@/lib/route";
import { ConsoleUnconfigured } from "@/lib/console";

export const dynamic = "force-dynamic";

// A body we can show: the parsed JSON, or the raw text when it is not JSON.
function readBody(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

// A refusal that is this route's own, marked as the member removal marks it.
function own(status: number, body: Record<string, unknown>): Response {
  return json(status, { ...body, refused_by: OWN_REFUSAL });
}

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  // ⚠️ The CALLER's session, forwarded to both Console calls. A purge is the
  // sharpest act this console has, so it is the last one that should reach
  // the Console as the shared break-glass token.
  const d = { authToken: admitted.authToken };

  const body = (await readJsonBody(request)) as {
    org_slug?: string;
    confirm?: string;
    accept_absent?: boolean;
    reason?: unknown;
  };
  const slug = (body.org_slug ?? "").trim();
  const confirm = (body.confirm ?? "").trim();
  if (!slug) return json(400, { error: "org_slug is required" });
  if (confirm !== slug) {
    return json(400, {
      error: "confirm must equal the organization slug, verbatim",
    });
  }
  // Here, because the Console reads it only AFTER the tenant data is gone.
  const reason = typedReason(body.reason);
  if ((reason.reason ?? "").length > REASON_MAX) {
    return json(400, { error: `the reason is ${REASON_MAX} letters at most` });
  }

  try {
    // 0 — the caller's rank, before anything else. Fail CLOSED.
    const session = await readOperatorSession(d);
    if (session.status !== 200) return relay(session);
    const who = readWhoami(readBody(session.body));
    if (who === null) {
      return own(502, {
        error: "the Console's session read gave a shape this console cannot read",
      });
    }
    let elevation: ElevationRead | null = null;
    if (who.method === "session") {
      const win = await readElevation(d);
      if (win.status !== 200) return relay(win);
      elevation = readBody(win.body) as ElevationRead;
    }
    const refusal = mayPurgeOrg(who, elevation);
    if (refusal !== null) return own(403, { error: refusal });

    // 1 — the authority check.
    const list = await listOrganizations(d);
    if (list.status !== 200) {
      return json(502, {
        error: `the Console's org list answered ${list.status}`,
        console: list.body,
      });
    }
    const orgs = (JSON.parse(list.body) as {
      organizations: { slug: string; status: string }[];
    }).organizations;
    const org = orgs.find((o) => o.slug === slug);
    if (!org) return json(404, { error: `no organization "${slug}"` });
    if (org.status !== "deleted") {
      return json(409, {
        error:
          `organization is "${org.status}"; purge is reachable only in ` +
          `"deleted". The path is: cancel access (opens the export window), ` +
          `then mark deleted, then purge.`,
      });
    }

    // 2 — the tenant plane.
    // The ticket closes before step 3, because the registry purge deletes it.
    const asked = await askTicket({ org_slug: slug, act: "purge" }, d);
    if (!asked.ok) return own(asked.status, { error: asked.error });
    const tenant = await withTicket(asked.ticket, (...door) => purgeTenantOrg(slug, ...door));
    if (tenant.status !== 200) {
      return json(502, {
        error:
          `the tenant purge answered ${tenant.status} — nothing was ` +
          `destroyed on the registry; fix the cause and run this again`,
        tenant: tenant.body,
      });
    }
    // `already_absent` is NOT unconditional success (review round 1, P1):
    // it is either the legitimate retry after a half-failed pair, or "this
    // console is pointed at a box that never held the org" — and finishing
    // the registry half in the second case would destroy the only record of
    // where the data actually lives. A human decides which it is: the UI
    // re-posts with accept_absent after its own explicit confirm.
    const tenantReceipt = JSON.parse(tenant.body) as {
      already_absent?: boolean;
    };
    if (tenantReceipt.already_absent && !body.accept_absent) {
      return json(409, {
        error:
          `the tenant plane reports NO organization "${slug}" — either a ` +
          `previous purge already destroyed it (finish by confirming), or ` +
          `this console is pointed at the wrong deployment (STOP and check ` +
          `org_placement before the registry record is lost)`,
        needs_accept_absent: true,
        tenant: tenantReceipt,
      });
    }

    // 3 — the registry plane.
    const registry = await purgeOrgRegistry({ org_slug: slug, confirm, ...reason }, d);
    if (registry.status !== 200) {
      return json(502, {
        error:
          `tenant data is destroyed but the registry purge answered ` +
          `${registry.status} — run this action again to finish ` +
          `(the tenant half answers already_absent on the retry)`,
        registry: registry.body,
      });
    }

    return json(200, {
      tenant: JSON.parse(tenant.body),
      registry: JSON.parse(registry.body),
    });
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) {
      return json(503, { error: "customer console is not configured" });
    }
    if (e instanceof TenantDoorUnconfigured) {
      return json(503, {
        error:
          "the gateway operator door is not configured — set the gateway " +
          "URL and operator-door token in the console's server env",
      });
    }
    throw e;
  }
}
