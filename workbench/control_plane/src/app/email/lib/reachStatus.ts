/**
 * "Notify me" in the Rules UI (WS-59 RE-5 P1-4, and task 6997).
 *
 * The Rules UI reads `GET /api/email/rules/notify-channels` once. The action has two
 * channels: a notification on the member's phone or browser, and WhatsApp.
 * The action is in the list only when one of them is available. When none of
 * them can deliver yet, it shows disabled, with the step that turns it on.
 * Any other answer reads as not available.
 */
import { productName } from "@/lib/brand";
import type { RuleActionType } from "./types";

export interface ReachStatus {
  available: boolean;
  linked: boolean;
  /** The phone is linked, and the member did not say yes to messages yet (WN-1). */
  needsYes?: boolean;
  pushAvailable: boolean;
  pushDevice: boolean;
}

export const REACH_OFF: ReachStatus = {
  available: false, linked: false, pushAvailable: false, pushDevice: false,
};

/** The hint when the member has no device with notifications on. */
export const PUSH_FIRST = "Turn on notifications in My Profile first";

/** The hint on the disabled action. */
export const LINK_FIRST = "Link WhatsApp in My Profile first";

/** The hint for a linked phone with no yes. */
export const START_FIRST = `Send START to ${productName()} on WhatsApp first`;

/** The status of a response body. Anything else is not available. */
export function readReachStatus(status: number, body: unknown): ReachStatus {
  if (status !== 200 || !body || typeof body !== "object") return REACH_OFF;
  const b = body as Record<string, unknown>;
  const available = b.available === true;
  const pushAvailable = b.push_available === true;
  return {
    available,
    linked: available && b.linked === true,
    ...(available && b.whatsapp_needs_yes === true ? { needsYes: true } : {}),
    pushAvailable,
    pushDevice: pushAvailable && b.push_device === true,
  };
}

/** The channels for one mailbox. A shared mailbox has no push. */
export async function fetchReachStatus(accountId: string): Promise<ReachStatus> {
  try {
    const res = await fetch(
      `/api/email/rules/notify-channels?account_id=${encodeURIComponent(accountId)}`,
      { cache: "no-store" },
    );
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    return readReachStatus(res.status, body);
  } catch {
    return REACH_OFF;
  }
}

export interface ActionOption {
  type: RuleActionType;
  disabled: boolean;
  /** The text after the label, or null. */
  hint: string | null;
}

/** The channel of "Notify me", kept in the action's `label`. */
export type NotifyChannel = "push" | "normal" | "urgent";

/** The channel that a saved label means. An empty label is an old WhatsApp rule. */
export function notifyChannel(label: string | null | undefined): NotifyChannel {
  const l = (label ?? "").trim().toLowerCase();
  return l === "push" || l === "urgent" ? l : "normal";
}

/** The channel of a new "Notify me" action: a notification when it can go. */
export function defaultChannel(reach: ReachStatus): NotifyChannel {
  return reach.pushDevice || !reach.linked ? "push" : "normal";
}

/** The channels the member may pick. The one the action holds always stays. */
export function notifyChannels(reach: ReachStatus, current: NotifyChannel): NotifyChannel[] {
  return (["push", "normal", "urgent"] as const).filter(
    (c) => c === current || (c === "push" ? reach.pushDevice : reach.linked),
  );
}

/**
 * The options of one action's type list. NOTIFY_ME is left out when no
 * channel is available, and disabled when none can deliver yet. The type
 * that the action already holds always stays in the list, so the select
 * shows an existing rule as it is.
 */
export function actionOptions(
  types: readonly RuleActionType[],
  reach: ReachStatus,
  current: RuleActionType,
): ActionOption[] {
  const out: ActionOption[] = [];
  for (const type of types) {
    if (type !== "NOTIFY_ME" || current === "NOTIFY_ME") {
      out.push({ type, disabled: false, hint: null });
    } else if (reach.available || reach.pushAvailable) {
      const ready = reach.linked || reach.pushDevice;
      const hint = reach.pushAvailable ? PUSH_FIRST : reach.needsYes ? START_FIRST : LINK_FIRST;
      out.push({ type, disabled: !ready, hint: ready ? null : hint });
    }
  }
  return out;
}
