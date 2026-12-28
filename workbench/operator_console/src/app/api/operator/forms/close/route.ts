// POST /api/operator/forms/close — take one public form off the forms host
// (task 5900). Body {org_slug, form_id, reason}.
//
// The order is the contract, and `route.test.ts` pins it:
//
//   0–1. `lib/formGate.ts`: the door is configured, and the caller is an
//        admin. The gateway door trusts this console's token for everyone.
//   2.   The gateway says what the form is now. Its name goes into the audit
//        rows, and never a name from the browser. A form that is down already
//        ends here, so a repeat writes no row.
//   3.   Console `asked`: who, which form and why, BEFORE the act. With no such
//        row, nothing happens.
//   4.   The gateway closes the form.
//   5.   Console `closed`, `not_closed` or `unconfirmed`.
//
// 🔴 **A lost answer is not a "no".** When step 4 gives no answer, or a 5xx,
// the route reads the state again. It says "closed" or "still up" only when the
// gateway says so, and "we could not confirm it" in each other case.

import { ConsoleUnconfigured, recordFormTakedown } from "@/lib/console";
import {
  NOT_RECORDED,
  parseBody,
  readCloseRequest,
  readState,
  STILL_UP,
  UNCONFIRMED,
  type FormState,
} from "@/lib/formClose";
import { DOOR_UNCONFIGURED, formCaller, own } from "@/lib/formGate";
import { askTicket } from "@/lib/operatorTicket";
import { gate, json, readJsonBody } from "@/lib/route";
import { closeTenantForm, readTenantForm, TenantDoorUnconfigured } from "@/lib/tenantDoor";

export const dynamic = "force-dynamic";

type Step = "asked" | "closed" | "not_closed" | "unconfirmed";

/** The word of a ticket for each end. The Console then writes the same row. */
const RESULT = { closed: "done", not_closed: "failed", unconfirmed: "unconfirmed" } as const;

/** The state that the gateway gives, or null when it gives none. */
async function stateOf(slug: string, formId: string): Promise<FormState | null> {
  try {
    const now = await readTenantForm(slug, formId);
    return now.status === 200 ? readState(parseBody(now.body)) : null;
  } catch (e) {
    if (e instanceof TenantDoorUnconfigured) throw e;
    return null;
  }
}

export async function POST(request: Request): Promise<Response> {
  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  try {
    const caller = await formCaller(admitted.authToken);
    if (!caller.ok) return caller.refusal;
    const parsed = readCloseRequest(await readJsonBody(request));
    if (!parsed.ok) return own(400, parsed.error);
    const { slug, formId, reason } = parsed.req;

    // 2 — what the form is now.
    const first = await readTenantForm(slug, formId);
    const before = first.status === 200 ? readState(parseBody(first.body)) : null;
    if (before === null) {
      return json(first.status === 200 ? 502 : first.status, {
        error: "the gateway did not give this form. Nothing was changed.",
        refused_by: "tenant",
        tenant: parseBody(first.body),
      });
    }
    if (!before.up) return json(200, { form: before.form, already_closed: true, recorded: true });

    // With a ticket, its ask IS the row `asked`, and its close is the end row.
    const asked = await askTicket(
      { org_slug: slug, act: "form_close", target: formId, value: reason, label: before.form },
      caller.deps,
    );
    if (!asked.ok) return own(asked.status, asked.error);
    const { ticket } = asked;
    const record = async (step: Step): Promise<boolean> => {
      if (ticket.token !== undefined) {
        return step === "asked" || ticket.close(RESULT[step]);
      }
      try {
        const body = { org_slug: slug, form_id: formId, form: before.form, reason, step };
        return (await recordFormTakedown(body, caller.deps)).status === 200;
      } catch (e) {
        if (e instanceof ConsoleUnconfigured) throw e;
        return false;
      }
    };

    // 3 — who and why, before the act.
    if (!(await record("asked"))) return own(502, NOT_RECORDED);

    // 4 — the act.
    let status: number | null = null;
    let said: unknown = null;
    try {
      const door = ticket.token === undefined ? [] : [{ ticket: ticket.token }];
      const closed = await closeTenantForm(slug, formId, reason, caller.staff, ...door);
      status = closed.status;
      said = parseBody(closed.body);
    } catch {
      status = null;
    }
    if (status !== 200 && (status === null || status >= 500)) {
      // The answer is lost, and the form can be down.
      const now = await stateOf(slug, formId);
      if (now === null) {
        await record("unconfirmed");
        return json(502, { error: UNCONFIRMED, unconfirmed: true });
      }
      if (now.up) {
        await record("not_closed");
        return json(502, { error: STILL_UP, refused_by: "tenant" });
      }
      status = 200;
    }
    if (status !== 200) {
      await record("not_closed");
      return json(status, {
        error: `the gateway answered ${status}. The form is NOT closed.`,
        refused_by: "tenant",
        tenant: said,
      });
    }
    // Another operator closed it a moment ago, so this act changed nothing.
    if ((said as { already_closed?: unknown } | null)?.already_closed === true) {
      // The old rows get no second end. A ticket must have an end.
      if (ticket.token !== undefined) await record("closed");
      return json(200, { form: before.form, already_closed: true, recorded: true });
    }
    // 5 — the form is down. A lost row here costs no name: `asked` has it.
    return json(200, { form: before.form, already_closed: false, recorded: await record("closed") });
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) return own(503, "customer console is not configured");
    if (e instanceof TenantDoorUnconfigured) return own(503, DOOR_UNCONFIGURED);
    throw e;
  }
}
