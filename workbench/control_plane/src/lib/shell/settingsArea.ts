/**
 * The admin panes of Settings, as one model (AROH-10g, task 6051, cut down by
 * AROH-11c, task 6221). It draws nothing.
 *
 * AROH-11c retired the Aroh Settings area: its frame, its left list and its
 * area page. An Aroh build draws the Metorite Settings pages (Ishaan, task
 * 6217, comments 102a275b and 640cbed9). What stays is what other files
 * still read:
 *
 * 1. **The items are the held panes of team `admin`.** The one input is
 *    `visibleSections()`, as for the sidebar (`shellNav.ts`). So an item shows
 *    only to a member who may use it, and this file holds no gate of its own.
 *    Hiding is never a permission: `nav.ts` and the gateway stay as they are.
 * 2. **The model adds no pane and removes none.** `SETTINGS_AREA_ORDER` only
 *    orders the panes. A held admin pane that the order does not name follows
 *    the named ones, in `nav.ts` order, so it never vanishes.
 * 3. **This file reads no brand.**
 *
 * ⚠️ This file imports nothing from `shellNav.ts`. `shellNav.ts` reads this
 * file, so an import the other way makes a cycle.
 *
 * Fence: `src/lib/shell/settingsArea.test.ts`.
 */
import type { NavPane, NavSection } from "@/lib/nav";

/** The route of Settings. The sidebar's Settings row opens it (AROH-10d). It redirects to Appearance. */
export const SETTINGS_AREA_HREF = "/settings";

/** The name of Settings, as the sidebar's Settings row writes it. */
export const SETTINGS_AREA_LABEL = "Settings";

/** The team whose panes Settings holds. */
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

function within(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * The admin items for one member: the held panes of team `admin`, in
 * the order of §8.4. `sections` is the answer of `visibleSections()`, so an
 * unresolved member gets no item, and nobody gets a pane they do not hold.
 *
 * A member who sees the preview apps also gets the preview panes of the team
 * (Agent Registry, Live Activity), after the four. That is for preview only.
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
 * Whether `pathname` is inside Settings: `/settings`, a Settings page, or the
 * route of an item in `SETTINGS_AREA_ORDER`. The sidebar's Settings
 * row is active on it. It reads no member, so it says where a path is, never
 * who may open it.
 */
export function inSettingsArea(pathname: string | null): boolean {
  if (!pathname) return false;
  if (within(pathname, SETTINGS_AREA_HREF)) return true;
  return SETTINGS_AREA_ORDER.some((href) => within(pathname, href));
}
