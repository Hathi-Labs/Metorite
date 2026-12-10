"use client";

/** The mark of a provider: one letter in a tile. Shared by the account card and the mailbox row. */

import { PROVIDER_NAME } from "../lib/calendarConnections";
import type { Provider } from "../lib/calendarConnections";

export function ProviderMark({ provider, small = false }: { provider: Provider; small?: boolean }) {
  return (
    <span
      aria-hidden
      className={`flex shrink-0 items-center justify-center rounded-md bg-secondary font-semibold text-foreground ${
        small ? "h-6 w-6 text-xs" : "h-9 w-9 text-sm"
      }`}
    >
      {PROVIDER_NAME[provider].charAt(0)}
    </span>
  );
}
