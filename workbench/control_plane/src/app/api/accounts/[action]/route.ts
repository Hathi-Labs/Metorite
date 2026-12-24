/**
 * POST /api/accounts/{stash|switch|remove|signout-all} (MT-1k A2).
 *
 * - `stash {push_endpoint?}` keeps the active session in a slot, before "Add
 *   another account" sends the member to /signin. The new sign-in then
 *   replaces the active cookie, and the old account waits in its slot. With
 *   every slot full it overwrites the oldest one, and with a `push_endpoint`
 *   it first deletes that account's web push row of this browser, as that
 *   account (WS-66 PN-1, `forgetSlotDevice`).
 * - `switch {slot}` swaps the active session and the slot.
 * - `remove {slot, push_endpoint?}` forgets one other account. With a
 *   `push_endpoint`, it first deletes that account's web push row of this
 *   browser, as that account (WS-66 PN-1, `forgetSlotDevice`).
 * - `signout-all` empties every slot, and names every account it held, so the
 *   page can clear their chat namespaces before it signs the active one out.
 * - `push-status {push_endpoint?}` answers, for the active account and each
 *   other account, whether `PUSH_INTERRUPTS_ORGS` holds its org and whether
 *   it holds a web push row of this browser's endpoint. Each read goes AS
 *   that account (PUSH-ASK, `pushReachOf`).
 * - `push-enable {slot, subscription}` saves this browser's subscription for
 *   the account in a slot, AS that account (PUSH-ASK, `saveSlotDevice`). The
 *   active account saves through `/api/push/subscriptions`.
 *
 * All six need the flag, a same-origin request and a good active session
 * (`loadState`). None mints a token: each moves a token Auth.js issued.
 */
import { NextResponse, type NextRequest } from "next/server";
import {
  clearSlot,
  jsonBody,
  loadState,
  pushEndpointOf,
  setSession,
  setSlot,
  slotFromBody,
  slotOf,
  subscriptionOf,
} from "@/lib/accountsServer";
import { SLOT_COUNT, stashIndex } from "@/lib/accountSlots";
import { GATEWAY_URL, currentIdentity, gatewayFetch, headersActingAs } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();

/**
 * Delete the web push row of `endpoint` for the account in a slot, AS that
 * account (WS-66 PN-1). Two acts take a slot account off this browser:
 * "Remove from this browser" (`remove`) and a `stash` that overwrites the
 * oldest of the full slots.
 *
 * ⚠️ The second place this tier acts as an email that is not the active
 * session's. `GET /api/accounts` is the first, and its note gives the proof:
 * the slot holds a valid Auth.js session for that email, which `loadState`
 * verified with the session secret. The act is one DELETE of that member's
 * own row, so it can touch no other member and no other org.
 *
 * It never blocks the remove or the stash: the active session must still
 * resolve, the call has 3 seconds, and a refusal or a fault changes nothing.
 */
async function forgetSlotDevice(email: string, endpoint: string): Promise<void> {
  if (!(await currentIdentity())) return;
  try {
    await gatewayFetch(`${GATEWAY_URL}/push/subscriptions`, {
      method: "DELETE",
      headers: headersActingAs(email, { "Content-Type": "application/json" }),
      body: JSON.stringify({ endpoint }),
      signal: AbortSignal.timeout(3000),
    });
  } catch {
    /* the remove goes on */
  }
}

/**
 * The second lock of the two PUSH-ASK acts, as `GET /api/accounts` has it:
 * Auth.js's own reading of the session must name the account of the cookie
 * that `loadState` decoded.
 */
async function sameSession(email: string): Promise<boolean> {
  const me = await currentIdentity();
  return !!me && same(me.email, email);
}

/**
 * What one account's push reach is on this browser (PUSH-ASK, task 4960):
 * `interrupts` is the `interrupts` key of `GET /push/public-key`, and
 * `registered` is `POST /push/subscriptions/status` for `endpoint`. Both
 * read AS `email`, with the proof of `forgetSlotDevice`: the slot holds a
 * valid Auth.js session for that email. Each read is that member's own, so
 * it can see no other member and no other org. A refusal or a fault reads
 * false, and each call has 3 seconds.
 */
