/**
 * The shell's navigation, read from the manifest (NS-2, `navigation_shell.md`
 * §3.2, §3.3 and §5). One input, `visibleSections()`, so nothing here can show
 * a pane the member does not hold or that we have not launched.
 *
 * Three outputs:
 *
 * - `shellSidebar` — the sidebar's groups. Only places where the member works.
 * - `accountPanes` — the account menu's links: pages about the member (My
 *   Profile, Appearance). Organisation is an app in Admin since 2026-10-09.
 * - `launcherGroups` — All apps: every app the member holds, by team, each
 *   with its purpose. A `setting` is not an app, so it never shows there.
 *
 * ⚠️ Three choices differ from §3.2 on purpose (owner request of 2026-10-09,
 * "make sure it is genuinely a step ahead"). The spec records them in §3.2a.
 *
 * 1. The account menu lives at the sidebar's FOOT, where the account switcher
 *    already is, not in a new avatar at the top. One place for "you".
 *    With the shell bar on, the foot is the account row, and it opens ONE
 *    menu of the account, the member's pages and the settings (owner,
 *    2026-10-14, `accountMenu` below). The 2026-10-12 shape, an account in
 *    the bar and a Metorite logo in the foot, is superseded. The classic
 *    frame keeps the foot as it was.
 * 2. Chat and Approvals keep a sidebar door until NS-6 builds the dock and
 *    the bell that would replace them. Before that, moving them away would
 *    hide the assistant and an approver's queue. With the chat bar on (D99,
 *    `NEXT_PUBLIC_SHELL_CHAT`), Chat leaves the sidebar (`shellSidebar`).
 * 3. A group with no item is dropped, and Home is called "Home" until My
 *    Day is on (NS-3, `homePane`). A heading over nothing, or a name the
 *    page does not keep, costs trust.
 */
import { brand, type Brand } from "@/lib/brand";
import type { NavPane, NavSection } from "@/lib/nav";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { myDayOn } from "@/lib/shell/myDayFlag";
import { starredHrefs, type Stars } from "@/lib/shell/presets";

/** The flag for the shell nav. Off, the sidebar and the drawer are as before. */
export function shellNavOn(): boolean {
  // The literal member expression: the one form Next inlines (publicFlags.test.ts).
  if (process.env.NEXT_PUBLIC_SHELL_NAV === "1") return true;
  // ⚠️ Development and test builds ONLY, as `shellBarOn` does: a browser may
  // turn it on for itself (`localStorage["cc-shell-nav"] = "1"`), so the
  // browser suite runs both sides. A production build drops this branch.
  if (process.env.NODE_ENV !== "production") {
    try {
      return typeof localStorage !== "undefined" && localStorage.getItem("cc-shell-nav") === "1";
    } catch {
      return false;
    }
  }
  return false;
}

/**
 * The desktop frame, from the two shell flags (`navigation_shell.md` §3.1).
 *
 * - `classic` — no shell bar. The sidebar carries the logo, as before NS-1.
 * - `column` — the shell bar only (NS-1). The bar sits over the page column,
 *   and the sidebar still carries the logo and the fold control.
 * - `full` — both flags (owner, 2026-10-09). One bar spans the whole width
 *   and carries the fold control and the organization's logo, so the logo
 *   stays in view when the sidebar is folded. The sidebar has no head.
 *
 * ⚠️ The shell nav alone, with no bar, stays `classic`: there is no bar to
 * carry the logo, and the sidebar must not lose it.
 */
export type DesktopFrame = "classic" | "column" | "full";

export function desktopFrame(bar: boolean, nav: boolean): DesktopFrame {
  if (!bar) return "classic";
  return nav ? "full" : "column";
}

/** The groups, in the order the sidebar and All apps show them. */
export const TEAM_GROUPS: readonly { team: string; label: string }[] = [
  { team: "personal", label: "Personal Center" },
  { team: "across", label: "Across teams" },
  // The panes that installs give (PKG-6b). Empty groups are dropped, so it
  // shows only while an install has a pane.
  { team: "apps", label: "Apps" },
  { team: "studio", label: "AI Studio" },
  { team: "admin", label: "Admin" },
];

