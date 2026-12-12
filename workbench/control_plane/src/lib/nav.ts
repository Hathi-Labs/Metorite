// ── Navigation structure for Metorite Control Plane ─────────────────
//
// Owning spec: project-docs/specs/launch_surface.md §2 (the allowlist of
// record) and §3 (what `preview` means). D49, 2026-08-24.
//
// The sidebar has FOUR sections:
//   1. Personal Center — apps mapped one-to-one with the signed-in user.
//      Kept by name under D49: it is a category of personal apps, and never
//      was a departmental projection.
//   2. Apps            — everything that is not personal and not a studio
//                        surface. This is where the retired "Centers" section's
//                        two real apps (Projects, CRM) live now.
//   3. AI Studio       — cross-cutting creation surfaces, scoped per person or
//                        team at the object level (chat sessions, workflows,
//                        apps, agents). Renamed from "Studio".
//   4. Admin           — platform configuration and governance.
//
// ⚠️ **There is no "Centers" section, deliberately** (D49). The Center CODE is
// untouched — `lib/centers.ts`, `/centers/<slug>`, the `center.*` features and
// the `group:<slug>` slice grants D12's live Projects model rests on. A Center
// stopped being a *destination*; it is still the *scoping primitive*. The six
// landing pages survive below as `preview` panes so they stay reachable with
// the preview flag on, and reachable by URL always.
//
// Used by the desktop Sidebar, the mobile navigation drawer, and the home grid
// (`app/page.tsx`) so all three stay in sync — LS-2 requires that they render
// `visibleSections()` and never map `NAV_SECTIONS` themselves.
//
// icon = Lucide icon name (rendered via dynamic import in Sidebar / AppShell).

import { CENTERS } from "@/lib/centers";
import { isInAppPath } from "@/lib/inAppLink";

/**
 * The Home of Projects (AH-3, `navigation_shell.md` §4.6.7). The path sits in
 * its own constant, never in an inline href literal of an object: three
 * source fences read each such literal of this file as a pane
 * (`test_auth_me_shell.py` `TestOneVocabulary`, `test_show_in_app.py` and
 * `test_usage_attribution.py`), and a Home is no pane. `nav.test.ts` fails
 * when the Home has no page.
 */
const PROJECTS_HOME_HREF = "/projects/home";
const PROJECTS_HOME: PaneHome = {
  href: PROJECTS_HOME_HREF,
  // No card component yet: `app/projects/components/ProjectsHome.tsx` draws
  // each region, in the canvas of the Projects page (AH-6).
  // The company Home (Rung 5) names the cards that it reuses here.
  regions: {},
};

/** AH-5 (task 5136, navigation_shell.md §4.6.9a): the CRM Home, by the same rule. */
const CRM_HOME_HREF = "/crm/home";
const CRM_HOME: PaneHome = {
  href: CRM_HOME_HREF,
  // No card component yet: `app/crm/components/CrmHome.tsx` draws each
  // region, in the canvas of the CRM page (AH-6).
  regions: {},
};

/**
 * Whether a pane is part of what we sell today.
 *
 * ⚠️ **This is NOT a permission**, and must never become one
 * (`launch_surface.md` §3.4). Access answers *may this member reach it*;
 * launch status answers *are we offering it yet*. Hiding an unfinished app by
 * revoking `feature:email` would turn a product decision into a data
 * migration, and would make `/access` report "you lack the grant" about a pane
 * no grant can reveal.
 *
 * - `live`    — shipped. Renders in navigation for members who hold its gate.
 * - `preview` — in the application, absent from navigation. Routes, API and
 *               tests all intact; the gateway still authorizes it exactly as
 *               before. It simply is not offered.
 */
/**
 * Routes that render WITHOUT the application chrome — no sidebar, no docks,
 * no mobile bottom nav (CP-2c onboarding UX, owner directive 2026-08-24: the
 * signup form was rendering inside the app shell, sidebar and all, which
 * reads as "you are already in the product" to someone who has not joined
 * it). Prefix-matched, so `/signin/code` rides on `/signin`.
 *
 * Deliberately NOT the same thing as "public": `/signup` requires a session
 * (its page redirects without one). Chrome is a statement about belonging to
 * an organization's workspace; onboarding is the state of not yet belonging.
 *
 * `/oauth/approved` (WS-17 EM-T3c) is the landing page of an IT admin who
 * approved Metorite in Microsoft. That admin has no session and may never
 * join, so the page carries no chrome. It is public in `proxy.ts` as well.
 *
 * `/connect` (WS-55 EA-4a) holds the consent page an outside agent opens,
 * `/connect/authorize`. It is a standalone screen that another app opened,
 * so it carries no chrome. It is NOT public: the member must be signed in,
 * so `proxy.ts` sends a signed-out member to `/signin` and back.
 */
