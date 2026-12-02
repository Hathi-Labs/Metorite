"use client";

/**
 * The offer after a tap on a phone number (CRM-X10a, spec section 21.7).
 * `CallTap` carries the tap from a phone link to the record page, so no
 * prop passes through the panels. A list cell has no provider, and its link
 * dials as before.
 */

import { createContext, useContext } from "react";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { OFFER_LABEL, offerLine } from "../lib/callOffer";

export const CallTap = createContext<((phone: string) => void) | null>(null);

/** The tap handler of the record page, or null outside one. */
export function useCallTap() {
  return useContext(CallTap);
}

export default function CallOffer({
  phone,
  onLog,
  onDismiss,
}: {
  phone: string;
  onLog: () => void;
  onDismiss: () => void;
}) {
  return (
    <div
      role="status"
      data-call-offer=""
      className="flex shrink-0 items-center gap-2 border-b border-border bg-secondary px-4 py-2"
    >
      <Icon name="Phone" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
      <span className="min-w-0 flex-1 truncate text-xs text-foreground">{offerLine(phone)}</span>
      <Button size="sm" onClick={onLog}>
        {OFFER_LABEL}
      </Button>
      <button
        onClick={onDismiss}
        className="rounded p-1 text-muted-foreground tech-transition hover:text-foreground"
        aria-label="Dismiss"
      >
        <Icon name="X" className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