/** The first item of the sidebar, as it reads with My Day off. */
export const HOME_PANE: NavPane = {
  href: "/",
  label: "Home",
  icon: "Home",
  note: "Your apps",
  team: "personal",
  blurb: "Where you start",
  launch: "live",
};

/**
 * The first item of the sidebar and the drawer. With My Day on (NS-3), `/`
 * IS My Day, so the item carries that name. Off, it stays "Home", because a
 * name the page does not keep costs trust.
 */
export function homePane(on: boolean = myDayOn()): NavPane {
  if (!on) return HOME_PANE;
  return { ...HOME_PANE, label: "My Day", note: "What needs you today", blurb: "What needs you today" };
}

function held(sections: readonly NavSection[]): NavPane[] {
  return sections.flatMap((s) => s.items);
}

/** Group panes by team, in `TEAM_GROUPS` order. An empty group is dropped. */
function byTeam(panes: readonly NavPane[]): NavSection[] {
  const known = new Set(TEAM_GROUPS.map((g) => g.team));
  const groups = TEAM_GROUPS.map((g) => ({
    id: g.team,
    label: g.label,
    items: panes.filter((p) => p.team === g.team),
  }));
  // A team slug the list does not name (a Center's) joins "Across teams", so
  // a pane with a new team still renders rather than vanishing.
  const across = groups.find((g) => g.id === "across")!;
  across.items.push(...panes.filter((p) => !known.has(p.team)));
  return groups.filter((g) => g.items.length > 0);
}

/**
 * The sidebar's groups: every held pane whose door is the sidebar, by team,
 * in `TEAM_GROUPS` order, and each item in `nav.ts` order.
 *
 * **The star model** (owner, 2026-10-11). With `stars`, a group lists only
 * the apps the member starred (`starredHrefs`), never in star order, and a
 * group with no starred app is dropped. Nothing moves between groups, and
 * there is no "My apps" group (NS-7 had one, and this replaces it). With no
 * stars, or with `stars.pins` null, every held app shows, as before stars.
 * Home is not a group item, and the sidebar draws it on its own, always.
 * `starredHrefs` picks from `sections` alone, so a star never draws a pane
 * the member does not hold or that is not live.
 */
export function shellSidebar(
  sections: readonly NavSection[],
  stars?: Stars | null,
  chatBar: boolean = shellChatOn(),
): NavSection[] {
  const doors = held(sections)
    .filter((p) => (p.door ?? "sidebar") === "sidebar")
    // D99: with the chat bar on, the assistant opens from the foot of every
    // page, so Chat leaves the sidebar. It stays a live pane: `/chat` is the
    // full view's address, and All apps and the command bar still list it.
    .filter((p) => !(chatBar && p.href === CHAT_PANE_HREF));
  const shown = starredHrefs(stars, sections);
  return byTeam(shown === null ? doors : doors.filter((p) => shown.has(p.href)));
}

/** The Chat pane, which the chat bar takes out of the sidebar (D99). */
export const CHAT_PANE_HREF = "/chat";

// ---------------------------------------------------------------------------
// The Aroh shell (AROH-10d, task 6048, `aroh_look.md` §8.1)
// ---------------------------------------------------------------------------

/**
 * Whether this build draws the Aroh shell: the compact sidebar with the
 * member row under the lockup, and the slim header. The brand is the one
 * switch, and `brand()` is the one helper that reads it. A Metorite build
 * answers false, so its shell does not change. Fence: `shellNav.test.ts`.
 *
 * ⚠️ It turns on no flag. The header's search and bell still need
 * `NEXT_PUBLIC_SHELL_BAR` and `NEXT_PUBLIC_SHELL_DOCK`, and only the owner
 * turns those on in production (`navigation_shell.md` §13.1, task 6052).
 */
