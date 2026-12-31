// The ticket of one act at the gateway door — SERVER-SIDE ONLY. (OPC-ID-6)
//
// `operator_signin_and_record.md` §4.3. The two tokens of the door name nobody.
// So this app asks the Console for a ticket with the person's session, sends it
// with the act, and then tells the Console what came of the act.
//
// `GATEWAY_OPERATOR_TICKET` is the flag of the gateway too:
//
//   off      no ask, no header and no record. Each route works as before.
//   report   an ask that fails is logged, and the act goes on with no ticket.
//   require  an ask that fails stops the act, before the first write.
//
// 🔴 One ticket is for ONE try. A second try with the same ticket gets a 403
// from the gateway, and a route can read that as "the act did not happen".

import {
  askOperatorTicket,
  closeOperatorTicket,
  ConsoleUnconfigured,
  type ConsoleResult,
  type Deps,
} from "./console";

export type TicketAsk = {
  org_slug: string;
  act:
    | "purge"
    | "rename"
    | "form_close"
    | "member_add"
    | "member_remove"
    | "member_make_owner"
    | "organization_provision";
  /** The member or the form. Empty when the act is on the customer itself. */
  target?: string;
  /** Exactly what the gateway gets: the new name, the reason or the mode. */
  value?: string;
  /** The name of a form, for the record. */
  label?: string;
};

export type TicketResult = "done" | "failed" | "unconfirmed";

export type Ticket = {
  /** Undefined with the flag off, and in `report` after an ask that failed. */
  token?: string;
  /** Tell the Console what came of it. False when the Console did not take it.
   *  It never throws, because the act is over. */
  close: (result: TicketResult) => Promise<boolean>;
};

export type Asked =
  | { ok: true; ticket: Ticket }
  | { ok: false; status: number; error: string };

const MODES = ["off", "report", "require"];
//: The act waits behind the ask and the close, so a slow Console must not hold it.
const DEADLINE_MS = 5_000;
const NOTHING = "Nothing was changed.";
const NO_TICKET: Ticket = { close: async () => true };

const refused = (status: number, error: string): Asked => ({ ok: false, status, error });

/** Ask for the ticket of one try. Call it BEFORE the first write of the act. */
export async function askTicket(ask: TicketAsk, d: Deps): Promise<Asked> {
  const mode = (process.env.GATEWAY_OPERATOR_TICKET ?? "").trim().toLowerCase() || "off";
  if (!MODES.includes(mode)) {
    return refused(503, `GATEWAY_OPERATOR_TICKET holds an unknown value. ${NOTHING}`);
  }
  if (mode === "off") return { ok: true, ticket: NO_TICKET };

  let status: number | null = null;
  try {
    const answer = await inTime(askOperatorTicket(ask, d));
    status = answer?.status ?? null;
    const ticket = answer?.status === 200 ? read(answer) : null;
    if (ticket !== null) {
      return { ok: true, ticket: { token: ticket.token, close: closer(ticket.record, d) } };
    }
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) throw e;
  }
  console.warn(`operator_ticket.not_asked act=${ask.act} mode=${mode} status=${status ?? "none"}`);
  if (mode === "report") return { ok: true, ticket: NO_TICKET };
  if (status === 403) {
    return refused(403, `Your role, or your admin window, does not allow this act. ${NOTHING}`);
  }
  if (status === 401) return refused(401, `Your sign-in is over. Sign in again. ${NOTHING}`);
  if (status === 404) return refused(404, `The Console does not know this customer. ${NOTHING}`);
  if (status === 422) {
    return refused(422, `The Console did not accept the name, the reason or the person. ${NOTHING}`);
  }
  if (status === 503) return refused(503, `The Console is busy. ${NOTHING} Try again.`);
  return refused(502, `The Console did not record who asks for this act. ${NOTHING}`);
}

/** Run ONE try of an act with its ticket, and close the ticket with the result.
 *  With no ticket it is the plain call. */
export async function withTicket(
  ticket: Ticket,
  call: (...door: [] | [{ ticket: string }]) => Promise<ConsoleResult>,
): Promise<ConsoleResult> {
  if (ticket.token === undefined) return call();
  let answer: ConsoleResult;
  try {
    answer = await call({ ticket: ticket.token });
  } catch (e) {
    await ticket.close("unconfirmed");
    throw e;
  }
  await ticket.close(resultOf(answer));
  return answer;
}

/** Did the gateway refuse the TICKET, and not the act? */
export function refusedTicket(body: unknown): boolean {
  const reason = (body as { detail?: { reason?: unknown } | null } | null)?.detail?.reason;
  return typeof reason === "string" && reason.startsWith("ticket_");
}

function resultOf({ status, body }: ConsoleResult): TicketResult {
  if (status === 200) return "done";
  // The gateway refuses a ticket before the act, also with a 503.
  if (refusedTicket(parse(body))) return "failed";
  // A 5xx or a timeout can come from a proxy, after the gateway did the act.
  return status >= 400 && status < 500 && status !== 408 ? "failed" : "unconfirmed";
}

function parse(body: string): unknown {
  try {
    return JSON.parse(body);
  } catch {
    return null;
  }
}

function read(answer: ConsoleResult): { record: string; token: string } | null {
  const { record, ticket } = (parse(answer.body) ?? {}) as Record<string, unknown>;
  return typeof record === "string" && typeof ticket === "string" && record && ticket
    ? { record, token: ticket }
    : null;
}

/** The answer, or null when it does not come in time. */
export async function inTime<T>(call: Promise<T>): Promise<T | null> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<null>((done) => {
    timer = setTimeout(() => done(null), DEADLINE_MS);
  });
  try {
    return await Promise.race([call, late]);
  } finally {
    clearTimeout(timer);
  }
}

function closer(record: string, d: Deps): Ticket["close"] {
  return async (result) => {
    const answer = await inTime(closeOperatorTicket({ record, result }, d)).catch(() => null);
    if (answer?.status === 200) return true;
    console.warn(`operator_ticket.not_closed record=${record} result=${result}`);
    return false;
  };
}
