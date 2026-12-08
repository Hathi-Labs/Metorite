"use client";

/**
 * One card of the app store (STORE-1, task 5573). Every section draws its
 * cards with this frame, so the store has one card look.
 *
 * The card: an icon, a name that wraps to two lines, one description line,
 * a publisher badge and one main action. The description line cuts with an
 * ellipsis, and `OverflowTip` shows it whole. The name wraps, so a long name
 * such as "Purchase orders for the second warehouse" stays readable.
 *
 * `body` is the top half (icon, name and line). The Installed section wraps
 * it in the link of the app, and the other sections draw it in a `div`.
 */
import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import OverflowTip from "@/components/ui/OverflowTip";
import { PUBLISHER_LABEL, type Publisher } from "./appStore";

/** The outline of a card. `here` marks the app the member is in. */
export function storeCardFrame(here = false): string {
  return `flex h-full flex-col gap-2 rounded-lg border px-3 py-2.5 tech-transition ${
    here ? "border-primary/40 bg-primary/10" : "border-border hover:border-primary/30 hover:bg-secondary"
  }`;
}

/** The icon, the name in two lines at most, and the one line under it. */
export function StoreCardBody({ icon, name, line, padEnd = false }: { icon: string; name: string; line: string; padEnd?: boolean }) {
  return (
    <span className={`flex min-w-0 items-start gap-3 ${padEnd ? "pr-7" : ""}`}>
      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
        <Icon name={icon} size={16} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col">
        <span data-store-name="" className="line-clamp-2 break-words text-sm font-medium leading-snug text-foreground">
          {name}
        </span>
        {line ? (
          <OverflowTip text={line} className="block text-xs leading-snug text-muted-foreground" />
        ) : (
          // Keep the line's height, so a card with no description lines up with its row.
          <span aria-hidden="true" className="block text-xs leading-snug">&nbsp;</span>
        )}
      </span>
    </span>
  );
}

/** The foot: the publisher badge, then the one action at the end. */
export function StoreCardFoot({ publisher, children }: { publisher: Publisher; children?: ReactNode }) {
  return (
    <span className="mt-auto flex min-h-7 flex-wrap items-center justify-between gap-x-2 gap-y-1">
      <Badge tone={publisher === "aroh" ? "primary" : "neutral"} size="xs">
        {PUBLISHER_LABEL[publisher]}
      </Badge>
      {children}
    </span>
  );
}