export function arohShell(b: Brand = brand()): boolean {
  return b.key === "aroh";
}

/**
 * The groups of the Aroh sidebar, and the order of the apps in each
 * (`aroh_look.md` §8.1). `teams` names the pane teams that a group holds.
 * The ids are the ids of `NAV_SECTIONS`, so the panes of the installs still
 * join "apps" (`mergeInstallNav`).
 */
export const AROH_GROUPS: readonly {
  id: string;
  label: string;
  teams: readonly string[];
  order: readonly string[];
}[] = [
  { id: "personal", label: "Personal", teams: ["personal"], order: ["/", "/email", "/calendar", "/artifacts"] },
  { id: "apps", label: "Apps", teams: ["across", "apps"], order: ["/projects", "/crm", "/people", "/knowledge"] },
  { id: "ai-studio", label: "AI Studio", teams: ["studio"], order: ["/chat", "/studio"] },
];

/** The team whose panes live in the Settings area, not in the Aroh sidebar. */
const AROH_SETTINGS_TEAM = "admin";

/**
 * The Aroh sidebar's groups: Personal, Apps and AI Studio.
 *
 * This list orders and groups. It never adds or removes an app: each item
 * comes from `sections` (`visibleSections`), so a pane that the member does
 * not hold, or that is not live, cannot show. The one item from outside is
 * Home, as the shell nav has it (`HOME_PANE`). A held pane that `AROH_GROUPS`
 * does not name follows the named ones, in `nav.ts` order. A pane of an
 * unknown team (a Center's) joins Apps, so it still renders.
 *
 * The Admin panes are not here. They open from Settings in the sidebar's
 * foot (`settingsLinks`). A page about the member (`door: "account"`) opens
 * from the member row's menu. No sections is an unresolved viewer, and the
 * answer is nothing (`launch_surface.md` §8.1).
 */
export function arohSidebar(sections: readonly NavSection[], home: NavPane = homePane()): NavSection[] {
  if (sections.length === 0) return [];
  const doors = held(sections).filter(
    (p) => (p.door ?? "sidebar") === "sidebar" && p.team !== AROH_SETTINGS_TEAM,
  );
  const known = new Set<string>([...AROH_GROUPS.flatMap((g) => g.teams), AROH_SETTINGS_TEAM]);
  return AROH_GROUPS.map((g) => {
    const mine = doors.filter((p) => g.teams.includes(p.team) || (g.id === "apps" && !known.has(p.team)));
    const named = g.order.flatMap((href) =>
      href === home.href && g.id === "personal" ? [home] : mine.filter((p) => p.href === href),
    );
    const rest = mine.filter((p) => !g.order.includes(p.href));
    return { id: g.id, label: g.label, items: [...named, ...rest] };
  }).filter((g) => g.items.length > 0);
}

/**
 * Where the Settings row of the Aroh sidebar's foot points. AROH-10g (task
 * 6051) builds the Settings area at this route. Until then the route
 * redirects to Appearance, so the row opens a menu of `settingsLinks`.
 */
export const AROH_SETTINGS_HREF = "/settings";

/**
 * What the Aroh Settings holds for this member: each Admin pane that the
 * member holds, in `nav.ts` order, then "Assistant settings" and "Agents"
 * when their switch is on for the organization. Hiding is never a
 * permission: a member sees only what `visibleSections` gave, and the
 * gateway still authorizes each page.
 */
export function settingsLinks(
  sections: readonly NavSection[],
  opts: { assistant?: boolean; agents?: boolean } = {},
): AccountLink[] {
  if (sections.length === 0) return [];
  const admin = held(sections)
    .filter((p) => p.team === AROH_SETTINGS_TEAM && (p.door ?? "sidebar") === "sidebar")
    .map((p): AccountLink => ({ href: p.href, label: p.label, icon: p.icon }));
  return [
    ...admin,
    ...(opts.assistant === true ? [ASSISTANT_LINK] : []),
    ...(opts.agents === true ? [AGENTS_LINK] : []),
  ];
}

