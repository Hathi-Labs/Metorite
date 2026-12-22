"use client";

/**
 * One card of the app store (STORE-1, task 5573). Every section draws its
 * cards with this frame, so the store has one card look.
 *
 * The card: a logo, a name that wraps to two lines, the purpose of the app
 * in two lines, a publisher badge and one main action. The name and the
 * purpose wrap, so a long name such as "Purchase orders for the second
 * warehouse" stays readable.
 *
 * `StoreCardLogo` is the ONE logo slot of the store. A Studio package with a
 * logo (STU-LOGO, task 5588) draws `PackageLogo`, the AI-made or uploaded
 * picture, at the size of the slot, while the shell fact `studio_logo` is
 * on. Each other card draws its icon, as before. With `STUDIO_LOGO_ORGS` off
 * the fact is off, so a stamp kept from an earlier flip draws nothing and
 * reads nothing (PR 4774 review P3), and the store draws as on main.
 * Fence: `appStoreRender.test.ts`.
 *
 * `StoreCardBody` is the top half (logo, name and purpose). The Installed section wraps
 * it in the link of the app, and the other sections draw it in a `div`.
 */
import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import { PackageLogo } from "@/components/studio/PackageLogo";
import Badge from "@/components/ui/Badge";
import { useStudioLogoOn } from "@/lib/shell/shellPrefs";
import { PUBLISHER_LABEL, type Publisher, type StoreLogo } from "./appStore";

/** The outline of a card. `here` marks the app the member is in. */
export function storeCardFrame(here = false): string {
  return `flex h-full flex-col gap-2 rounded-lg border px-3 py-2.5 tech-transition ${
    here ? "border-primary/40 bg-primary/10" : "border-border hover:border-primary/30 hover:bg-secondary"
  }`;
}

/**
 * The logo slot. Each card of the store draws its logo here, and nowhere
 * else. A package with a logo draws `PackageLogo` in the 32 px of the slot
 * (`size-8!` over the 36 px of its `md` size), and a picture that fails to
 * load gives way to the same icon tile (task 5588).
 */
export function StoreCardLogo({ icon, logo, name }: { icon: string; logo?: StoreLogo; name?: string }) {
  const logoOn = useStudioLogoOn();
  if (logo && logoOn) {
    return (
      <span data-store-logo="" className="mt-0.5 flex shrink-0">
        <PackageLogo pkg={logo.pkg} stamp={logo.stamp} name={name ?? ""} size="md" icon={icon}
          tile="border-transparent bg-secondary text-muted-foreground" className="size-8!" />
      </span>
    );
  }
  return (
    <span data-store-logo="" className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
      <Icon name={icon} size={16} />
    </span>
  );
}

/** The logo, the name in two lines at most, and the purpose in two lines at most. */
export function StoreCardBody({ icon, name, line, padEnd = false, logo }: {
  icon: string; name: string; line: string; padEnd?: boolean; logo?: StoreLogo;
}) {
  return (
    <span className={`flex min-w-0 items-start gap-3 ${padEnd ? "pr-7" : ""}`}>
      <StoreCardLogo icon={icon} logo={logo} name={name} />
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span data-store-name="" className="line-clamp-2 break-words text-sm font-medium leading-snug text-foreground">
          {name}
        </span>
        {/* Two lines, kept even when empty, so the cards of a row line up (M1). */}
        <span data-store-purpose="" className="line-clamp-2 min-h-[2lh] break-words text-xs leading-snug text-muted-foreground">
          {line}
        </span>
      </span>
    </span>
  );
}

/**
 * The foot: the publisher badge and the state of an app of the member (such
 * as "Draft"), then the one action at the end. The state never takes the
 * place of the purpose (STORE-1 review, P1-1).
 */
export function StoreCardFoot({ publisher, state, children }: { publisher: Publisher; state?: string; children?: ReactNode }) {
  return (
    <span className="mt-auto flex min-h-7 flex-wrap items-center justify-between gap-x-2 gap-y-1">
      <span className="flex min-w-0 items-center gap-1.5">
        <Badge tone={publisher === "aroh" ? "primary" : "neutral"} size="xs">
          {PUBLISHER_LABEL[publisher]}
        </Badge>
        {state && <span data-store-state="" className="text-[11px] text-muted-foreground">{state}</span>}
      </span>
      {children}
    </span>
  );
}
