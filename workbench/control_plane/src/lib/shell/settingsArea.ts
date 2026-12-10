/**
 * The Settings area of the Aroh look (AROH-10g, task 6051, `aroh_look.md`
 * §8.4, decision 4).
 *
 * Under `BRAND=aroh`, Admin is not a group of the sidebar. The Settings row in
 * the sidebar foot opens ONE area with its own left list: Organisation,
 * Appearance, Integrations and Approvals. This file is the model of that
 * area. It draws nothing.
 *
 * Four rules:
 *
 * 1. **The items are the held panes of team `admin`.** The one input is
 *    `visibleSections()`, as for the sidebar (`shellNav.ts`). So an item shows
 *    only to a member who may use it, and this file holds no gate of its own.
 *    Hiding is never a permission: `nav.ts` and the gateway stay as they are.
 * 2. **The area adds no pane and removes none.** `SETTINGS_AREA_ORDER` only
 *    orders the panes. A held admin pane that the order does not name follows
 *    the named ones, in `nav.ts` order, so it never vanishes.
 * 3. **Only an Aroh build has the area.** `settingsAreaOn()` reads
 *    `arohLook()` of `lib/brand.ts`, the one helper for a layout of the look
 *    (AROH-10b). A Metorite build draws its pages as before.
 * 4. **The pages that left the member menu have a door here.** The Aroh
 *    member menu holds My Profile, the colour mode and Sign Out only
 *    (AROH-10d, §8.1). So "Assistant settings" and "Agents" open from a second
 *    group, "More". Each row is the link of `shellNav.ts`, under the condition
 *    that the account menu of a Metorite build has for it. No row is written
 *    twice. "My access" needs no row: it is a tab of My Profile.
 *
 * Fence: `src/lib/shell/settingsArea.test.ts`.
 */
import { arohLook, brand, type Brand } from "@/lib/brand";
import type { NavPane, NavSection } from "@/lib/nav";
import { AGENTS_LINK, ASSISTANT_LINK, type AccountLink } from "@/lib/shell/shellNav";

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

/**
 * The pages of the area that draw their own way back in their title bar
 * (`AppTopBar`, `back`). On a phone the frame draws no row back on them, so
 * a page never has two ways back. Fence: `settingsArea.test.ts` reads each
 * page of the area and fails when this list and the pages disagree.
 */
export const SETTINGS_PAGES_WITH_BACK: readonly string[] = [
  "/settings/members",
  "/settings/groups",
  "/settings/roles",
  "/settings/agents",
  "/settings/layout",
  "/settings/billing",
];

/** Whether this build has the Settings area: an Aroh build only. */
export function settingsAreaOn(b: Brand = brand()): boolean {
  return arohLook(b);
}

function within(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * The items of the area for one member: the held panes of team `admin`, in
 * the order of §8.4. `sections` is the answer of `visibleSections()`, so an
 * unresolved member gets no item, and nobody gets a pane they do not hold.
 *
 * A member who sees the preview apps also gets the preview panes of the team
 * (Agent Registry, Live Activity), after the four. Their pages are outside
 * the area, so a click on one leaves the left list. That is for preview only.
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
 * Whether the frame draws its row back to the area page on a phone. It does
 * not on the area page, and it does not on a page that draws its own way
 * back.
 */
export function settingsAreaBackRow(pathname: string | null): boolean {
  if (!pathname || isSettingsAreaHome(pathname)) return false;
  return !SETTINGS_PAGES_WITH_BACK.some((route) => within(pathname, route));
}

/** One row of the area: where it goes, its name, its glyph and its one line. */
export interface SettingsAreaRow {
  href: string;
  label: string;
  icon: string;
  /** What the row is for. The area page prints it, and the left list does not. */
  line: string;
}

/** One group of the area: the items, or the pages that left the member menu. */
export interface SettingsAreaGroup {
  id: "settings" | "more";
  label: string;
  rows: SettingsAreaRow[];
}

/** The caption of the second group. */
export const SETTINGS_MORE_LABEL = "More";

/** The one line of each row of the second group, by its route. */
const MORE_LINES: Readonly<Record<string, string>> = {
  [ASSISTANT_LINK.href]: "What the assistant remembers about you and how it talks to you",
  [AGENTS_LINK.href]: "The written rules that your agents follow",
};

/**
 * The rows of the second group, in the order of the account menu: Assistant
 * settings when `opts.assistant` is true, then Agents when `opts.agents` is
 * true. The conditions are the ones `accountLinks` has. An unresolved member
 * (no section) gets none. Each row is a page inside the area.
 */
export function settingsAreaMore(
  sections: readonly NavSection[],
  opts: { assistant?: boolean; agents?: boolean } = {},
): SettingsAreaRow[] {
  if (sections.length === 0) return [];
  const links: AccountLink[] = [
    ...(opts.assistant === true ? [ASSISTANT_LINK] : []),
    ...(opts.agents === true ? [AGENTS_LINK] : []),
  ];
  return links.map((l) => ({ ...l, line: MORE_LINES[l.href] ?? "" }));
}

/**
 * The area for one member, in its groups. The first group is the items, and
 * the second is the pages that left the member menu. A group with no row is dropped.
 * The left list and the area page both draw this one answer.
 */
export function settingsAreaGroups(
  sections: readonly NavSection[],
  opts: { assistant?: boolean; agents?: boolean } = {},
): SettingsAreaGroup[] {
  // `blurb` is the line for members, and `note` is the older line for
  // operators. The sidebar, the launcher and the command bar read them so.
  const items = settingsAreaItems(sections).map(
    (p): SettingsAreaRow => ({ href: p.href, label: p.label, icon: p.icon, line: p.blurb ?? p.note }),
  );
  const groups: SettingsAreaGroup[] = [
    { id: "settings", label: SETTINGS_AREA_LABEL, rows: items },
    { id: "more", label: SETTINGS_MORE_LABEL, rows: settingsAreaMore(sections, opts) },
  ];
  return groups.filter((g) => g.rows.length > 0);
}

/**
 * The row that owns `pathname`, or null. A row whose route holds the path
 * wins, and the longest route wins among them. Next comes the owner of a
 * sub-page. Only a row of `rows` answers, so a member who opens a sub-page
 * without its owner gets no mark.
 */
export function settingsAreaRowFor<T extends { href: string }>(pathname: string | null, rows: readonly T[]): T | null {
  if (!pathname) return null;
  let best: T | null = null;
  for (const row of rows) {
    if (within(pathname, row.href) && (!best || row.href.length > best.href.length)) best = row;
  }
  if (best) return best;
  for (const [sub, owner] of Object.entries(SETTINGS_SUB_PAGES)) {
    if (within(pathname, sub)) return rows.find((p) => p.href === owner) ?? null;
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
