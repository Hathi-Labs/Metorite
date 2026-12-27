"use client";

// WS-20 WA-C4b (spec `whatsapp_message_manager.md` §12.4.2): the state of one
// number on the Numbers page. `lib/numberState.ts` holds each word and rule.

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";

import {
  CONNECT_AGAIN_HREF,
  CONNECT_AGAIN_LABEL,
  NEEDS_RECONNECT_LINE,
  numberState,
} from "../lib/numberState";
import type { WaAccount } from "../lib/types";

/** The words of a stored state (`numberState`). Never the stored word. */
export function SyncBadge({ account }: { account: WaAccount }) {
  const state = numberState(account);
  if (state.needsReconnect) {
    return (
      <Badge tone="warning" size="md">
        {state.label}
      </Badge>
    );
  }
  return (
    <span
      className={`inline-flex items-center gap-1 ${
        state.live ? "text-success" : "text-muted-foreground"
      }`}
    >
      {state.live ? <Icon name="Check" className="h-3 w-3" /> : null}
      {state.label}
    </span>
  );
}

/** WS-20 WA-C4b: Meta refused the sign-in of this number. It says what stops,
 *  what stays, and it opens the connect page. */
export function ReconnectNotice({ account }: { account: WaAccount }) {
  if (!numberState(account).needsReconnect) return null;
  return (
    <div className="mt-3 flex flex-col items-start gap-2 border-t border-border pt-3" data-wa-reconnect="">
      <p className="text-xs text-muted-foreground">{NEEDS_RECONNECT_LINE}</p>
      <Button variant="primary" size="sm" icon="RefreshCw" href={CONNECT_AGAIN_HREF}>
        {CONNECT_AGAIN_LABEL}
      </Button>
    </div>
  );
}
