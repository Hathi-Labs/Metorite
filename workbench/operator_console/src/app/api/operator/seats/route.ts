// POST /api/operator/seats — seat one person by email. Body {org_slug,
// plan_slug, email}.
//
// On Metorite, and for any plan but Core, this is Console `POST
// /billing/seats` and nothing else. The Console 409s at the cap with a
// buy-more payload, relayed verbatim.
//
// ⚠️ **On the Aroh brand, a Core seat also makes the person a member (task
// 6348).** Ishaan seated a person on an Aroh company on 2026-12-15. The
// Console wrote the seat, and the person still saw the no-company screen of
// the app: a seat is not a membership, and an Aroh box has sign-in resolve
// off. The order is the contract, and `route.test.ts` pins it:
//
//   0. The tenant door must be configured. If it is not, the route answers
//      503 and touches NOTHING. A seat with no membership is the bug.
//   1. Console `POST /billing/seats`: the cap and the seat. It goes first, so
//      a refusal at the cap writes nothing anywhere. Its `seat` says whether
//      this call took the seat.
//   2. Gateway `POST /internal/operator/organizations/{slug}/members`: the
//      tenant plane, through the one member writer of the in-app invite. The
//      person is `active`, so the next sign-in or "check again" lets them
//      in. On a refusal, the route gives back the seat that step 1 took, and
//      only that seat.
//   3. Console `POST /registry/members`: the registry roster, so the Console
//      lists the person. The person can already sign in, so a failure here
//      is reported beside a 200 and is safe to retry.
//
// The org is the PAGE's org, sent as `org_slug`, the subject every operator
// route already takes. The credentials stay server-side (R5).

import {
  addRegistryMember,
  assignSeat,
  ConsoleUnconfigured,
  releaseSeat,
} from "@/lib/console";
import {
  addTenantMember,
  tenantDoorConfigured,
  TenantDoorUnconfigured,
} from "@/lib/tenantDoor";
import { brand } from "@/lib/brand";
import {
  askTicket,
  inTime,
  refusedTicket,
  withTicket,
  type Ticket,
} from "@/lib/operatorTicket";
import { seatAddsMember } from "@/lib/seatAssign";
import { gate, json, readJsonBody, relay } from "@/lib/route";

export const dynamic = "force-dynamic";

const DOOR_UNCONFIGURED =
  "this console cannot make the person a member of the app: the gateway " +
  "operator door is not configured (the gateway URL, internal token and " +
  "operator-door token in the console's server env). Nothing was changed.";

