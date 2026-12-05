"use client";

/**
 * The App Home inside its app (AH-6, task 5367, `navigation_shell.md`
 * §4.6.9b, D253).
 *
 * The owner, 2026-12-05: "Even when we have the dashboard for each app
 * showing, it'll be nice to at least show the side navigation for that
 * particular app." And: "name that particular sheet as a projects dashboard
 * or CRM dashboard".
 *
 * Two rules, held here once, so each app with a Home gets them:
 *
 * 1. **The Home is a view of its app's page.** The route `home.href` draws the
 *    page of the app pane, with the app bar, the side navigation and, on a
 *    phone, the drawer. The page shows the frame in its canvas while the
 *    address is `home.href` (`useAppHome`, `AppHomeCanvas`). So the Home
 *    route builds no layout of its own, and it cannot drop the navigation.
 * 2. **The member reads "<App> dashboard".** The frame's header says
 *    `dashboardName(app)`. The side navigation opens it from a first entry,
 *    `HOME_NAV_LABEL`, and "Open on" says the same word. Routes and code
 *    names stay `home`.
 *
 * Fence: `appHomeView.test.tsx`.
 */
import { useSession } from "next-auth/react";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import RailRow from "@/components/ui/RailRow";
import { PANES } from "@/lib/nav";
import { useAppHomeOn, useShellPrefs } from "@/lib/shell/shellPrefs";

import { HOME_NAV_ICON, HOME_NAV_LABEL, homeGate } from "./model";

// The words live in `model.ts`, so the frame reads them with no React import.
export { HOME_NAV_ICON, HOME_NAV_LABEL, dashboardName } from "./model";

/** The Home route of an app pane, or null when the pane has no Home. */
export function homeHrefOf(paneHref: string, panes: readonly { href: string; home?: { href: string } }[] = PANES): string | null {
  return panes.find((p) => p.href === paneHref)?.home?.href ?? null;
}

/** True when the address is the Home of the pane. A query does not count. */
export function isHomePath(pathname: string | null | undefined, homeHref: string | null): boolean {
  return Boolean(homeHref && pathname && pathname.replace(/\/+$/, "") === homeHref);
}

export interface AppHomeView {
  /** The Home route of the app, or null when it has none. */
  href: string | null;
  /** The address is the Home, so the page draws the frame in its canvas. */
  onHome: boolean;
  /** The side navigation draws the Dashboard entry: the Home is on for the org. */
  navEntry: boolean;
}

/**
 * What the page of an app pane needs to show its Home in its own layout.
 *
 * `navEntry` follows the gate of the Home (§4.6.6). With `APP_HOME_ORGS` off,
 * the navigation shows no Dashboard entry, and the Home itself sends the
 * member to the pane.
 */
export function useAppHome(paneHref: string): AppHomeView {
  const pathname = usePathname();
  const shell = useShellPrefs();
  const appHome = useAppHomeOn();
  const { loading: accessLoading } = useAccess();
  const { status } = useSession();
  const href = homeHrefOf(paneHref);
  const gate = homeGate({
    enabled: shell.enabled,
    answered: shell.answered,
    appHome,
    settling: accessLoading || status === "loading",
  });
  return { href, onHome: isHomePath(pathname, href), navEntry: href !== null && gate === "on" };
}

/**
 * The canvas of the app page while the Home shows: the frame scrolls in the
 * place of the app's work area, beside the side navigation.
 */
export function AppHomeCanvas({ children }: { children: ReactNode }) {
  return (
    <div data-app-home-canvas="" className="min-h-0 min-w-0 flex-1 overflow-y-auto p-3 sm:p-4">
      {children}
    </div>
  );
}

/**
 * The first entry of an app's side navigation: "Dashboard". One `RailRow`
 * (AGENTS.md rule 12), so each app draws the entry with the same words, icon
 * and selected state. The app decides where a press goes.
 */
export function HomeNavRow({ selected, onSelect }: { selected: boolean; onSelect: () => void }) {
  return (
    <div data-home-nav="" className="mb-2">
      <RailRow
        label={HOME_NAV_LABEL}
        selected={selected}
        icon={<Icon name={HOME_NAV_ICON} className="h-4 w-4 shrink-0" />}
        buttonProps={{ "aria-current": selected ? "page" : undefined }}
        onSelect={onSelect}
      />
    </div>
  );
}