export const CHROMELESS_ROUTES: readonly string[] = [
  "/signin",
  "/signup",
  "/oauth/approved",
  "/connect",
];

export function isChromeless(pathname: string): boolean {
  return CHROMELESS_ROUTES.some(
    (r) => pathname === r || pathname.startsWith(`${r}/`),
  );
}

export type LaunchStatus = "live" | "preview";

export type NavPane = {
  href: string;
  label: string;
  /** Lucide icon name, e.g. "MessageCircle", "Zap", "Wrench" */
  icon: string;
  note: string;
  badge?: string;
  /**
   * Feature slug guarding this pane (org access control). Matches
   * `feature_catalog.slug` in infra/postgres/130_org_access_control.sql
   * (+ 140_center_features.sql for the Centers). A pane without one is
   * visible to every signed-in member.
   */
  feature?: string;
  /**
   * Pane gated on the resolved admin flag instead of a feature slug —
   * mirrors canSeePath()'s admin-surface rule in lib/access.ts.
   */
  adminOnly?: boolean;
  /**
   * The href of the host pane. Only an install pane with `extends` sets it
   * (`package_host.md` §8.2, PKG-15b). The sidebar draws the pane indented
   * under its host. Optional, so a pane without it draws as before.
   */
  parent?: string;
  /**
   * Launch status — REQUIRED, so adding a pane forces the decision rather than
   * defaulting into the customer's sidebar. `nav.test.ts` pins the live set
   * against `launch_surface.md` §2, so promoting an app is a one-line edit
   * plus a test update, which is what makes it a deliberate act.
   */
  launch: LaunchStatus;

  // ── The shell manifest (D89, `navigation_shell.md` §5.1, NS-2) ──────────
  // The shell reads these fields. An app never edits the sidebar, the
  // launcher or the account menu by hand. `nav.test.ts` fails on a live pane
  // with no `team` or no `blurb`.

  /** The group the pane belongs to, in the sidebar and in All apps. */
  team: PaneTeam;
  /**
   * What the app is for, in one sentence of job words, 60 characters at
   * most. The launcher prints it under the name, and the command bar prints
   * it beside "Open …". Required for a live pane. `note` is the older line,
   * written for operators, and the home grid still reads it.
   */
  blurb?: string;
  /**
   * Where the pane's door is, with the shell nav on (`shellNavOn`).
   * `sidebar`, the default, puts it in its team's group. `account` puts it in
   * the account menu at the sidebar's foot, for a page about the member
   * rather than a place to work. Organisation is an app in Admin, not an
   * account page (owner, 2026-10-09).
   */
  door?: "sidebar" | "account";
  /**
   * A preference about the member, not an app: My Profile, Appearance. It
   * opens from the account menu and never shows in All apps.
   */
  setting?: true;
  /**
   * The agent this app's assistant runs (`navigation_shell.md` §5.1, the
   * `agent` field). The run badge (WS-51 S1, `lib/runActivity.ts`) counts a
   * live run of this agent on this pane. The first pane that names an agent
   * owns it, and an agent no pane names counts on Chat.
   */
  agent?: string;
  /**
   * The app's Home (`navigation_shell.md` §4.6.6, D253, AH-1). `href` is the
   * route of the Home, such as `/projects/home`. The old first page keeps its
   * route, so every old link still works (R6). `regions` names the card
   * component of each region of the frame (`components/appHome/`). The
   * sidebar opens `home.href` only while `APP_HOME_ORGS` holds the org
   * (`paneOpenHref`). `nav.test.ts` fails when `home.href` is no route.
   */
  home?: PaneHome;
};

/** The `home` field of a pane (§4.6.6). */
export type PaneHome = {
  href: string;
  regions: {
    numbers?: string;
    places?: string;
    needs?: string;
    recent?: string;
  };
};

/** "Open on" for one app (§4.6.5): its Home, or where the member left off. */
export type OpenOnChoice = "home" | "last";