/** The line All apps shows when the sidebar's "Add apps" opens it. */
export const ADD_APPS_HINT = "Star the apps you want in your sidebar.";


/** The account menu's panes, in their manifest order. */
export function accountPanes(sections: readonly NavSection[]): NavPane[] {
  return held(sections).filter((p) => p.door === "account");
}

/** One row of the account menu. */
export interface AccountLink {
  href: string;
  label: string;
  icon: string;
}

/**
 * "My access" is a People tab, not a pane, and every member may open it
 * (`lib/access.ts` ALWAYS_ALLOWED, owner directive of 2026-10-05). The menu
 * links to that tab and holds no second copy of the page (§3.3).
 */
export const MY_ACCESS: AccountLink = { href: "/people/access", label: "My access", icon: "KeyRound" };

/**
 * "Assistant settings" opens Settings → Assistant settings, what the assistant
 * keeps about the member (WS-63 PZ-25 and PZ-28, `personalization.md` §14.2).
 * The name says "settings" so a member does not take it for the chat. It is a
 * setting about the member, so the account menu draws it in the Settings
 * group (`SETTINGS_PAGES`). It is a static link, as My access is, and NOT a
 * pane in `PANES`, so the live set of `launch_surface.md` §2 stays as it is.
 * It shows only when `useAssistantProfileEnabled` says yes for the member's
 * organization.
 */
export const ASSISTANT_LINK: AccountLink = {
  href: "/settings/assistant",
  label: "Assistant settings",
  icon: "SlidersHorizontal",
};

/**
 * Appearance in the account menu's Settings. Since 2026-11-01 it is also a
 * sidebar app that a member stars on or off (owner: "keep it on the sidebar
 * ... add or remove them in the favorites in All Apps"), so it is no longer
 * an account pane. The account menu keeps it as a static link, as it keeps
 * "Assistant settings", so a member who unstars it still finds it here.
 */
export const APPEARANCE_LINK: AccountLink = {
  href: "/settings/appearance",
  label: "Appearance",
  icon: "Palette",
};

/**
 * "Agents" opens Settings → Agents, the written rules for agents (WS-MCP
 * SW-31b, `agent_coordination.md` SW-31). An admin writes the org's rules, and
 * a project lead writes the rules of a project, so every member needs a way
 * in. The Organisation bar is admin-only. It shows only when
 * `useAgentGuidanceEnabled` says yes for the member's organization.
 */
export const AGENTS_LINK: AccountLink = {
  href: "/settings/agents",
  label: "Agents",
  icon: "Bot",
};

/**
 * The account menu's rows: the member's own pages, with "My access" after My
 * Profile, and "Assistant settings" after Appearance when `opts.assistant` is
 * true. That order puts Appearance first in the Settings group. A
 * member sees only what `visibleSections` gave. An `account` pane of another
 * team would follow them, and none exists since Organisation became an app in
 * Admin (owner, 2026-10-09).
 */
export function accountLinks(
  sections: readonly NavSection[],
  opts: { assistant?: boolean; agents?: boolean } = {},
): AccountLink[] {
  // No sections is an unresolved viewer (`visibleSections(null)`). A member
  // who holds nothing still gets My Profile and Appearance, which no grant
  // gates. So nothing here means "not known yet", and it shows nothing (§8.1).
  if (sections.length === 0) return [];
  const panes = accountPanes(sections);
  const row = (p: NavPane): AccountLink => ({ href: p.href, label: p.label, icon: p.icon });
  const mine = panes.filter((p) => p.team === "personal").map(row);
  const org = panes.filter((p) => p.team !== "personal").map(row);
  // Right after My Profile, because both describe the member.
  const at = mine.findIndex((l) => l.href === "/people/me") + 1;
  const assistant = opts.assistant === true ? [ASSISTANT_LINK] : [];
  const agents = opts.agents === true ? [AGENTS_LINK] : [];
  return [...mine.slice(0, at), MY_ACCESS, ...mine.slice(at), APPEARANCE_LINK, ...assistant, ...agents, ...org];
}