function readBody(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function str(v: unknown): string {
  return typeof v === "string" ? v.trim() : "";
}

/** The words of a gateway refusal, for the operator's sentence.
 *
 * The caller adds the full stop and says what became of the seat. So the
 * gateway's own last full stop goes, and so does its "Nothing was changed":
 * this route may have given a seat back, which is a change. */
function tenantReason(body: unknown): string {
  const detail =
    body && typeof body === "object" ? (body as { detail?: unknown }).detail : body;
  let words = "";
  if (typeof detail === "string") words = detail;
  else if (detail && typeof detail === "object") {
    const m = (detail as { message?: unknown }).message;
    if (typeof m === "string") words = m;
  }
  words = words
    .replace(/\s*Nothing was changed\.?\s*$/i, "")
    .replace(/[\s.]+$/, "");
  return words || "no reason was given";
}

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  const d = { authToken: admitted.authToken };

  const raw = await readJsonBody(request);
  const body = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const slug = str(body.org_slug);
  const plan = str(body.plan_slug);
  const email = str(body.email).toLowerCase();

  // Metorite, or a plan that is not Core: the seat alone, as before.
  if (!seatAddsMember(brand().key, plan)) {
    try {
      return relay(await assignSeat(body, d));
    } catch (e) {
      if (e instanceof ConsoleUnconfigured) {
        return json(503, { error: "customer console is not configured" });
      }
      throw e;
    }
  }

  if (!slug) return json(400, { error: "org_slug is required. Nothing was changed." });
  if (!email.includes("@")) {
    return json(400, { error: "type the person's email address. Nothing was changed." });
  }

  // 0 — fail closed before any upstream call.
  if (!tenantDoorConfigured()) return json(503, { error: DOOR_UNCONFIGURED });

  try {
    // The ticket of the tenant act, when the flag is on. It comes before the
    // seat, so a refusal writes nothing.
    const ask = { org_slug: slug, act: "member_add", target: email } as const;
    const asked = await askTicket(ask, d);
    if (!asked.ok) return json(asked.status, { error: asked.error });

    // 1 — the cap and the seat.
    let seated;
    try {
      seated = await assignSeat({ org_slug: slug, plan_slug: plan, email }, d);
    } catch (e) {
      await asked.ticket.close("failed");
      throw e;
    }
    if (seated.status !== 200) {
      await asked.ticket.close("failed");
      return relay(seated);
    }
    const seat = readBody(seated.body) as { seat?: unknown } | null;
    // Fail closed: only an explicit "allocated" says this call took the seat.
    // A missing field (an older Console) keeps the seat on a refusal.
    const tookSeat = seat?.seat === "allocated";

    // 2 — the tenant plane. The door is idempotent, so a gateway that does
    // not answer (a throw or a 5xx) gets one retry. After that the result is
    // UNKNOWN: the gateway may have made the member, or a second press may
    // rely on this seat. So the seat stays, and only a clear 4xx refusal,
    // or a ticket that the gateway refused at each try, gives it back.
    const callDoor = async (ticket: Ticket): Promise<{ status: number; body: string }> => {
      try {
        return await withTicket(ticket, (...door) => addTenantMember(slug, email, ...door));
      } catch (e) {
        if (e instanceof TenantDoorUnconfigured) throw e;
        return { status: 502, body: JSON.stringify({ detail: "the gateway did not answer" }) };
      }
    };
    let tenant = await callDoor(asked.ticket);
    // Did each try end at the ticket? Then nothing happened in the app.
    let notDone = refusedTicket(readBody(tenant.body));
    if (tenant.status >= 500) {
      // 🔴 The first try can have made the member. So a retry whose TICKET is
      // refused says nothing about the member, and the seat stays.
      const again = await askTicket(ask, d);
      if (again.ok) {
        const second = await callDoor(again.ticket);
        if (!refusedTicket(readBody(second.body))) {
          tenant = second;
          notDone = false;
        }
      }
    }
    const member = readBody(tenant.body);
    if (tenant.status >= 500 && !notDone) {
      return json(502, {
        error:
          `the app did not confirm that ${email} is a member: ${tenantReason(member)}. ` +
          "The seat stays. Press Assign seat again: a repeat is safe.",
        refused_by: "tenant",
        tenant: member,
      });
    }
    if (tenant.status !== 200) {
      let given: string;
      if (tookSeat) {
        // The Console can be the part that is down, and then this call fails too.
        const back = await inTime(
          releaseSeat({ org_slug: slug, plan_slug: plan, email }, d),
        ).catch(() => null);
        given =
          back?.status === 200
            ? " The seat was given back."
            : ` The seat could not be given back (${back?.status ?? "no answer"}). Release it below.`;
      } else {
        given = " They keep the seat they already held.";
      }
      return json(tenant.status === 409 || tenant.status === 404 ? tenant.status : 502, {
        error: `the app did not make ${email} a member: ${tenantReason(member)}.${given}`,
        refused_by: "tenant",
        tenant: member,
      });
    }

    // 3 — the registry roster. The person can already sign in.
    let registry: unknown;
    try {
      const reg = await addRegistryMember({ org_slug: slug, member_email: email }, d);
      registry =
        reg.status === 200
          ? readBody(reg.body)
          : { error: `the Console roster answered ${reg.status}`, detail: readBody(reg.body) };
    } catch (e) {
      if (e instanceof ConsoleUnconfigured) throw e;
      registry = { error: "the Console roster did not answer" };
    }

    return json(200, {
      assigned: true,
      plan_slug: plan,
      seat: tookSeat ? "allocated" : "already_held",
      member,
      registry,
    });
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) {
      return json(503, { error: "customer console is not configured" });
    }
    if (e instanceof TenantDoorUnconfigured) {
      return json(503, { error: DOOR_UNCONFIGURED });
    }
    throw e;
  }
}