/**
 * The href the sidebar opens for a pane (AH-1). The ONE rule, and both
 * links of `NavLink` use it.
 *
 * - A pane with no `home`, or the flag off, opens `pane.href`, as before.
 *   A failed shell read reads as the flag off.
 * - "Home", the default, opens `home.href`.
 * - "Where I left off" opens the last route of the app on this device. It
 *   never opens `home.href`. With no route kept, or a route outside the
 *   app, it opens `pane.href`, the old first page.
 */
export function paneOpenHref(
  pane: Pick<NavPane, "href" | "home">,
  a: { appHome: boolean; openOn?: OpenOnChoice | null; lastRoute?: string | null },
): string {
  const home = pane.home;
  if (!home || !a.appHome) return pane.href;
  if (a.openOn !== "last") return home.href;
  const last = a.lastRoute;
  // `isInAppPath` is the one rule of an in-app path (AGENTS.md rule 4). The
  // prefix keeps the route inside this app.
  const inApp =
    typeof last === "string" &&
    isInAppPath(last) &&
    (last === pane.href || last.startsWith(`${pane.href}/`));
  if (!inApp || last === home.href || last.startsWith(`${home.href}/`)) return pane.href;
  return last;
}

/**
 * A pane's team. `personal` is the member's own work, `across` is shared
 * with their teams, `studio` makes things with AI, and `admin` runs the
 * organization. A Center's slug may also stand here (§5.1).
 */
export type PaneTeam = "personal" | "across" | "studio" | "admin" | (string & {});

export type NavSection = {
  id: string;
  label: string;
  /** When true the section heading is rendered as a smaller, muted subheading
   *  (like AI Studio / Admin) instead of a prominent section header. */
  sub?: boolean;
  items: NavPane[];
};

/**
 * Whether `preview` panes are restored to the navigation.
 *
 * The one escape hatch (`launch_surface.md` §3.3). A **build-time** Next
 * variable, so flipping it is a redeploy of the control plane — CLAUDE.md §4's
 * ship-dark posture — and it changes NOTHING about authorization: a preview
 * pane restored to the nav is still refused by the gateway to a member without
 * the grant.
 *
 * Read through a function rather than inlined at module scope so tests can
 * exercise both sides without reloading the module graph.
 */
export function previewAppsVisible(
  env?: Record<string, string | undefined>,
): boolean {
  // ⚠️ The LITERAL member expression is the only form Next inlines into the
  // browser bundle — see `src/lib/publicFlags.test.ts`.
  // A defaulted `env = process.env` reads the `{}` polyfill in a browser, so
  // the flag is permanently false and every test still passes, because each
  // test hands the function an env object of its own.
  const raw = env
    ? env.NEXT_PUBLIC_SHOW_PREVIEW_APPS
    : process.env.NEXT_PUBLIC_SHOW_PREVIEW_APPS;
  return raw === "1" || raw === "true" || raw === "on";
}