/**
 * One row of the account menu at the sidebar's foot (owner, 2026-10-14). The
 * `AccountFoot` component in `components/AccountSwitcher.tsx` draws each kind.
 *
 * - `current` is the header: the account that is loaded, marked.
 * - `others` is the list of the other accounts, each a switch.
 * - `add-account` adds one more account to this browser.
 * - `link` opens a page. `colour-mode` is the light and dark toggle.
 * - `action` sends a shell event, and the component maps each id to it.
 * - `sign-out` leaves this account. `sign-out-all` leaves every account.
 * - `brand` is our signature, the comet and the word "Metorite". It is not a
 *   control: no link, no act and no focus stop.
 */
export type AccountMenuItem =
  | { kind: "current" }
  | { kind: "others" }
  | { kind: "add-account" }
  | ({ kind: "link" } & AccountLink)
  | { kind: "colour-mode" }
  | { kind: "action"; id: "change-layout" | "take-tour"; label: string; icon: string }
  | { kind: "sign-out" }
  | { kind: "sign-out-all" }
  | { kind: "brand" };

export interface AccountMenuGroup {
  id: "current" | "accounts" | "you" | "settings" | "sign-out" | "brand";
  /** The caption over the group. Null draws no caption. */
  label: string | null;
  items: AccountMenuItem[];
}

/**
 * The groups of the app's own menu, which the org-less card leaves out
 * (`pages: false`). You and Settings need an organization. The signature
 * belongs to the app menu, and the org-less card is not that menu.
 */
const APP_MENU_ONLY: ReadonlySet<AccountMenuGroup["id"]> = new Set(["you", "settings", "brand"]);

/** My Profile, the one page of the Aroh member menu. */
const MY_PROFILE_HREF = "/people/me";

/** The account pages that are settings, not facts about the member. */
const SETTINGS_PAGES: ReadonlySet<string> = new Set(["/settings/appearance", "/settings/assistant", "/settings/agents"]);

/** NS-7: ask the first sign-in question again (§8.4 rule 3). */
export const CHANGE_LAYOUT_ITEM: AccountMenuItem = {
  kind: "action",
  id: "change-layout",
  label: "Change my layout",
  icon: "LayoutTemplate",
};

/**
 * WS-OB GD-5a: start the guide's tour (`assistant_guide.md` §4.1), for every
 * member, while `GUIDE_ORGS` holds the org. HLP-1 moves it under Help.
 */
export const TAKE_TOUR_ITEM: Extract<AccountMenuItem, { kind: "action" }> = {
  kind: "action",
  id: "take-tour",
  label: "Take the tour",
  icon: "Compass",
};

/**
 * The account menu, in its groups (owner, 2026-10-14: "Combine it with the
 * pop-up settings that show up for profile, access, appearance, light mode,
 * layout change").
 *
 * 1. **The current account**, marked "Signed in".
 * 2. **The other accounts**, each a switch, then "Add another account". Both
 *    need the switcher flag, so `switcher: false` drops the group.
 * 3. **You**: My Profile and My access.
 * 4. **Settings**: Appearance, "Assistant settings" when `opts.assistant` is
 *    true (PZ-25, PZ-28), "Agents" when `opts.agents` is true (SW-31b),
 *    the colour mode, and "Change my layout" while the
 *    shell nav is on (NS-7 asks the question only then). "Take the tour"
 *    follows it when `opts.tour` is true (the guide's switch, GD-5a).
 * 5. **Sign out**, then "Sign out of all accounts" with another account held.
 * 6. **Our signature**: the comet and the word "Metorite", a quiet row at the
 *    end (owner, 2026-10-14). It is not a control.
 *
 * It reads `accountLinks`, so a page is listed once, in one place. ⚠️ A new
 * option is ONE line here, in the group it belongs to. Do not add a row in
 * the component. Fences: `shellNav.test.ts` and `shellAccount.test.ts`.
 *
 * `pages: false` drops You, Settings and the signature, for a member with no
 * organization (`OrglessAccounts`). Those pages need an org, and the account
 * acts do not.
 */
