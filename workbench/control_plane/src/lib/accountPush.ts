/**
 * The push column of the account switcher (PUSH-ASK, task 4960,
 * `calendar_events_reminders.md` §10.5 item 3).
 *
 * One browser holds ONE web push subscription, and each account of the
 * switcher needs its own row of it at the gateway. So the menu shows, for
 * each account, whether this browser gets that account's pushes, with
 * "Turn on" beside an account that does not.
 *
 * - `fetchPushReach` reads `POST /api/accounts/push-status`. The server reads
 *   each account AS that account, with the proof of the slot's own session
 *   (`app/api/accounts/[action]/route.ts`). No identity goes in the body.
 * - `turnOnFor` runs `enablePush`, the one enable path of OB-8 and My
 *   Profile. For an account in a slot it passes `saveForSlot`, so the save
 *   goes AS that account, and the member does not switch.
 * - `pushRowOf` is the one rule of what a row shows.
 *
 * The column draws only while `PUSH_INTERRUPTS_ORGS` holds the account's org:
 * the `interrupts` key that the server reads for each account.
 *
 * Fence: `accountPush.test.ts`, `app/api/accounts/route.test.ts` and
 * `lib/shell/shellAccount.test.ts`.
 */
import { otherAccountsStay } from "@/lib/accountSwitch";
import {
  enablePush,
  type EnableResult,
  type PushSupport,
  type SaveSubscription,
} from "@/lib/push";

/** One account's push reach on this browser, as `push-status` answers it. */
export interface PushReach {
  email: string;
  /** The slot of an account that is not active. Null for the active one. */
  slot: number | null;
  /** `PUSH_INTERRUPTS_ORGS` holds the account's org. */
  interrupts: boolean;
  /** The account holds a row of this browser's endpoint. */
  registered: boolean;
}

/**
 * What one row shows. `hidden`: no push column (the flag is off, or this
 * browser cannot take push). `on`: this browser gets the pushes. `off`:
 * "Turn on". `blocked`: the browser refused the permission, so no button can
 * ask again.
 */
export type PushRow = "hidden" | "on" | "off" | "blocked";

export function pushRowOf(
  reach: PushReach | undefined,
  support: PushSupport,
  permission: NotificationPermission | "unsupported",
): PushRow {
  if (!reach || !reach.interrupts) return "hidden";
  if (support !== "supported" || permission === "unsupported") return "hidden";
  if (reach.registered && permission === "granted") return "on";
  if (permission === "denied") return "blocked";
  return "off";
}

/** The reach of `email` in `list`. Case and spaces do not count. */
export function reachFor(list: readonly PushReach[] | null, email: string): PushReach | undefined {
  const want = email.trim().toLowerCase();
  return list?.find((r) => r.email.trim().toLowerCase() === want);
}

function reachOf(raw: unknown): PushReach | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.email !== "string" || !r.email) return null;
  const slot = typeof r.slot === "number" && Number.isInteger(r.slot) ? r.slot : null;
  return { email: r.email, slot, interrupts: r.interrupts === true, registered: r.registered === true };
}

/**
 * The push reach of each account, or null when the read failed or the
 * switcher is off. `endpoint` is this browser's own (`thisDeviceEndpoint`),
 * or null when it holds no subscription.
 */
export async function fetchPushReach(endpoint: string | null): Promise<PushReach[] | null> {
  try {
    const res = await fetch("/api/accounts/push-status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(endpoint ? { push_endpoint: endpoint } : {}),
      cache: "no-store",
    });
    if (!res.ok) return null;
    const body = (await res.json()) as { accounts?: unknown };
    if (!Array.isArray(body.accounts)) return null;
    return body.accounts.flatMap((a) => {
      const r = reachOf(a);
      return r ? [r] : [];
    });
  } catch {
    return null;
  }
}

/** The save step of `enablePush` for the account in `slot`, AS that account. */
export function saveForSlot(slot: number): SaveSubscription {
  return (subscription) =>
    fetch("/api/accounts/push-enable", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slot, subscription }),
    });
}

/**
 * Turn push on for one account on this browser. **Call it from a click
 * handler only**: `enablePush` is its first call, so the tap still counts
 * when the browser asks (`lib/push.ts` module note). The active account
 * (`slot` null) saves as itself. Another account saves through its slot.
 */
export function turnOnFor(slot: number | null): Promise<EnableResult> {
  return slot === null ? enablePush(otherAccountsStay) : enablePush(otherAccountsStay, saveForSlot(slot));
}