export const NAV_SECTIONS: NavSection[] = [
  // ── Personal Center — the user's own slice of every personal app ──────
  {
    id: "personal",
    label: "Personal Center",
    items: [
      // WS-AP AP-2a (`waiting_on_me.md` §5.1). The first item of Personal
      // Center, so it sits under My Day. Team `personal`, never `across`.
      // ⚠️ `preview` until AP-2c, which makes it `live`, with `LIVE_SET` and
      // `launch_surface.md` §2 in the same PR.
      // No `feature`: every member has a list of their own, as `/integrations`
      // has no gate. The gateway answers 404 for an org that is off, and the
      // page shows its off state. No nav filter hides the row on a 404.
      {
        href: "/waiting",
        team: "personal",
        blurb: "What waits on you: agents, approvals, decisions",
        label: "Waiting",
        icon: "Hourglass",
        note: "Every agent question, approval and decision that waits on you",
        launch: "preview",
      },
      {
        href: "/tasks",
        team: "personal",
        blurb: "Your to-do list, and the work given to you",
        label: "My Tasks",
        icon: "CheckSquare",
        note: "Your tasks, and your view of the company's",
        feature: "tasks",
        // WS-64 OP-4, the owner's flip (2026-10-25): My Tasks is now the
        // My work section of Projects, and `/tasks` redirects there while
        // `NEXT_PUBLIC_PROJECTS_MY_WORK` is on. The route and its grant stay.
        launch: "preview",
        agent: "task-manager",
      },
      // Calendar — D54 (2026-08-24, board WS-39 S2). Lifted out of `/tasks`,
      // where it had been a view mode rather than a destination.
      //
      // ⚠️ Gated on `feature:tasks`, NOT a new `feature:calendar`, and that is
      // deliberate. A new slug is a grant nobody holds: minting one would ship
      // this app DARK to every existing member, and un-darkening it is an
      // owner-gated role write (`work_plan.md` §6, the WS-24 (d) class) on top
      // of a migration that has to reach a box first (H-1). Riding the grant
      // that already covers this surface keeps reachability exactly as it is
      // today — the calendar was inside Tasks, so everyone with Tasks had it.
      //
      // `live`, not `preview`: the surface ships today inside a live app, so
      // holding it back would WITHDRAW a capability customers already have.
      // That is why `launch_surface.md` §2's live set is nine and not eight.
      {
        href: "/calendar",
        team: "personal",
        blurb: "Plan your day and block time to focus",
        label: "Calendar",
        icon: "Calendar",
        note: "When your work happens — timeboxing, day plan, focus",
        feature: "tasks",
        launch: "live",
      },
      // Deliberately UNGATED, and it must stay that way (D-PC-15).
      // `feature:people` gates the DIRECTORY — other people — and is
      // `is_default false`; your own record is not the directory. Gating this
      // hid the one surface whose entire purpose is "every person maintains
      // their own profile" from everybody who had not been granted the roster.
      {
        href: "/people/me",
        team: "personal",
        blurb: "Your skills, CV and working hours",
        door: "account",
        setting: true,
        label: "My Profile",
        icon: "User",
        note: "Your skills, CV, working hours — what the assignment AI reads",
        launch: "live",
      },
      // ⚠️ "My Access" is NOT a pane any more (owner directive, 2026-10-05:
      // "remove my access from the sidebar and fold it into the People's
      // app"). It is the "My access" tab of the People app, at
      // `/people/access`, beside My profile, and it is still UNGATED
      // (`lib/access.ts` ALWAYS_ALLOWED). Do not put it back here. The People
      // layout shows the two personal tabs even to a member without
      // `feature:people`, so that member still has a door to it.
      {
        href: "/dashboard",
        team: "personal",
        label: "Dashboard",
        icon: "LayoutDashboard",
        note: "Your day across your apps · company view today",
        feature: "dashboard",
        // Held back: the pane is the COMPANY view today; the personal one is
        // WS-15. Shipping it as "your day" would misdescribe what it shows.
        launch: "preview",
      },
      {
        href: "/email",
        team: "personal",
        blurb: "Read, sort and answer your email, with AI help",
        // "My Email" since 2026-10-08 (owner): the member's own mailbox,
        // apart from any shared team inbox a later app may add.
        label: "My Email",
        icon: "Mail",
        note: "AI-powered inbox",
        feature: "email",
        // `live` since 2026-10-02, by owner decision of 2026-10-01 (H-21,
        // WS-17 EM-T3b). A member connects Microsoft 365 from inside the app,
        // with no setup step. `launch_surface.md` §2 moved in the same change.
        launch: "live",
        agent: "email-assistant",
      },
      {
        href: "/whatsapp",
        team: "personal",
        blurb: "Your WhatsApp Business chats, with AI help",
        // `preview` since 2026-11-30, by owner decision (D241.18, QW-4). By
        // D241.14, no app connects the WhatsApp of a person, and the
        // organization's numbers stay. The routes, the API, the tests and the `whatsapp` feature
        // stay too. `launch_surface.md` §2 moved in the same change.
        label: "My WhatsApp",
        icon: "MessageSquare",
        note: "AI-powered WhatsApp inbox",
        feature: "whatsapp",
        launch: "preview",
      },
      {
        href: "/notes",
        team: "personal",
        label: "Notes",
        icon: "StickyNote",
        note: "AI note taker",
        feature: "notes",
        launch: "preview", // WS-19 incomplete
      },
      {
        href: "/memory",
        team: "personal",
        label: "Memories",
        icon: "Brain",
        note: "Facts · episodic · knowledge graph",
        feature: "memory",
        // Held back: an operator-grade surface. It shows the machinery, not a
        // thing a customer has a reason to open.
        launch: "preview",
      },
      {
        href: "/artifacts",
        team: "personal",
        blurb: "The files your chats made",
        label: "Artifacts",
        icon: "FolderOpen",
        note: "Chat files · agent workspaces",
        feature: "artifacts",
        // Live since 2026-10-13, by owner direction (D99, NS-6 slice 6c): the
        // files of each chat, "accessed via the artifacts app". It opens on
        // the member's chats now, not on the agents' workspaces.
        launch: "live",
      },
    ],
  },

  // ── Apps — the shared surfaces (was "Centers" before D49) ─────────────
  {
    id: "apps",
    label: "Apps",
    items: [
      // ONE pane, not one per Center. A Center item was always (app + scope),
      // and forking the app per department is the bloat failure mode
      // department_centers.md §1 rule 2 says to refuse in review. `?center=`
      // still pre-filters the tree for a link that carries it; the server's
      // grants are what actually scope the data.
      {
        href: "/projects",
        team: "across",
        blurb: "Plan and track your teams' projects and tasks",
        label: "Projects",
        icon: "FolderKanban",
        note: "Departments, projects and team tasks",
        feature: "projects",
        launch: "live",
        agent: "projects-assistant",
        // AH-3 (task 5130, navigation_shell.md §4.6.7): the Projects Home.
        // The sidebar opens it only while APP_HOME_ORGS holds the org
        // (`paneOpenHref`). `/projects` keeps its route (R6).
        home: PROJECTS_HOME,
      },
      {
        href: "/crm",
        team: "across",
        blurb: "Track leads, deals and customers in one pipeline",
        label: "CRM",
        icon: "KanbanSquare",
        note: "Pipeline, leads and customers",
        feature: "crm",
        // `live` since 2026-10-11 - owner, in chat ("Promote CRM to live
        // now"), taking the live set from ELEVEN to TWELVE (WS-53 CRM-L2).
        // This line, `launch_surface.md` section 2 and `nav.test.ts` move together.
        launch: "live",
        // WS-53 CRM-X2. Today this feeds the run badge only: a run of the CRM
        // assistant counts on the CRM, not on Chat. The shell's assistant
        // dock (NS-6 slice 6b) is not built, so nothing docks it yet.
        agent: "crm-assistant",
        // AH-5 (task 5136, navigation_shell.md §4.6.9a): the CRM Home. The
        // sidebar opens it only while APP_HOME_ORGS holds the org
        // (`paneOpenHref`). `/crm` keeps its route (R6).
        home: CRM_HOME,
      },
      {
        href: "/people",
        team: "across",
        blurb: "Find a colleague, their skills and who is out",
        label: "People",
        icon: "Users",
        note: "Directory, skills and org chart",
        feature: "people",
        // `live` since 2026-09-20 — owner decision, taking the live set from
        // NINE to TEN. Held back until now because the directory had never
        // loaded (PR #306: the BFF proxy was a REQUIRED catch-all, so the
        // bare path 404'd for its whole life) and because no member ever got
        // a `people` row, so it rendered empty even once it did load.
        // Both are fixed, and the roster sync (H-124) seeds it.
        //
        // ⚠️ `feature:people` is `is_default false`, so promoting the pane
        // does NOT make it visible to anybody who has not been granted the
        // slug — the owner's `*` matches, an ordinary member's grants do not.
        // Launch status answers *are we offering it*; the grant answers *may
        // this member reach it*, and they stay two questions.
        launch: "live",
      },
      {
        href: "/knowledge",
        team: "across",
        blurb: "What the company knows, written down",
        label: "Knowledge",
        icon: "BookOpen",
        note: "Spaces, pages and connected folders",
        feature: "knowledge",
        // `live` since 2026-10-18 (WS-61 KB-12), by owner decision in chat
        // (H-21), taking the live set from FOURTEEN to FIFTEEN. It was
        // `preview` from KB-0. Its two jobs, "Write a page" and "Find in
        // Knowledge", landed with the promotion (`lib/shell/registry.ts`).
        // It has no agent: the orchestrator holds the Knowledge tools
        // (`knowledge_base.md` §11).
        //
        // ⚠️ The gateway answers only for an org on `KNOWLEDGE_ORGS` (`*` on
        // production). For any other org the app shows its off state.
        launch: "live",
      },
      // TC-4 (task 6038, `team_chats.md` §8). `live` since 2026-12-11, by owner
      // decision on task 6039 (TC-L1, task 6161). ⚠️ The gateway answers only
      // for an org on `TEAM_CHATS_ORGS`, which is `*` on production. For any
      // other org the page says that Team chats is not on yet. The feature is `chat`, because the
      // gateway gates each `/team-chats` route on it.
      {
        href: "/team-chats",
        team: "across",
        blurb: "Read the company's group chats in one place",
        label: "Team chats",
        icon: "MessagesSquare",
        note: "The messages of the company's groups",
        feature: "chat",
        launch: "live",
      },
      // MAP-2 (task 5811, `proactive_agent.md` §13.10). ⚠️ `preview`: it joins
      // the live nav only after the owner approves the preview (D145), with
      // `LIVE_SET` and `launch_surface.md` §2 in the same PR. The gateway also
      // answers 404 while `COMPANY_MAP_ORGS` does not hold the org, and the page
      // then says that the map is not on. The feature is `crm`, because the map
      // reads the CRM routes, and the CRM access rule decides who sees them.
      {
        href: "/company-map",
        team: "across",
        blurb: "See where the money of sales comes in and leaks",
        label: "Company map",
        icon: "Network",
        note: "From an enquiry to an order won, with the leaks of each stage",
        feature: "crm",
        launch: "preview",
      },
      // The six Center landing pages, kept as `preview` so they remain
      // reachable with the flag on and by URL always (D49 / launch_surface.md
      // §5). Derived from CENTERS rather than transcribed, so registering a
      // Center cannot silently drop its page — the registry stays the one
      // source of truth even though nothing navigates here today.
      ...CENTERS.map((c): NavPane => ({
        href: `/centers/${c.slug}`,
        label: c.name,
        icon: c.icon,
        note: c.tagline,
        feature: c.feature,
        launch: "preview",
        team: "across",
      })),
    ],
  },

  // ── AI Studio — create things; each object is personally or team scoped ──
  {
    id: "ai-studio",
    label: "AI Studio",
    sub: true,
    items: [
      {
        href: "/chat",
        team: "studio",
        blurb: "Ask the AI assistant, or have it do the work",
        label: "Chat",
        icon: "MessageCircle",
        note: "AI conversations · sessions · rooms",
        feature: "chat",
        launch: "live",
      },
      {
        href: "/studio",
        team: "studio",
        blurb: "Build apps, workflows and skills for your company",
        label: "Studio",
        icon: "Hammer",
        note: "Apps · workflows · skills in one library",
        feature: "studio", // ai_studio.md §14 J1: the gate of every /studio route
        launch: "live", // ai_studio.md §14 A1: the one library pane. Live for the beta (D179)
        agent: "app-builder", // until G3 gives the dock `studio-builder`
      },
    ],
  },

  // ── Admin — platform configuration and governance ─────────────────────
  {
    id: "admin",
    label: "Admin",
    sub: true,
    items: [
      {
        href: "/approvals",
        team: "admin",
        blurb: "Check what the AI will send before it goes out",
        label: "Approvals",
        icon: "ShieldCheck",
        note: "Action Broker · outward writes awaiting review",
        feature: "approvals",
        launch: "live",
      },
      {
        // The one admin destination for the organization: members & roles,
        // seat assignments and branding as tabs (launch_surface.md §6.2).
        // `/settings/members` redirects here. British spelling is the owner's.
        // ⚠️ Its door is the SIDEBAR, in Admin (owner, 2026-10-09). Slice 1 put
        // it in the account menu, and an admin then found it only by opening
        // their own account. It is a place an admin works in, so it is an
        // app (`navigation_shell.md` §3.2a item 4).
        href: "/settings/organization",
        team: "admin",
        blurb: "Members, roles, seats and your brand",
        label: "Organisation",
        icon: "Building2",
        note: "Members & roles · seat assignments · branding",
        adminOnly: true,
        launch: "live",
      },
      {
        // Ungated on purpose: how the product looks to you is a personal
        // preference, not an admin capability. The org-wide default on the
        // same page is authorized at the gateway.
        href: "/settings/appearance",
        // A sidebar app in Admin, beside Organisation and Integrations, and a
        // member stars it on or off in All apps like any app (owner,
        // 2026-11-01: "keep it on the sidebar ... add or remove them in the
        // favorites"). It left the account menu.
        team: "admin",
        blurb: "Light or dark, spacing and accent colour",
        label: "Appearance",
        icon: "Palette",
        // "Themes ·" led this line until 2026-08-31. The theming engine is
        // retired — there is one look, and these three adjust it.
        note: "Colour mode · density · accent",
        launch: "live",
      },
      // ⚠️ NO MODELS ENTRY, and no route behind it either. CP-5 deleted
      // `settings/models/page.tsx` on 2026-08-28 (D32.7, §5.1): model
      // operations moved to the OPERATOR console, which is where the
      // keys and the rate card already lived. A customer never sees a
      // model, so there is nothing here to gate — `preview` was hiding
      // a surface that should not exist in this product at all.
      {
        href: "/agents",
        team: "admin",
        label: "Agent Registry",
        icon: "Bot",
        note: "Register · manage · commits · remove",
        feature: "agents",
        launch: "preview", // operator concern
      },
      {
        href: "/integrations",
        team: "admin",
        blurb: "Every tool your company has connected",
        label: "Integrations",
        icon: "Plug",
        note: "Connect AI agents · connections · API keys",
        // ⚠️ NO `feature` since 2026-10-14 (D-EA-9, WS-55 EA-4b). Every member
        // opens the app for the AI agents view, and each view gates itself:
        // the org views still need `feature:integrations` (`page.tsx`).
        // `access.ts` lists the exact path in ALWAYS_ALLOWED and keeps
        // `/integrations` in HREF_FEATURES for any sub-route.
        // Live on 2026-10-13, by owner decision in chat ("I still don't see
        // the integrations app ... turn it on"). launch_surface.md §2.
        launch: "live",
      },
      {
        href: "/observability",
        team: "admin",
        label: "Live Activity",
        icon: "Activity",
        note: "Agent & model activations in real time",
        feature: "observability",
        launch: "preview", // operator concern
      },
      // NO BILLING ENTRY YET — deliberately, and unchanged by D49. The billing
      // console is built and reachable by URL, but the Control Plane it reads
      // from is undeployed ("where it runs is an open owner decision",
      // work_plan.md §2 WS-31), so the page fails closed with "Billing is not
      // configured for this deployment". Promoting it into the sidebar hands
      // every customer admin a menu item that always errors, in our internal
      // environment-variable vocabulary. It is not a `preview` pane because it
      // is not a pane at all; this entry goes in when the Console has
      // somewhere to run.
    ],
  },
];