async function pushReachOf(email: string, endpoint: string | null): Promise<{ interrupts: boolean; registered: boolean }> {
  const off = { interrupts: false, registered: false };
  if (!(await currentIdentity())) return off;
  try {
    const key = await gatewayFetch(`${GATEWAY_URL}/push/public-key`, {
      headers: headersActingAs(email),
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!key.ok) return off;
    const interrupts = ((await key.json()) as { interrupts?: unknown }).interrupts === true;
    if (!interrupts || !endpoint) return { interrupts, registered: false };
    const res = await gatewayFetch(`${GATEWAY_URL}/push/subscriptions/status`, {
      method: "POST",
      headers: headersActingAs(email, { "Content-Type": "application/json" }),
      body: JSON.stringify({ endpoint }),
      signal: AbortSignal.timeout(3000),
    });
    if (!res.ok) return { interrupts, registered: false };
    return { interrupts, registered: ((await res.json()) as { registered?: unknown }).registered === true };
  } catch {
    return off;
  }
}

/**
 * Save this browser's subscription for the account in a slot, AS that
 * account (PUSH-ASK, task 4960). The third act of this tier as an email that
 * is not the active session's, with the proof of `forgetSlotDevice`. The act
 * is one save of that member's own row: the gateway takes the member and the
 * org from the identity, never from the body. Answers the gateway status.
 */
async function saveSlotDevice(email: string, subscription: Record<string, unknown>): Promise<number> {
  if (!(await currentIdentity())) return 401;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/push/subscriptions`, {
      method: "POST",
      headers: headersActingAs(email, { "Content-Type": "application/json" }),
      body: JSON.stringify(subscription),
      signal: AbortSignal.timeout(5000),
    });
    return res.status;
  } catch {
    return 502;
  }
}

export async function POST(
  req: NextRequest,
  { params }: { params: Promise<{ action: string }> },
): Promise<NextResponse> {
  const { action } = await params;
  const refused = refuseUnsafePath([action]);
  if (refused) return refused;
  const s = await loadState(req, { write: true });
  if (s instanceof NextResponse) return s;

  if (action === "stash") {
    const index = stashIndex(s.slots, s.account.email);
    const overwritten = s.slots[index];
    const endpoint = pushEndpointOf(await jsonBody(req));
    // WS-66 PN-1: with every slot full, the stash overwrites the oldest one,
    // and that account leaves this browser. Its push row of this browser goes
    // first, as that account. A slot of the ACTIVE email is the active
    // member's own, and an empty slot holds nobody: both are skipped.
    if (overwritten && endpoint && !same(overwritten.account.email, s.account.email)) {
      await forgetSlotDevice(overwritten.account.email, endpoint);
    }
    const res = NextResponse.json({ ok: true });
    setSlot(res, s, index, s.active.value, s.account.exp);
    return res;
  }

  if (action === "switch") {
    const index = await slotFromBody(req);
    const target = index === null ? null : s.slots[index];
    if (index === null || !target) {
      return NextResponse.json({ detail: "That account is no longer signed in here" }, { status: 409 });
    }
    const res = NextResponse.json({ ok: true, email: target.account.email });
    setSession(res, s, target.raw, target.account.exp);
    setSlot(res, s, index, s.active.value, s.account.exp);
    // Any other slot that holds either email is a leftover. Clear it, so one
    // account never sits in two slots.
    s.slots.forEach((o, i) => {
      if (!o || i === index) return;
      if (same(o.account.email, s.account.email) || same(o.account.email, target.account.email)) {
        clearSlot(res, s, i);
      }
    });
    return res;
  }

  if (action === "remove") {
    const body = await jsonBody(req);
    const index = slotOf(body);
    if (index === null) return NextResponse.json({ detail: "bad slot" }, { status: 400 });
    const target = s.slots[index];
    const endpoint = pushEndpointOf(body);
    // WS-66 PN-1: the removed account's push row of THIS browser goes first,
    // as that account. After the remove nothing can act for it any more. A
    // slot that is a leftover copy of the ACTIVE account is skipped: its row
    // is the active member's own, and the active member stays.
    if (target && endpoint && !same(target.account.email, s.account.email)) {
      await forgetSlotDevice(target.account.email, endpoint);
    }
    const res = NextResponse.json({ ok: true });
    clearSlot(res, s, index);
    return res;
  }

  if (action === "signout-all") {
    const emails = [s.account.email, ...s.slots.flatMap((o) => (o ? [o.account.email] : []))];
    const res = NextResponse.json({ ok: true, emails });
    for (let i = 0; i < SLOT_COUNT; i++) clearSlot(res, s, i);
    return res;
  }

  if (action === "push-status") {
    // PUSH-ASK: the active account first, then each other account once.
    if (!(await sameSession(s.account.email))) return NextResponse.json({ detail: "not signed in" }, { status: 401 });
    const endpoint = pushEndpointOf(await jsonBody(req));
    const seen = new Set([s.account.email.toLowerCase()]);
    const rows: { email: string; slot: number | null }[] = [{ email: s.account.email, slot: null }];
    s.slots.forEach((o, i) => {
      if (!o || seen.has(o.account.email.toLowerCase())) return;
      seen.add(o.account.email.toLowerCase());
      rows.push({ email: o.account.email, slot: i });
    });
    const reach = await Promise.all(rows.map((r) => pushReachOf(r.email, endpoint)));
    return NextResponse.json(
      { accounts: rows.map((r, i) => ({ ...r, ...reach[i] })) },
      { headers: { "Cache-Control": "no-store" } },
    );
  }

  if (action === "push-enable") {
    // PUSH-ASK: only an account in a slot, and never the active one, which
    // saves through `/api/push/subscriptions` as itself.
    if (!(await sameSession(s.account.email))) return NextResponse.json({ detail: "not signed in" }, { status: 401 });
    const body = await jsonBody(req);
    const index = slotOf(body);
    const target = index === null ? null : s.slots[index];
    if (index === null || !target || same(target.account.email, s.account.email)) {
      return NextResponse.json({ detail: "That account is no longer signed in here" }, { status: 409 });
    }
    const subscription = subscriptionOf(body);
    if (!subscription) return NextResponse.json({ detail: "bad subscription" }, { status: 400 });
    const status = await saveSlotDevice(target.account.email, subscription);
    return NextResponse.json({ ok: status >= 200 && status < 300 }, { status: status >= 200 && status < 300 ? 200 : status });
  }

  return NextResponse.json({ detail: "unknown action" }, { status: 404 });
}
