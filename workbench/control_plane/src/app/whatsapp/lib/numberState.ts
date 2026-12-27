// WS-20 WA-C4b (spec `whatsapp_message_manager.md` §12.4.2): what the Numbers
// page says about the state of a number. Pure, so a test reaches every state
// with no DOM. A stored word such as `reauth_needed` never reaches the screen.

import type { WaAccount } from "./types";

export const NEEDS_RECONNECT_LABEL = "Needs reconnect";
export const NEEDS_RECONNECT_LINE =
  "WhatsApp no longer accepts the sign-in for this number. New messages may not arrive and you " +
  "can't send. Connect it again to continue. Your chats stay.";
export const CONNECT_AGAIN_LABEL = "Connect again";
export const CONNECT_AGAIN_HREF = "/whatsapp/connect";

export interface NumberState {
  /** The words for the member. Never the stored word. */
  label: string;
  /** Meta delivers live messages: the green check. */
  live: boolean;
  /** Meta refused the sign-in: the badge, the line and the button. */
  needsReconnect: boolean;
}

/** Meta accepted a number that reads `importing`, but nothing proved yet that its
 *  live messages arrive (§12.3 F6). `idle` is the default of the column. So each
 *  one reads "Connected" with no green check, and only `live` reads "Live". */
const LABEL: Record<string, string> = {
  live: "Live",
  importing: "Connected",
  idle: "Connected",
  disconnected: "Disconnected",
  error: "Last sync failed",
};

export function numberState(account: Pick<WaAccount, "sync_status" | "needs_reconnect">): NumberState {
  if (account.needs_reconnect) {
    return { label: NEEDS_RECONNECT_LABEL, live: false, needsReconnect: true };
  }
  const status = account.sync_status || "idle";
  const label = Object.hasOwn(LABEL, status) ? LABEL[status] : "State not known";
  return { label, live: status === "live", needsReconnect: false };
}
