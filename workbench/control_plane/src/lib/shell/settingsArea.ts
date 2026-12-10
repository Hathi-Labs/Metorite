/**
 * The Settings area of the Aroh look (AROH-10g, task 6051, `aroh_look.md`
 * §8.4, decision 4).
 *
 * Under `BRAND=aroh`, Admin is not a group of the sidebar. The Settings row in
 * the sidebar foot opens ONE area with its own left list: Organisation,
 * Appearance, Integrations and Approvals. This file is the model of that
 * area. It draws nothing.
 *
 * Three rules:
 *
 * 1. **The items are the held panes of team `admin`.** The one input is
 *    `visibleSections()`, as for the sidebar (`shellNav.ts`). So an item shows
 *    only to a member who may use it, and this file holds no gate of its own.
 *    Hiding is never a permission: `nav.ts` and the gateway stay as they are.
 * 2. **The area adds no pane and removes none.** `SETTINGS_AREA_ORDER` only
 *    orders the panes. A held admin pane that the order does not name follows
 *    the named ones, in `nav.ts` order, so it never vanishes.
 * 3. **Only an Aroh build has the area.** `settingsAreaOn()` reads the brand
 *    from `brand()`, the one helper. A Metorite build draws its pages as before.
 *
 * Fence: `src/lib/shell/settingsArea.test.ts`.
 */
import { brand, type Brand } from "@/lib/brand";
import type { NavPane, NavSection } from "@/lib/nav";

/** The route of the area page. The sidebar's Settings row opens it (AROH-10d). */
export const SETTINGS_AREA_HREF = "/settings";

/** The name of the area: the caption of its list and the title of its page. */
export const SETTINGS_AREA_LABEL = "Settings";

/** The team whose panes the area holds. */
export const SETTINGS_AREA_TEAM = "admin";

/**
 * The order of `aroh_look.md` §8.4. It orders the panes and nothing more.
 * `settingsArea.test.ts` fails when an entry is no live pane of the team.
 */
export const SETTINGS_AREA_ORDER: readonly string[] = [
  "/settings/organization",
  "/settings/appearance",
  "/integrations",
  "/approvals",
];

/**
 * A Settings sub-page that no pane owns, and the item it belongs to. The
 * left list marks that item while the sub-page is open. Each one opens from
 * its item's page: Teams, Roles, Agents, Home layout, Billing and a member's
 * page from Organisation, and Assistant settings from Appearance.
 */
export const SETTINGS_SUB_PAGES: Readonly<Record<string, string>> = {
  "/settings/members": "/settings/organization",
  "/settings/groups": "/settings/organization",
  "/settings/roles": "/settings/organization",
  "/settings/agents": "/settings/organization",
  "/settings/layout": "/settings/organization",
  "/settings/billing": "/settings/organization",
  "/settings/assistant": "/settings/appearance",
};

/** Whether this build has the Settings area: an Aroh build only. */
export function settingsAreaOn(b: Brand = brand()): boolean {
  return b.key === "aroh";
}

function within(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * The items of the area for one member: the held panes of team `admin`, in
 * the order of §8.4. `sections` is the answer of `visibleSections()`, so an
 * unresolved member gets no item, and nobody gets a pane they do not hold.
 */
export function settingsAreaItems(sections: readonly NavSection[]): NavPane[] {
  const held = sections.flatMap((s) => s.items).filter((p) => p.team === SETTINGS_AREA_TEAM);
  const rank = (p: NavPane): number => {
    const at = SETTINGS_AREA_ORDER.indexOf(p.href);
    return at === -1 ? SETTINGS_AREA_ORDER.length : at;
  };
  // `sort` is stable, so the panes that the order does not name keep `nav.ts` order.
  return [...held].sort((a, b) => rank(a) - rank(b));
}

/**
 * The item that owns `pathname`, or null: the item whose route holds it, or
 * the item of its sub-page. Only a held item answers, so a member who opens a
 * sub-page without its item gets no mark. The longest route wins.
 */
export function settingsAreaItemFor(pathname: string | null, items: readonly NavPane[]): NavPane | null {
  if (!pathname) return null;
  let best: NavPane | null = null;
  for (const item of items) {
    if (within(pathname, item.href) && (!best || item.href.length > best.href.length)) best = item;
  }
  if (best) return best;
  for (const [sub, owner] of Object.entries(SETTINGS_SUB_PAGES)) {
    if (within(pathname, sub)) return items.find((p) => p.href === owner) ?? null;
  }
  return null;
}

/**
 * Whether `pathname` is inside the area: the area page, a Settings sub-page,
 * or the route of an item in `SETTINGS_AREA_ORDER`. The sidebar's Settings
 * row is active on it. It reads no member, so it says where a path is, never
 * who may open it.
 */
export function inSettingsArea(pathname: string | null): boolean {
  if (!pathname) return false;
  if (within(pathname, SETTINGS_AREA_HREF)) return true;
  return SETTINGS_AREA_ORDER.some((href) => within(pathname, href));
}

/** Whether `pathname` is the area page itself. */
export function isSettingsAreaHome(pathname: string | null): boolean {
  return pathname === SETTINGS_AREA_HREF;
}