export function accountMenu(
  sections: readonly NavSection[],
  opts: {
    layout: boolean;
    switcher: boolean;
    others: number;
    pages?: boolean;
    assistant?: boolean;
    agents?: boolean;
    tour?: boolean;
    /**
     * The Aroh shell's menu, under the member row (`aroh_look.md` §8.1): My
     * Profile, the colour mode and Sign Out. The accounts stay, because the
     * switcher has no other door. The settings pages open from Settings in
     * the sidebar's foot (`settingsLinks`), and the lockup signs the sidebar,
     * so the menu holds neither.
     */
    aroh?: boolean;
  },
): AccountMenuGroup[] {
  const links = accountLinks(sections, { assistant: opts.assistant, agents: opts.agents });
  const link = (l: AccountLink): AccountMenuItem => ({ kind: "link", ...l });
  const others = opts.switcher ? opts.others : 0;
  if (opts.aroh) {
    const pages = opts.pages ?? true;
    const aroh: AccountMenuGroup[] = [
      { id: "current", label: null, items: [{ kind: "current" }] },
      {
        id: "accounts",
        label: null,
        items: [
          ...(others > 0 ? [{ kind: "others" } as const] : []),
          ...(opts.switcher ? [{ kind: "add-account" } as const] : []),
        ],
      },
      {
        id: "you",
        label: null,
        items: [
          ...links.filter((l) => l.href === MY_PROFILE_HREF).map(link),
          { kind: "colour-mode" },
          ...(opts.tour ? [TAKE_TOUR_ITEM] : []),
        ],
      },
      {
        id: "sign-out",
        label: null,
        items: [{ kind: "sign-out" }, ...(others > 0 ? [{ kind: "sign-out-all" } as const] : [])],
      },
    ];
    return aroh.filter((g) => g.items.length > 0 && (pages || !APP_MENU_ONLY.has(g.id)));
  }
  const groups: AccountMenuGroup[] = [
    { id: "current", label: null, items: [{ kind: "current" }] },
    {
      id: "accounts",
      label: null,
      items: [
        ...(others > 0 ? [{ kind: "others" } as const] : []),
        ...(opts.switcher ? [{ kind: "add-account" } as const] : []),
      ],
    },
    { id: "you", label: "You", items: links.filter((l) => !SETTINGS_PAGES.has(l.href)).map(link) },
    {
      id: "settings",
      label: "Settings",
      items: [
        ...links.filter((l) => SETTINGS_PAGES.has(l.href)).map(link),
        { kind: "colour-mode" },
        ...(opts.layout ? [CHANGE_LAYOUT_ITEM] : []),
        ...(opts.tour ? [TAKE_TOUR_ITEM] : []),
      ],
    },
    {
      id: "sign-out",
      label: null,
      items: [{ kind: "sign-out" }, ...(others > 0 ? [{ kind: "sign-out-all" } as const] : [])],
    },
    {
      id: "brand",
      label: null,
      items: [
        { kind: "brand" },
        // A later row (the version, Help, About, What's new) is one line here.
      ],
    },
  ];
  const pages = opts.pages ?? true;
  return groups.filter((g) => g.items.length > 0 && (pages || !APP_MENU_ONLY.has(g.id)));
}

/** All apps: every held pane that is an app, by team. */
export function launcherGroups(sections: readonly NavSection[]): NavSection[] {
  return byTeam(held(sections).filter((p) => !p.setting));
}

/** Whether `pathname` is inside `href`. Home matches only itself. */
export function isActive(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}
