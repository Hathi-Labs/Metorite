/**
 * The last route of each app with a Home, kept in this browser per ACCOUNT
 * (AH-1, `navigation_shell.md` §4.6.5). "Where I left off" opens it.
 *
 * Pure, with no React, so `lib/sessions.ts` can clear it on sign-out without
 * importing the sidebar.
 *
 * The rules:
 *
 * - **One key per account,** `cc-app-last-route:<email>|<organizationId>`,
 *   the scope of `chatScope` in `lib/sessions.ts`. Two members on one browser
 *   never read each other's routes.
 * - **A sign-out clears it** with the chat caches and the shell layout,
 *   through the same two functions (`clearSignedOutAccount`,
 *   `clearAccountNamespaces`).
 * - **It keeps a route of a pane with a Home, and never the Home itself.**
 *   "Where I left off" must never open the Home (`paneOpenHref`).
 * - It holds paths only: no query, and never a tenant row.
 *
 * Fence: `lastRoute.test.ts` and `nav.test.ts`.
 */
import type { NavPane } from "@/lib/nav";

import { clearAccountKeys } from "./shellCache";

export const LAST_ROUTE_PREFIX = "cc-app-last-route:";

/** Pane href → the last route in that app. */
export type LastRoutes = Record<string, string>;

/** The key of one account's routes, or null with no account to name. */
export function lastRouteKey(scope: string | null | undefined): string | null {
  if (!scope || !scope.includes("|")) return null;
  return `${LAST_ROUTE_PREFIX}${scope}`;
}

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** The account's routes. Empty with no account, or on any fault. */
export function readLastRoutes(scope: string | null | undefined): LastRoutes {
  const key = lastRouteKey(scope);
  const store = storage();
  if (!key || !store) return {};
  try {
    const raw: unknown = JSON.parse(store.getItem(key) ?? "{}");
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
    return Object.fromEntries(
      Object.entries(raw).filter(([k, v]) => typeof k === "string" && typeof v === "string"),
    ) as LastRoutes;
  } catch {
    return {};
  }
}

/**
 * The pane with a Home that owns `pathname`, and the route to keep for it,
 * or null. The Home itself is never kept. The longest pane href wins.
 */
export function routeToKeep(
  pathname: string | null | undefined,
  panes: readonly Pick<NavPane, "href" | "home">[],
): { pane: string; route: string } | null {
  if (!pathname || !pathname.startsWith("/")) return null;
  const owner = panes
    .filter((p) => pathname === p.href || pathname.startsWith(`${p.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0];
  if (!owner?.home) return null;
  const home = owner.home.href;
  if (pathname === home || pathname.startsWith(`${home}/`)) return null;
  return { pane: owner.href, route: pathname };
}

/** Keep the last route of one app. Never throws. */
export function writeLastRoute(scope: string | null | undefined, pane: string, route: string): void {
  const key = lastRouteKey(scope);
  const store = storage();
  if (!key || !store) return;
  try {
    const next = { ...readLastRoutes(scope), [pane]: route };
    store.setItem(key, JSON.stringify(next));
  } catch {
    /* storage full or off: "Where I left off" opens the old first page */
  }
}

/** Remove the routes of these emails, in every organization. Never throws. */
export function clearLastRoutes(emails: readonly string[]): void {
  clearAccountKeys(LAST_ROUTE_PREFIX, emails);
}