/** Flat list of all nav panes — kept for backward compatibility. */
export const PANES: NavPane[] = NAV_SECTIONS.flatMap((s) => s.items);

/** Every pane we ship today, in sidebar order. The `launch_surface.md` §2 set. */
export const LIVE_PANES: NavPane[] = PANES.filter((p) => p.launch === "live");

/** Whether this pane is offered at all, given the preview flag. */
export function isLaunched(pane: NavPane, previewVisible: boolean): boolean {
  return pane.launch === "live" || previewVisible;
}

/**
 * Drop panes the member cannot reach, and any section left empty.
 *
 * Presentation only — the gateway authorizes every request regardless of what
 * the sidebar shows. Two filters, applied in this order:
 *
 *   1. **Launch status.** A `preview` pane is not offered, whatever the member
 *      holds (`launch_surface.md` §3). The preview flag restores it.
 *   2. **Access.** The member's resolved features, or the admin flag.
 *
 * ⚠️ **`allowedFeatures === null` means "not resolved yet" and returns `[]`.**
 *
 * It used to return the FULL list, on the reasoning that the nav should not
 * "flicker from complete to filtered on first paint". That reasoning had it
 * backwards: returning everything IS the flicker — the first paint after every
 * sign-in showed the entire application and then removed most of it, for
 * exactly as long as `/api/auth/me` took to answer. That race is the reported
 * "sometimes all the apps appear, sometimes they don't"
 * (`launch_surface.md` §8.1). An unresolved viewer now gets nothing, and the
 * shell renders skeleton rows of the right shape over it, so the nav never
 * shows a link it is about to take away.
 */
export function visibleSections(
  allowedFeatures: string[] | null,
  isAdmin = false,
  previewVisible: boolean = previewAppsVisible(),
): NavSection[] {
  if (allowedFeatures === null) return [];
  const allowed = new Set(allowedFeatures);
  return NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter((p) => {
      if (!isLaunched(p, previewVisible)) return false;
      if (p.adminOnly) return isAdmin;
      return !p.feature || allowed.has(p.feature);
    }),
  })).filter((section) => section.items.length > 0);
}
