"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode, type RefObject } from "react";
import { useRovingRows } from "@/lib/shell/rovingFocus";
import { useSession, signOut } from "next-auth/react";
import { forgetThisDevice } from "@/lib/push";
import { clearOutbox } from "@/lib/chatOutbox";
import { useHeldWithInstalls, useInstallNav } from "@/lib/shell/packageManifest";
import { NAV_SECTIONS, PANES, paneOpenHref, visibleSections, type NavPane, type NavSection } from "@/lib/nav";
import { useAccess } from "@/components/AccessProvider";
import { shouldPollWorkspace } from "@/lib/access";
import { autoFoldEnabled, floatingOpen, isWorkEvent, shouldFold } from "@/lib/sidebarFold";
import Icon, { themedIcon } from "@/components/Icon";
import NavBadge, { type NavBadgeTone } from "@/components/NavBadge";
import { useRunActivity } from "@/hooks/useActiveSessions";
import { runBadge } from "@/lib/runActivity";
import OrgBrandLockup from "@/components/OrgBrandLockup";
import { SidebarFoldButton, useSidebarFold } from "@/components/SidebarFold";
import { useDocumentLook } from "@/lib/theme/glassTokens";
import { shellDockOn } from "@/lib/shell/dockFlag";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { shellBarOn } from "@/lib/shell/registry";
import ThemeToggle from "@/components/ThemeToggle";
import { AccountFoot, MemberRow, SidebarAccountFooter, useAccounts } from "@/components/AccountSwitcher";
import AppLauncher from "@/lib/shell/AppLauncher";
import { listenForAppStore } from "@/lib/shell/appStoreFlag";
import {
  ADD_APPS_HINT,
  CHAT_PANE_HREF,
  accountLinks,
  arohSidebar,
  homePane,
  isActive,
  launcherGroups,
  shellNavOn,
  shellSidebar,
} from "@/lib/shell/shellNav";
import { SETTINGS_AREA_HREF, SETTINGS_AREA_LABEL, inSettingsArea } from "@/lib/shell/settingsArea";
import { useAgentGuidanceEnabled } from "@/lib/useAgentGuidanceEnabled";
import { useAssistantProfileEnabled } from "@/lib/useAssistantProfileEnabled";
import { latestShell, openOnOf, saveShellPrefs, useAppHomeOn, useShellPending, useShellPrefs } from "@/lib/shell/shellPrefs";
import { readLastRoutes, routeToKeep, writeLastRoute, type LastRoutes } from "@/lib/shell/lastRoute";
import { EMPTY_SHELL, starBase, toggleStar } from "@/lib/shell/presets";
import { foldHeading, isFolded, readFolds, writeFolds, type Folds } from "@/lib/shell/sidebarFolds";
import { needsLabel, needsSuffix, rowMeta, rowName } from "@/lib/shell/navNeeds";
import { useNavNeeds } from "@/lib/shell/useNavNeeds";
import { useMyDayCount } from "@/lib/shell/myDayCount";
import { chatScope } from "@/lib/sessions";
import { ContextMenu } from "@/components/ContextMenu";
import { useToast } from "@/components/ui/Toast";
import Button from "@/components/ui/Button";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { arohLook } from "@/lib/brand";

/** Mirrors gateway/routes/apps/pins.py's PinnedApp — GET /api/apps/pins. */
type PinnedApp = { slug: string; name: string; icon?: string };

// ---------------------------------------------------------------------------
// Sidebar — sectioned navigation (Apps / Configure / Build)
// RapidTool design language — refined dark theme with blue primary accent.
// ---------------------------------------------------------------------------

export default function Sidebar() {
  const pathname = usePathname();
  // The fold state has one owner, `SidebarFold.tsx`, because the fold control
  // may live in the shell bar rather than in this rail's head (owner,
  // 2026-10-09). This rail reads it, and runs the work listener below, which
  // needs to know what is inside the rail.
  const fold = useSidebarFold();
  const { collapsed: storedCollapsed, armedRef, foldForWork } = fold;
  // Hover to expand (owner, 2026-11-01: "have the sidebar open on hover ...
  // and automatically contract when I move the mouse away"). A folded rail
  // widens over the page while the pointer rests on it, and every row keeps
  // its place: only the names fade in beside the icons, so the row under the
  // pointer stays under it. The page never moves. It floats over the page
  // until it has narrowed again ("closing"), and only then takes its slot
  // back, so the page does not jump at the end. A touch never opens it.
  // Keyboard focus inside opens it. The fold control pins it open.
  const [peekPhase, setPeekPhase] = useState<"off" | "open" | "closing">("off");
  const peekTimer = useRef<number | undefined>(undefined);
  const collapsed = storedCollapsed;
  const peeking = storedCollapsed && peekPhase !== "off";
  const peekOpen = storedCollapsed && peekPhase === "open";
  const openPeek = (delay: number) => {
    if (!storedCollapsed) return;
    window.clearTimeout(peekTimer.current);
    if (peekPhase === "open") return;
    peekTimer.current = window.setTimeout(() => setPeekPhase("open"), peekPhase === "closing" ? 0 : delay);
  };
  const closePeek = (delay: number) => {
    window.clearTimeout(peekTimer.current);
    if (peekPhase === "off") return;
    peekTimer.current = window.setTimeout(() => {
      setPeekPhase("closing");
      peekTimer.current = window.setTimeout(() => setPeekPhase("off"), PEEK_SETTLE_MS);
    }, delay);
  };
  const armFold = fold.arm;
  // `placement === "bar"`: the full-width bar carries the logo and the
  // control, so this rail draws no head.
  const head = fold.placement === "rail";
  // The shell bar draws the activity control when it is on (WS-51 S3).
  const [barOn] = useState(() => shellBarOn());
  // NS-6: and the one bell, with its own flag on, beside the activity control.
  const [dockOn] = useState(() => shellDockOn());
  const [chatOn] = useState(() => shellChatOn());
  const asideRef = useRef<HTMLElement>(null);
  const { data: session } = useSession();
  // The account switcher (MT-1k A2). Off, `accounts.enabled` is false and the
  // footer below is the one this sidebar always had.
  const { accounts, reload: reloadAccounts } = useAccounts();
  const [agentUpdateCount, setAgentUpdateCount] = useState(0);
  const [pinnedApps, setPinnedApps] = useState<PinnedApp[]>([]);
  // Org access control (spec §5, seam 5): the sidebar shows only what this
  // member can reach, and only what we have launched (`launch_surface.md` §2).
  //
  // `null` while unresolved now yields NO sections, and the skeleton below
  // holds the space. It used to yield the FULL list, on the reasoning that the
  // nav should not visibly shrink on first paint — but showing everything IS
  // the shrink: every sign-in painted the complete application and then removed
  // most of it, for as long as `/api/auth/me` took. That is the reported
  // "sometimes all the apps appear, sometimes they don't" (§8.1).
  const { access, loading: accessLoading } = useAccess();
  const sections = visibleSections(
    accessLoading ? null : access.features,
    access.is_admin,
  );
  // The shell nav (NS-2, `lib/shell/shellNav.ts`). Read once: the flag is
  // build-time, and the dev override must not flip mid-session.
  const [shellNav] = useState(() => shellNavOn());
  // The Aroh shell (AROH-10d, `aroh_look.md` §8.1). The brand is fixed at
  // build time, so the server and the browser agree. An Aroh build draws its
  // own groups, the member row under the lockup and Settings in the foot. It
  // draws none of the shell nav's rows (My Day, Add apps, All apps), so
  // `navOn` is false there. A Metorite build reads `navOn` as `shellNav`.
  const aroh = arohLook();
  const navOn = shellNav && !aroh;
  // WS-63 PZ-25: the "Assistant settings" account row, only with the profile on for this org.
  const assistant = useAssistantProfileEnabled();
  // WS-MCP SW-31b: the "Agents" account row, only with guidance on for this org.
  const agents = useAgentGuidanceEnabled();
  // "Home", or "My Day" with that flag on (NS-3). Read once, as above.
  // ⚠️ Read in `useState`, as `shellNavOn` is: with the dev-only
  // `localStorage` override the server and the browser can disagree, and
  // React warns once. Production reads the build-time flag on both sides,
  // so it never disagrees. `app/page.tsx` needs `useSyncExternalStore`
  // because it swaps the whole page; a label here does not.
  const [home] = useState(() => homePane());
  const [launcherOpen, setLauncherOpen] = useState(false);
  // The hint All apps shows when "Add apps" opened it, and none otherwise.
  const [launcherHint, setLauncherHint] = useState<string | undefined>(undefined);
  const openLauncher = (hint?: string) => {
    setLauncherHint(hint);
    setLauncherOpen(true);
  };
  // STORE-1: a page (the Studio library) asks the one launcher to open as
  // the store. It opens only while the store flag is on (`appStoreFlag.ts`).
  const [launcherAt, setLauncherAt] = useState<string | undefined>(undefined);
  useEffect(() => listenForAppStore((section) => {
    setLauncherHint(undefined);
    setLauncherAt(section);
    setLauncherOpen(true);
  }), []);
  // The member's stars (owner, 2026-10-11): each category lists only the
  // apps they starred. While the first read is out, with no browser copy,
  // the skeleton holds the place (`useShellPending`). A failed read, or a
  // read that takes longer than the proxy's timeout, draws every held app.
  const shell = useShellPrefs();
  const shellPending = useShellPending(navOn && shell.loading);
  // PKG-6: the panes an install gives join "Apps" AFTER `visibleSections` and
  // the stars. With the package host off the list is empty and the SAME
  // array comes back, so the rail is as it was. The phone drawer of `AppShell`
  // calls the same hook (PKG-8a), so the two navs show the same installs.
  const railBase = aroh
    ? arohSidebar(sections, home)
    : shellNav
      ? shellSidebar(sections, shell.loading ? undefined : shell.layout)
      : sections;
  const railSections = useInstallNav(
    railBase,
    access.features,
    navOn ? { held: sections, layout: shell.loading ? undefined : shell.layout } : undefined,
  );
  // PKG-6c-2: the stars run over what the member holds WITH the installs, so a
  // hide on an install row writes the install href.
  const heldAll = useHeldWithInstalls(sections, access.features);
  useEffect(() => {
    window.clearTimeout(peekTimer.current);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the peek ends when the fold or the page changes
    setPeekPhase("off");
  }, [storedCollapsed, pathname]);
  useEffect(() => () => window.clearTimeout(peekTimer.current), []);
  // Glass: the list fades at an edge while apps sit beyond it, folded or
  // open, since a long list has no bar at rest to show that it scrolls
  // (review of GL-10, a 1366x768 window; owner, 2026-11-01: "account for when
  // we have more apps"). The head and the foot stay put, and only the list
  // scrolls.
  const navRef = useRef<HTMLElement>(null);
  // Aroh (§6a): the rows of the list are one Tab stop, and the arrow keys
  // move between them. A Metorite build keeps the tab order of the document.
  const roveNav = useRovingRows(AROH_NAV_ROWS, aroh);
  const holdNav = useCallback(
    (nav: HTMLElement | null) => {
      navRef.current = nav;
      roveNav(nav);
    },
    [roveNav],
  );
  const edges = useScrollEdges(
    navRef,
    useDocumentLook() === "glass",
    `${accessLoading}-${shellPending}-${railSections.length}-${collapsed}`,
  );
  /**
   * ONE predicate for "is there a workspace behind this person yet", used by
   * the two polls below AND by the `return null` further down.
   *
   * ⚠️ They were two separate conditions, and the polls simply did not have
   * one — which is how this sidebar came to be hidden and still hammering a
   * tenant-scoped API once a minute. Reading the same function in both places
   * is what stops that shape coming back.
   */
  const canPoll = shouldPollWorkspace(access, accessLoading);
  // The run badge (WS-51 S1): live assistant runs, counted on their app. A
  // run on a pane this rail does not show counts on Chat. A run that waits on
  // the member's answer (S2) turns the badge amber.
  const railHrefs = useMemo(
    () => new Set(railSections.flatMap((s) => s.items.map((p) => p.href))),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [railSections.map((s) => s.items.map((p) => p.href).join(",")).join("|")],
  );
  const {
    byApp: runCounts,
    needsByApp: needsCounts,
    unreadByApp: unreadCounts,
    total: runningTotal,
    needsTotal: runsWaiting,
  } = useRunActivity(railHrefs, canPoll);
  // What needs the member in each app (owner, 2026-10-11): the one feed of
  // My Day and the bell, counted on its app's row (`useNavNeeds`).
  // ⚠️ "Add apps" carries NO count (owner, 2026-11-01: "why does this have
  // a number ... the home's approvals view would have this"). What waits in
  // an app the sidebar does not show, and a chat run that waits, counts on
  // My Day, the one surface. The 2026-10-11 rule put it on Add apps.
  const heldHrefs = sections.flatMap((s) => s.items.map((p) => p.href));
  const navNeeds = useNavNeeds(shellNav && canPoll, heldHrefs);
  const appNeeds = navNeeds.counts;

  // Per-category fold state, kept per ACCOUNT (owner, 2026-10-11), so a
  // reload keeps it and another account on this browser never reads it
  // (`lib/shell/sidebarFolds.ts`). Stored as a map of FOLDED ids, so a new
  // category starts open.
  const foldScope = accessLoading ? null : chatScope(access.email, access.organization?.id);
  const [foldedSections, setFoldedSections] = useState<Folds>({});
  useEffect(() => {
    setFoldedSections(readFolds(foldScope));
  }, [foldScope]);
  // App Home (AH-1, `navigation_shell.md` §4.6). A pane with a `home` opens
  // on it while the shell read says `app_home`, unless the member chose
  // "Where I left off". `paneOpenHref` is the one rule. The last route of
  // each such app is kept per account on this device (`lastRoute.ts`).
  // ⚠️ `home` above is the Home pane of the shell. These names differ on purpose.
  const appHomeOn = useAppHomeOn();
  const [lastRoutes, setLastRoutes] = useState<LastRoutes>({});
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the browser copy loads after the first frame, as the folds do
    setLastRoutes(readLastRoutes(foldScope));
  }, [foldScope]);
  useEffect(() => {
    // With App Home off, nothing opens a kept route, so nothing is kept (AH-3).
    if (!appHomeOn) return;
    const keep = routeToKeep(pathname, PANES);
    if (!keep || !foldScope) return;
    writeLastRoute(foldScope, keep.pane, keep.route);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the kept route follows the page
    setLastRoutes((prev) => (prev[keep.pane] === keep.route ? prev : { ...prev, [keep.pane]: keep.route }));
  }, [pathname, foldScope, appHomeOn]);
  const openHrefOf = (pane: NavPane): string =>
    paneOpenHref(pane, {
      appHome: appHomeOn,
      openOn: openOnOf(shell.stored, pane.href),
      lastRoute: lastRoutes[pane.href] ?? null,
    });
  const toggleSection = (id: string) =>
    setFoldedSections((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      writeFolds(foldScope, next);
      return next;
    });

  // "Hide from sidebar" on a row (owner, 2026-10-11). The same optimistic
  // save as the star in All apps, built on the latest layout, and it goes
  // back when the server refuses it. The toast offers Undo.
  const toast = useToast();
  const canHide = navOn && shell.enabled && shell.stored !== undefined;
  const flipStar = (href: string) => {
    const base = starBase({ ...EMPTY_SHELL, ...(latestShell() ?? shell.stored) }, shell.layout);
    return saveShellPrefs({ ...base, ...toggleStar(base, heldAll, href) });
  };
  const hideFromSidebar = (pane: NavPane) => {
    // Undo puts back the layout from BEFORE the hide, exactly. A second
    // toggle would build on whatever changed since.
    const before = { ...EMPTY_SHELL, ...(latestShell() ?? shell.stored) };
    // The focus goes to the next row, as the hidden row leaves the page.
    const next = nextFocusAfterHide(asideRef.current, pane.href);
    requestAnimationFrame(() => {
      const target = next();
      target?.focus();
    });
    flipStar(pane.href).then(
      () =>
        toast.show({
          key: "sidebar-hide",
          title: `${pane.label} hidden from your sidebar.`,
          action: {
            label: "Undo",
            onClick: () => {
              saveShellPrefs(before).catch(() =>
                toast.show({ key: "sidebar-hide", variant: "error", title: "Your sidebar was not saved. Try again." }),
              );
            },
          },
        }),
      () => toast.show({ key: "sidebar-hide", variant: "error", title: "Your sidebar was not saved. Try again." }),
    );
  };
  // The row menu: at the pointer for a right-click, under the "···" for a
  // press. `trigger` gets the focus back when the menu closes.
  const [rowMenu, setRowMenu] = useState<{ pane: NavPane; x: number; y: number; keyboard: boolean; trigger: HTMLElement | null } | null>(null);
  const closeRowMenu = () => {
    const back = rowMenu?.trigger;
    setRowMenu(null);
    back?.focus();
  };
  const rowMenuFor = canHide
    ? (pane: NavPane, at: { x: number; y: number; keyboard: boolean; trigger: HTMLElement | null }) =>
        setRowMenu({ pane, ...at })
    : undefined;

  // Navigating into a folded section unfolds it (once per navigation — the
  // user can still fold it again while staying on the page).
  useEffect(() => {
    if (!pathname) return;
    setFoldedSections((prev) => {
      // The shape on screen. The shell nav groups by team, so its ids differ.
      // The FIRST owner only, as before: on /people/me the "Apps" group (it
      // holds /people) keeps the fold its member chose.
      const shape = shellNav ? shellSidebar(NAV_SECTIONS) : NAV_SECTIONS;
      const owner = shape.find((s) => s.items.some((p) => pathname.startsWith(p.href)));
      if (!owner || !prev[owner.id]) return prev;
      const next = { ...prev, [owner.id]: false };
      writeFolds(foldScope, next);
      return next;
    });
  }, [pathname, shellNav, foldScope]);

  // Poll agent list for behind_by counts — shows "N updates" badge on Agents
  useEffect(() => {
    // ⚠️ A person with NO organization must not be polled at. The `return null`
    // below hides this whole sidebar for them, and hiding a component does not
    // stop its effects — that is what put a 500 a minute into the production
    // log for nine hours. See `access.shouldPollWorkspace`.
    if (!canPoll) return;
    let alive = true;
    const check = async () => {
      try {
        const res = await fetch("/api/agent/list", {
          signal: AbortSignal.timeout(5000),
        });
        if (!res.ok || !alive) return;
        const agents = await res.json();
        if (!Array.isArray(agents) || !alive) return;
        const count = agents.reduce(
          (sum: number, a: any) =>
            sum + (typeof a.behind_by === "number" && a.behind_by > 0 ? 1 : 0),
          0,
        );
        if (alive) setAgentUpdateCount(count);
      } catch {
        // Gateway down — keep last known count
      }
    };
    check();
    const interval = setInterval(check, 60_000); // refresh every minute
    return () => {
      alive = false;
      clearInterval(interval);
    };
    // ⚠️ `canPoll`, not `[]`. It flips the moment an admin adds this person to
    // an org and they press "check again", and the badges have to start then
    // rather than on the next full reload.
  }, [canPoll]);

  // Pinned Custom Apps — same polling shape as the agent-updates badge above,
  // and gated on the same thing for the same reason.
  useEffect(() => {
    if (!canPoll) return;
    let alive = true;
    const check = async () => {
      try {
        const res = await fetch("/api/apps/pins", {
          signal: AbortSignal.timeout(5000),
        });
        if (!res.ok || !alive) return;
        const pins = await res.json();
        if (alive && Array.isArray(pins)) setPinnedApps(pins);
      } catch {
        // Gateway down — keep last known list
      }
    };
    check();
    const interval = setInterval(check, 60_000);
    return () => {
      alive = false;
      clearInterval(interval);
    };
    // ⚠️ `canPoll`, not `[]`. It flips the moment an admin adds this person to
    // an org and they press "check again", and the badges have to start then
    // rather than on the next full reload.
  }, [canPoll]);

  // Fold on the member's first work inside the app they opened from here.
  // Capture phase, so an app that stops propagation still counts as work.
  useEffect(() => {
    const onWork = (e: Event) => {
      // A script's `.click()` is not the member working.
      if (!armedRef.current || !e.isTrusted) return;
      const target = e.target instanceof Element ? e.target : null;
      if (!target) return;
      const inSidebar = !!asideRef.current?.contains(target);
      const inMain = !!target.closest("main");
      const work = isWorkEvent({
        type: e.type,
        key: (e as KeyboardEvent).key,
        button: (e as globalThis.MouseEvent).button,
      });
      // Work in the app spends the arm, whether or not it folds. A member who
      // chose "Keep it open" must not get a fold three clicks later.
      if (inMain && work && !inSidebar) armedRef.current = false;
      if (!shouldFold({ armed: true, enabled: autoFoldEnabled(), collapsed, inSidebar, inMain, work })) {
        return;
      }
      // One frame later, so the click's own handler has run. Two things need
      // that. If the click opened a menu, the fold waits for the next work
      // (`floatingOpen` says why). And the setting is read AFTER the click, so
      // "Keep it open" on the Appearance page saves before the fold looks.
      requestAnimationFrame(() => {
        if (floatingOpen(document, asideRef.current)) {
          armedRef.current = true;
          return;
        }
        if (!autoFoldEnabled()) return;
        foldForWork();
      });
    };
    document.addEventListener("click", onWork, true);
    document.addEventListener("keydown", onWork, true);
    return () => {
      document.removeEventListener("click", onWork, true);
      document.removeEventListener("keydown", onWork, true);
    };
  }, [collapsed, foldForWork, armedRef]);

  // A signed-in person with NO organization is mid-onboarding, not in a
  // workspace — AccessGate is showing them the join-vs-create chooser, and a
  // sidebar beside it (My Profile, Appearance) narrates a product
  // they have not joined (owner directive 2026-08-24, riding D51.2's "the
  // org is unmistakable": no org, no workspace chrome). Gated on the
  // resolution having LANDED — hiding on `loading` would flash the whole
  // layout on every ordinary sign-in. AFTER every hook, deliberately.
  //
  // ⚠️ The condition used to be spelt out here and NOWHERE ELSE, so the polls
  // above had no equivalent and kept running behind this `null`. Same function
  // now, so "hidden" and "quiet" cannot part company again.
  if (!canPoll) {
    return null;
  }


  return (
    <>
    {/* While it peeks, its slot stays in the row, so the page does not move. */}
    {peeking ? <div aria-hidden data-sidebar-peek-space="" className={`w-14 shrink-0 ${aroh ? "" : "glass:m-2"}`} /> : null}
    <aside
      ref={asideRef}
      data-collapsed={collapsed ? "true" : "false"}
      // The design refresh (AROH-8 stage 8b): larger rows, scoped in globals.css.
      data-design-refresh={DESIGN_REFRESH ? "" : undefined}
      data-sidebar-look={aroh ? "aroh" : undefined}
      data-peek={peekOpen ? "open" : peeking ? "closing" : undefined}
      onPointerEnter={storedCollapsed ? (e) => { if (e.pointerType !== "touch") openPeek(PEEK_OPEN_MS); } : undefined}
      onPointerLeave={storedCollapsed ? (e) => { if (e.pointerType !== "touch") closePeek(PEEK_CLOSE_MS); } : undefined}
      onFocus={storedCollapsed ? () => openPeek(0) : undefined}
      onBlur={storedCollapsed ? (e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) closePeek(0); } : undefined}
      // A fold widens <main> but fires no window `resize`, and some layouts
      // measure only on that event. Tell them once the width settles.
      onTransitionEnd={(e) => {
        // A peek floats over the page and changes no page width, so it asks
        // no layout to measure again: a forced re-measure nudged the app
        // (owner, 2026-11-01).
        if (e.target === e.currentTarget && e.propertyName === "width" && peekPhase === "off") {
          window.dispatchEvent(new Event("resize"));
        }
      }}
      // The Aroh sidebar is flush: the page colour (dark) or its own tone
      // (light), full height, with a clear divider (`aroh_look.md` §3.1).
      className={`sidebar-rail shrink-0 border-r flex flex-col overflow-hidden bg-sidebar border-sidebar-border ${
        aroh ? "" : "glass:m-2 glass:rounded-2xl glass:border-r-0 glass:glass-chrome-flat"
      } ${
        collapsed && !peekOpen ? "w-14" : "w-64"
      } ${peeking ? "absolute inset-y-0 left-0 z-40" : ""} ${peekOpen ? "shadow-2xl" : ""}`}
    >
      {/* Header. With the full-width shell bar, the bar carries the logo and
          the fold control instead, so the logo stays in view when this rail
          folds (owner, 2026-10-09). */}
      {head && (
        // One head in every state (owner, 2026-11-01: "the icon of the
        // organization ... a different kind of behavior"). Its row keeps the
        // open sidebar's width, so a folded rail shows only the mark, and a
        // peek or the open sidebar reveals the name beside it as the rail
        // widens: nothing is swapped. The mark sits on the icons' column.
        <div
          data-sidebar-head=""
          className={
            aroh
              ? "shrink-0 overflow-hidden pt-5 pb-3"
              : `shrink-0 overflow-hidden border-b border-sidebar-border glass:border-b-0 ${collapsed ? "py-3" : "py-4"} glass:pt-3 glass:pb-1`
          }
        >
          <div className="flex w-64 items-center gap-2 pl-4 pr-2">
            <div data-head-brand="" className="min-w-0 flex-1">
              {/* The customer's mark when they have uploaded one, ours when
                  they have not. One line, as the bar drew it. */}
              <OrgBrandLockup fallbackCaption="Control Plane" height={aroh && !collapsed ? 28 : 24} maxWidth={176} compact />
            </div>
            {/* WS-51 S3: with the shell bar off, this head is the top of the
                page, so the activity control sits here, beside the fold. The
                one bell (NS-6) sits before it while its flag is on. */}
            <div className="flex shrink-0 items-center gap-1">
              {/* The head holds only the fold (owner, 2026-11-01). The bell is
                  the Needs you row, the runs show on the Chat row and in the
                  Ask bar, and the Ask bar opens the assistant. */}
              <SidebarFoldButton />
            </div>
          </div>
        </div>
      )}

      {/* The Aroh member row (§8.1): the avatar, the name and an Online dot,
          under the lockup. Its menu holds My Profile, the colour mode and
          Sign Out. It is the account control of every Aroh frame, so the foot
          below draws no second one. */}
      {aroh ? <MemberRow collapsed={collapsed} sections={sections} /> : null}

      {/* Nav sections */}
      {/* `scrollbar-thin` is not cosmetic here. Without it this container gets the
          platform's default scrollbar, which on Linux/Windows is ~15px wide with
          stepper arrows, and paints a light-grey bar down a dark sidebar. The
          themed utility already existed in globals.css; this scroller just never
          opted in. */}
      {/* ⚠️ The FOLDED rail hides its bar instead (task 998). A thin bar still
          takes 8-11px of the 56px rail, and the icons are flex items, so they
          shrank to fit: 9px where "All apps" drew 18px. The rail still scrolls
          by wheel, touch and focus. Fence: `e2e/sidebar-rail-icons.spec.ts`. */}
      {/* `key` swaps the whole list on a fold, so the new shape fades in while
          the width moves (`.sidebar-swap`), rather than snapping. */}
      <nav
        data-guide="home.app-list"
        aria-label={aroh ? AROH_NAV_LABEL : undefined}
        ref={holdNav}
        key={collapsed ? "rail" : "full"}
        data-more-below={edges.below ? "" : undefined}
        data-more-above={edges.above ? "" : undefined}
        className={`sidebar-swap flex flex-col flex-1 overflow-y-auto overflow-x-hidden glass:overscroll-contain ${
          collapsed ? "scrollbar-hide" : "scrollbar-thin"
        }`}
      >
        {accessLoading || shellPending ? (
          <NavSkeleton collapsed={collapsed} />
        ) : (
          <>
          {navOn && (
            // The same column as a group's items, so Home lines up with them.
            <div className={collapsed ? "flex flex-col gap-1 p-2 pb-0" : "flex flex-col gap-0.5 px-2 pt-2"}>
              {/* My Day holds what needs the member: one row, one page. */}
              <MyDayRow
                pane={home}
                active={isActive(pathname, home.href)}
                count={navNeeds.total}
                waiting={runsWaiting}
                collapsed={collapsed}
                onNavigate={armFold}
              />
              {chatOn ? (
                <ChatRow collapsed={collapsed} running={runningTotal} active={isActive(pathname, CHAT_PANE_HREF)} onNavigate={armFold} />
              ) : null}
            </div>
          )}
          {railSections.map((section) => {
            const holdsCurrent = section.items.some((p) =>
              shellNav || aroh ? isActive(pathname, p.href) : pathname?.startsWith(p.href),
            );
            return (
            <NavSectionBlock
              key={section.id}
              section={section}
              pathname={pathname}
              collapsed={collapsed}
              // An Aroh group has a plain cap and never folds.
              folded={aroh ? false : isFolded(foldedSections, section.id, holdsCurrent)}
              holdsCurrent={navOn && holdsCurrent}
              onRowMenu={rowMenuFor}
              menuHref={rowMenu?.pane.href ?? null}
              onToggle={() => toggleSection(section.id)}
              onNavigate={armFold}
              agentUpdateCount={agentUpdateCount}
              runCounts={runCounts}
              needsCounts={needsCounts}
              unreadCounts={unreadCounts}
              appNeeds={appNeeds}
              appFloors={navNeeds.floors}
              pinnedApps={pinnedApps}
              shellNav={shellNav || aroh}
              aroh={aroh}
              openHref={openHrefOf}
            />
            );
          })}
          {navOn && (
            <AddAppsRow collapsed={collapsed} onOpen={() => openLauncher(ADD_APPS_HINT)} />
          )}
          </>
        )}
      </nav>

      {rowMenu && (
        <ContextMenu
          x={rowMenu.x}
          y={rowMenu.y}
          autoFocus={rowMenu.keyboard}
          onClose={closeRowMenu}
          items={[
            {
              kind: "item",
              label: "Hide from sidebar",
              icon: themedIcon("EyeOff"),
              onSelect: () => hideFromSidebar(rowMenu.pane),
            },
            {
              kind: "item",
              label: "Open in new tab",
              icon: themedIcon("ExternalLink"),
              onSelect: () => window.open(rowMenu.pane.href, "_blank", "noopener"),
            },
          ]}
        />
      )}

      {/* All apps (NS-2): every app the member holds, each with its purpose. */}
      {navOn && !accessLoading && launcherGroups(sections).length > 0 && (
        <div className={`border-t border-sidebar-border ${collapsed ? "flex justify-center p-2" : "px-2 py-2"}`}>
          <button
            type="button"
            onClick={() => openLauncher()}
            title={collapsed ? "All apps" : undefined}
            aria-label="All apps"
            aria-haspopup="dialog"
            // `cc-link`: the house focus ring, as the account foot wears it.
            data-rail-row={collapsed ? "" : undefined}
            className={`cc-link flex items-center rounded-lg glass:rounded-row text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground tech-transition ${
              collapsed ? "w-full justify-center p-2.5" : "w-full gap-2.5 px-3 py-2 text-[13px] glass:text-subhead font-medium"
            }`}
          >
            <Icon name="LayoutGrid" size={collapsed ? 18 : 16} className="glass:text-muted-foreground" />
            {collapsed ? <RailPeekLabel>All apps</RailPeekLabel> : <span>All apps</span>}
          </button>
        </div>
      )}
      {shellNav && (
        <AppLauncher
          open={launcherOpen}
          onClose={() => {
          setLauncherOpen(false);
          setLauncherAt(undefined);
        }}
          sections={sections}
          pathname={pathname}
          hint={launcherHint}
          startAt={launcherAt}
        />
      )}

      {/* The foot. With the shell bar on, it is the account row, and its
          one menu holds the accounts, the member's pages and the settings
          (owner, 2026-10-14). The classic frame keeps its account foot. */}
      {/* Aroh: Settings alone, above the hill (§8.1). The account is the
          member row at the head, so an Aroh build draws no account foot. */}
      {aroh ? (
        <ArohSettingsFoot collapsed={collapsed} active={inSettingsArea(pathname)} onNavigate={armFold} />
      ) : (
      <>
      {barOn ? (
        // With the shell nav off, this rail already lists My Profile and
        // Appearance, so the menu gets none of the account rows (the rule the
        // old foot kept with `you`). It keeps the colour mode.
        <AccountFoot collapsed={collapsed} sections={shellNav ? sections : []} layout={shellNav} />
      ) : (
        <SidebarAccountFooter
          collapsed={collapsed}
          accounts={accounts}
          reload={reloadAccounts}
          you={shellNav ? accountLinks(sections, { assistant, agents }) : undefined}
        />
      )}
      {!barOn && !shellNav && !accounts.enabled && !collapsed && (
        <div className="border-t border-sidebar-border px-4 py-3">
          {session?.user ? (
            <div className="flex items-center justify-between">
              <div className="min-w-0 flex-1">
                <div className="truncate text-[11px] font-medium text-sidebar-foreground/90">
                  {session.user.name ?? session.user.email ?? "Signed in"}
                </div>
                <div className="truncate text-[10px] text-muted-foreground">
                  {session.user.email}
                </div>
              </div>
              <button
                // WS-66 PN-1: forget this device's push first. It never
                // throws and gives up after a few seconds.
                onClick={() => {
                  clearOutbox(); // HRD-17b: no waiting message outlives the member
                  void forgetThisDevice().then(() => signOut({ callbackUrl: "/signin" }));
                }}
                className="ml-2 shrink-0 rounded-lg p-1.5 text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground tech-transition"
                title="Sign out"
              >
                <Icon name="LogOut" size={14} />
              </button>
              <ThemeToggle />
            </div>
          ) : session === undefined ? (
            <div className="text-[11px] text-muted-foreground">Loading session…</div>
          ) : (
            <div className="text-[11px] text-muted-foreground">Phase 1 &middot; Self-Mutation Loop</div>
          )}
        </div>
      )}
      </>
      )}
    </aside>
    </>
  );
}

// ---------------------------------------------------------------------------
// The Aroh rows (AROH-10d, task 6048, `aroh_look.md` §8.1)
// ---------------------------------------------------------------------------

/** The one stroke of every icon in the Aroh shell (`aroh_look.md` §5). */
export const AROH_ICON_STROKE = 1.75;

/** The name of the Aroh sidebar's `<nav>` landmark (§6a). The phone drawer uses it too. */
export const AROH_NAV_LABEL = "Main";

/** The rows of the Aroh nav that take the focus: each link and each button in it. */
export const AROH_NAV_ROWS = "a[href], button:not([disabled])";

/**
 * The tone of an Aroh sidebar row. The open app takes a soft fill of the
 * accent and a 3 px bar of the accent on its left. Its label and its icon
 * take the active ink of the brand layer (`--aroh-active-ink`, AROH-10b),
 * which reads at AA on the fill. Every colour is a token. No row has an
 * outline in the accent (§6).
 */
export function arohRowTone(active: boolean): string {
  return active
    ? "relative bg-gradient-to-r from-primary/25 to-primary/10 text-[color:var(--aroh-active-ink)] before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full before:bg-primary before:content-['']"
    : "text-sidebar-foreground hover:bg-sidebar-accent";
}

/**
 * The icon of an Aroh row: the active ink of the brand layer
 * (`--aroh-active-ink`) on the open app, and the row's own ink elsewhere, as
 * the mockups draw it.
 */
export function arohIconTone(active: boolean): string {
  return active ? "text-[color:var(--aroh-active-ink)]" : "text-sidebar-foreground/80";
}

/**
 * The weight of an Aroh row label: 600 on the open row and 500 elsewhere
 * (`aroh_look.md` §6a, decision 21). The open row then differs by more than
 * colour. The weight and the ink of the open row are tokens of the brand
 * layer (AROH-10b): `--aroh-active-weight` and `--aroh-active-ink`.
 */
export function arohLabelWeight(active: boolean): string {
  return active ? "[font-weight:var(--aroh-active-weight)]" : "font-medium";
}

/**
 * The foot of the Aroh sidebar: Settings, above the faint hill. The row
 * opens the Settings area (AROH-10g, `settingsArea.ts`), and it is the open
 * row on every page of the area. The hill is the class `aroh-sidebar-hill`
 * of the brand layer (AROH-10b). The foot draws no account: the member row
 * at the head holds it. The phone drawer of `AppShell` draws the same foot,
 * and adds its "Desktop view" row as `children`. It also puts its door to the
 * run panel beside Settings as `aside`, so the drawer's head row keeps its
 * width for the organization name (task 6144).
 */
export function ArohSettingsFoot({
  collapsed,
  active,
  onNavigate,
  aside,
  children,
}: {
  collapsed: boolean;
  active: boolean;
  onNavigate: (e: MouseEvent) => void;
  /** A control on the Settings row, after the link. Only the phone drawer has one. */
  aside?: ReactNode;
  /** A row under Settings. Only the phone drawer has one. */
  children?: ReactNode;
}) {
  const settings = (
      <Link
        href={SETTINGS_AREA_HREF}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        aria-label={collapsed ? SETTINGS_AREA_LABEL : undefined}
        title={collapsed ? SETTINGS_AREA_LABEL : undefined}
        data-nav-row={SETTINGS_AREA_HREF}
        data-rail-row={collapsed ? "" : undefined}
        className={`cc-link flex items-center rounded-xl tech-transition ${arohRowTone(active)} ${
          collapsed ? "justify-center p-2.5" : "gap-3 px-3 py-2.5"
        }`}
      >
        <Icon name="Settings" size={20} strokeWidth={AROH_ICON_STROKE} className={`shrink-0 ${arohIconTone(active)}`} />
        {collapsed ? (
          <RailPeekLabel weight={arohLabelWeight(active)}>{SETTINGS_AREA_LABEL}</RailPeekLabel>
        ) : (
          <span className={`min-w-0 truncate text-[15px] ${arohLabelWeight(active)}`}>{SETTINGS_AREA_LABEL}</span>
        )}
      </Link>
  );
  return (
    <div
      data-aroh-foot=""
      // The folded rail is 56px wide. The hill would squeeze into a spike
      // there, so only the open sidebar draws it.
      className={`shrink-0 border-t border-sidebar-border ${collapsed ? "flex flex-col p-2" : "aroh-sidebar-hill px-3 pt-3 pb-14"}`}
    >
      {aside ? (
        <div className="flex items-center gap-2">
          <div className="min-w-0 flex-1">{settings}</div>
          {aside}
        </div>
      ) : (
        settings
      )}
      {children}
    </div>
  );
}

// ---------------------------------------------------------------------------
// "Add apps" — the last item of the list (owner, 2026-10-11)
// ---------------------------------------------------------------------------

/**
 * The way to add an app, always at the end of the list, so a member who
 * starred nothing still sees where to start. It opens All apps, where the
 * star on each app says what the sidebar shows.
 *
 * ⚠️ It takes the geometry of `NavLink` on purpose, and not that of
 * `RailRow`. The block is `px-2`, the row is `px-3 py-2`, and the icon
 * column is the same, so its icon sits in line with the app icons above it,
 * open or folded. `e2e/shell-presets.spec.ts` measures that. It is a button
 * that opens a dialog, not a place, so it has no active state. `cc-link`
 * gives both forms the house focus ring, as the account foot wears it.
 *
 * It carries no count (owner, 2026-11-01). It is a door, not a place where
 * things wait: My Day counts what waits in an app the sidebar does not show.
 */
function AddAppsRow({ collapsed, onOpen }: { collapsed: boolean; onOpen: () => void }) {
  if (collapsed) {
    return (
      <div className="flex flex-col gap-1 p-2" data-nav-add-apps="">
        <button
          type="button"
          onClick={onOpen}
          title="Add apps"
          aria-label="Add apps"
          aria-haspopup="dialog"
          data-rail-row=""
          className="cc-link relative flex items-center justify-center rounded-lg glass:rounded-row p-2.5 text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground tech-transition"
        >
          <Icon name="Plus" size={18} className="shrink-0 glass:text-muted-foreground" />
          <RailPeekLabel>Add apps</RailPeekLabel>
        </button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-0.5 px-2 py-1.5" data-nav-add-apps="">
      <button
        type="button"
        onClick={onOpen}
        aria-haspopup="dialog"
        className="cc-link rounded-lg glass:rounded-row px-3 py-2 text-left text-sm text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground tech-transition"
      >
        <span className="flex items-center gap-2.5">
          <Icon name="Plus" size={16} />
          <span className="text-[13px] glass:text-subhead">Add apps</span>
        </span>
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Nav skeleton — what an unresolved viewer sees

// ---------------------------------------------------------------------------

/**
 * Placeholder rows held while access resolves (`launch_surface.md` §8.1).
 *
 * The rail is a fixed width and the sections are a known shape, so the honest
 * thing to draw before we know WHICH panes this member has is the right number
 * of rows in the right places — not a guess at their contents, and not an empty
 * rail that then fills. Nothing here is a link, so there is nothing to click
 * that could turn out not to exist.
 */
/**
 * Whether a scroller holds more above and below its visible edges. `on`
 * false skips the work and says no. `content` changes when the list does, so
 * a list that loads after the first paint is measured again.
 */
function useScrollEdges(
  ref: RefObject<HTMLElement | null>,
  on: boolean,
  content: string,
): { above: boolean; below: boolean } {
  const [edges, setEdges] = useState({ above: false, below: false });
  useEffect(() => {
    const el = ref.current;
    if (!on || !el) {
      setEdges({ above: false, below: false });
      return;
    }
    const check = () => {
      const above = el.scrollTop > 1;
      const below = el.scrollTop + el.clientHeight < el.scrollHeight - 1;
      setEdges((prev) => (prev.above === above && prev.below === below ? prev : { above, below }));
    };
    check();
    el.addEventListener("scroll", check, { passive: true });
    const ro = new ResizeObserver(check);
    ro.observe(el);
    for (const child of Array.from(el.children)) ro.observe(child);
    return () => {
      el.removeEventListener("scroll", check);
      ro.disconnect();
    };
  }, [ref, on, content]);
  return edges;
}

/** Hover to expand: the rest before it opens, and the grace before it closes. */
const PEEK_OPEN_MS = 150;
const PEEK_CLOSE_MS = 250;
/** How long the rail narrows: `--panel-duration`, with a little room. */
const PEEK_SETTLE_MS = 340;

/**
 * A folded row's name. It takes no width while the rail is folded, and it
 * fades in beside the icon while the rail peeks (`globals.css`, "Hover to
 * expand"). The link's own name says it already, so it is hidden from
 * assistive tech.
 */
function RailPeekLabel({ children, weight = "font-medium" }: { children: ReactNode; weight?: string }) {
  return (
    <span data-rail-label="" aria-hidden className={`truncate text-[13px] ${weight} glass:text-subhead`}>
      {children}
    </span>
  );
}

/**
 * The chat, as a place (owner, 2026-11-01: "add an AI chat icon on the
 * left-hand side sidebar so that we can access the full-screen mode"). It
 * opens the full chat, where the conversations live. The Ask bar opens the
 * chat beside the page. Its badge is the count of live runs.
 */
function ChatRow({
  collapsed,
  running,
  active,
  onNavigate,
}: {
  collapsed: boolean;
  running: number;
  active: boolean;
  onNavigate: (e: MouseEvent) => void;
}) {
  const rowLabel = running > 0 ? `Chat, ${running} running` : "Chat";
  return (
    <Link
      href={CHAT_PANE_HREF}
      onClick={onNavigate}
      aria-label={rowLabel}
      title={collapsed ? rowLabel : undefined}
      data-nav-chat=""
      data-rail-row={collapsed ? "" : undefined}
      className={`rounded-lg glass:rounded-row tech-transition ${
        active
          ? "bg-primary/15 text-primary glass:bg-sidebar-accent glass:text-sidebar-foreground"
          : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground"
      } ${collapsed ? "relative flex items-center justify-center p-2.5" : "flex items-center gap-2.5 px-3 py-2 text-sm glass:text-sidebar-foreground/85"}`}
    >
      <Icon name="Sparkles" size={collapsed ? 18 : 16} className="shrink-0 glass:text-muted-foreground" />
      {collapsed ? <RailPeekLabel>Chat</RailPeekLabel> : <span className="font-medium text-[13px] glass:text-subhead">Chat</span>}
      {running > 0 ? (
        collapsed ? (
          <>
            <span data-rail-corner="" className="pointer-events-none absolute top-1 right-1 h-4 min-w-4 whitespace-nowrap rounded-full bg-success px-1 text-center text-[10px] font-semibold leading-4 tabular-nums text-success-foreground">
              {running}
            </span>
            <span data-rail-trail="" aria-hidden className="ml-auto inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-success/15 px-1.5 text-[11px] font-semibold tabular-nums text-success glass:text-caption">
              <RunningDot />
              {running}
            </span>
          </>
        ) : (
          // The count alone, as the Needs you pill has it (owner, 2026-11-01:
          // "2 running" wrapped). The dot says it runs, the label says how many.
          <span className="ml-auto inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-success/15 px-1.5 text-[11px] font-semibold tabular-nums text-success glass:text-caption">
            <RunningDot />
            {running}
          </span>
        )
      ) : null}
    </Link>
  );
}

/** The live dot of a run count: it pulses while a run is live. */
function RunningDot() {
  return <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-success motion-safe:animate-pulse" />;
}

function NavSkeleton({ collapsed }: { collapsed: boolean }) {
  // Two groups of four, which is the shape of a typical resolved sidebar.
  return (
    <div className="px-2 py-3" aria-hidden data-testid="nav-skeleton">
      {[0, 1].map((group) => (
        <div key={group} className={group === 0 ? "" : "mt-6"}>
          {!collapsed && (
            <div className="mx-2 mb-2 h-2 w-20 animate-pulse rounded bg-sidebar-accent" />
          )}
          {[0, 1, 2, 3].map((row) => (
            <div
              key={row}
              className={`mb-1 flex items-center gap-2 rounded-lg px-2 py-2 ${
                collapsed ? "justify-center" : ""
              }`}
            >
              <div className="h-4 w-4 shrink-0 animate-pulse rounded bg-sidebar-accent" />
              {!collapsed && (
                <div className="h-2.5 flex-1 animate-pulse rounded bg-sidebar-accent" />
              )}
            </div>
          ))}
        </div>
      ))}
      <span className="sr-only">Loading navigation…</span>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Section block
// ---------------------------------------------------------------------------

/**
 * Where the focus goes when a row is hidden: the next row of its category,
 * else the one before it, else the next row of the sidebar, else "Add
 * apps". Read now, while the row is on the page. The returned function
 * resolves the target after the row has gone.
 */
function nextFocusAfterHide(aside: HTMLElement | null, href: string): () => HTMLElement | null {
  if (!aside) return () => null;
  const rows = [...aside.querySelectorAll<HTMLElement>("[data-nav-section] [data-nav-row]")];
  const at = rows.findIndex((r) => r.dataset.navRow === href);
  const section = rows[at]?.closest("[data-nav-section]");
  const same = rows.filter((r) => r.closest("[data-nav-section]") === section && r.dataset.navRow !== href);
  const after = same.find((r) => rows.indexOf(r) > at) ?? [...same].reverse().find((r) => rows.indexOf(r) < at);
  const pick = (after ?? rows[at + 1] ?? null)?.dataset.navRow ?? null;
  return () => {
    if (pick) {
      const row = aside.querySelector<HTMLElement>(`[data-nav-row="${pick}"]`);
      const link = row?.matches("a") ? row : row?.querySelector<HTMLElement>("a");
      if (link) return link;
    }
    return aside.querySelector<HTMLElement>("[data-nav-add-apps] button");
  };
}

/** Opens a row's menu at a point. `keyboard` moves the focus into it. */
type RowMenuOpen = (
  pane: NavPane,
  at: { x: number; y: number; keyboard: boolean; trigger: HTMLElement | null },
) => void;

export function NavSectionBlock({
  section,
  pathname,
  collapsed,
  folded,
  onToggle,
  onNavigate,
  agentUpdateCount = 0,
  runCounts = {},
  needsCounts = {},
  unreadCounts = {},
  appNeeds = {},
  appFloors,
  pinnedApps = [],
  shellNav = false,
  onRowMenu,
  menuHref = null,
  holdsCurrent = false,
  openHref,
  aroh = false,
}: {
  section: NavSection;
  pathname: string | null;
  collapsed: boolean;
  folded: boolean;
  onToggle: () => void;
  /** Arms the fold (`lib/sidebarFold.ts`). Every link in the rail calls it. */
  onNavigate: (e: MouseEvent) => void;
  agentUpdateCount?: number;
  /** Live assistant runs per pane href (WS-51 S1). */
  runCounts?: Record<string, number>;
  /** The runs per pane href that wait on the member's answer (WS-51 S2). */
  needsCounts?: Record<string, number>;
  /** The unread chats per pane href (WS-51 S5). */
  unreadCounts?: Record<string, number>;
  /** The needs rows per pane href (`useNavNeeds`). */
  appNeeds?: Record<string, number>;
  /** The hrefs whose needs count is a floor ("15+"). */
  appFloors?: ReadonlySet<string>;
  pinnedApps?: PinnedApp[];
  /** The shell nav's line under each item: the manifest's purpose. */
  shellNav?: boolean;
  /** Opens a row's menu (owner, 2026-10-11). Absent: the rows have none. */
  onRowMenu?: RowMenuOpen;
  /** The href whose menu is open. Its "···" stays in view. */
  menuHref?: string | null;
  /**
   * The member is on one of this category's apps. Its fold is off while
   * they are there, so the toggle never seems to do nothing (the current
   * row would stay in view).
   */
  holdsCurrent?: boolean;
  /** The href each row opens (`paneOpenHref`, AH-1). Absent: `pane.href`. */
  openHref?: (pane: NavPane) => string;
  /**
   * The Aroh look (`aroh_look.md` §8.1): a plain cap in small capitals that
   * never folds, clear space between the groups, and the Aroh rows.
   */
  aroh?: boolean;
}) {
  const badgeFor = (href: string) => paneBadge(href, agentUpdateCount, runCounts, needsCounts, unreadCounts);
  if (collapsed) {
    return (
      <div data-nav-section={section.id}>
        {/* Glass: the section's cap, one height in both states. Folded it is a
            short rule. While the rail peeks the section's name fades in, in
            the same place, so no row moves (owner, 2026-11-01: "keep the
            subsections of personal, across teams, etc."). */}
        <div data-rail-heading="" aria-hidden className="relative hidden h-6 items-center pl-[7px] glass:flex">
          <span data-rail-rule="" className="absolute left-[18px] h-px w-5 bg-sidebar-border" />
          <span data-rail-label="" className="text-[11px] font-medium text-muted-foreground glass:text-caption">
            {section.label}
          </span>
        </div>
        <div className="flex flex-col gap-1 p-2 glass:pt-0">
          {section.items.map((p) => (
            <NavLink
              key={p.href}
              pane={p}
              pathname={pathname}
              collapsed
              onNavigate={onNavigate}
              {...badgeFor(p.href)}
              needs={appNeeds[p.href]}
              needsFloor={appFloors?.has(p.href)}
              shellNav={shellNav}
              aroh={aroh}
              onRowMenu={onRowMenu}
              menuOpen={menuHref === p.href}
              href={openHref?.(p)}
            />
          ))}
        </div>
        <div className="mx-3 border-t border-sidebar-border/50 glass:hidden" />
      </div>
    );
  }

  // A folded section keeps showing the item you are ON — the current location
  // must never vanish from the nav. With the shell nav, the category of the
  // current route is never folded at all (`isFolded`).
  // A sub-entry (PKG-15b) stays in view while its host is current, and the
  // host stays in view while a sub-entry is current.
  const on = (href: string) => pathname?.startsWith(href) ?? false;
  const items = folded
    ? section.items.filter(
        (p) =>
          on(p.href) ||
          (p.parent !== undefined && on(p.parent)) ||
          section.items.some((c) => c.parent === p.href && on(c.href)),
      )
    : section.items;

  return (
    <div className={aroh ? "px-3 py-2.5" : "px-2 py-1.5"} data-nav-section={section.id}>
      {/* Aroh: the cap is a plain name. The group is always open. */}
      {aroh ? (
        <div
          data-aroh-cap=""
          className="px-3 pb-2 text-xs font-semibold uppercase tracking-[0.12em] text-muted-foreground"
        >
          {section.label}
        </div>
      ) : (
      /* Section heading — click to fold/unfold */
      <button
        onClick={holdsCurrent ? undefined : onToggle}
        aria-expanded={!folded}
        aria-disabled={holdsCurrent || undefined}
        title={holdsCurrent ? "Stays open while you use one of its apps" : undefined}
        data-nav-heading=""
        className={`group flex w-full items-center justify-between rounded-md px-2 text-left uppercase tracking-wider font-semibold hover:text-sidebar-foreground tech-transition glass:normal-case glass:tracking-normal ${
          section.sub
            ? "py-1 text-[10px] text-muted-foreground/70 glass:text-caption"
            : "py-1.5 text-[11px] text-muted-foreground glass:text-footnote"
        }`}
      >
        <span>{shellNav ? foldHeading(section.label, section.items.length, folded) : section.label}</span>
        {holdsCurrent ? null : (
          <Icon
            name="ChevronDown"
            size={12}
            className={`shrink-0 text-muted-foreground/50 group-hover:text-muted-foreground tech-transition ${
              folded ? "-rotate-90" : ""
            }`}
          />
        )}
      </button>
      )}

      {/* Section items */}
      {items.length > 0 && (
        <div className="flex flex-col gap-0.5">
          {items.map((p) => {
            const link = (
              <NavLink
                key={p.href}
                pane={p}
                pathname={pathname}
                onNavigate={onNavigate}
                {...badgeFor(p.href)}
                needs={appNeeds[p.href]}
                needsFloor={appFloors?.has(p.href)}
                pinnedApps={p.href === "/studio" ? pinnedApps : undefined}
                shellNav={shellNav}
                aroh={aroh}
                onRowMenu={onRowMenu}
                menuOpen={menuHref === p.href}
                href={openHref?.(p)}
              />
            );
            // A sub-app sits under its host: the same row, one step in, with
            // the house rule line (PKG-15b, `package_host.md` §8.2). The
            // wrapper is a flex column, so the row is a flex item as in the
            // section list. A plain block would leave the link inline.
            return p.parent === undefined ? (
              link
            ) : (
              <div key={p.href} data-nav-sub={p.parent} className="flex flex-col ml-4 border-l border-sidebar-border pl-1">
                {link}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/**
 * The one badge a pane wears. /agents keeps its "updates" count, in the
 * `warning` tone. Every other pane shows its live runs, in `success`
 * (WS-51 S1), unless a run there waits on the member's answer: then the
 * badge counts those runs in `warning` (S2, `runBadge`). Exported for
 * `navBadge.test.ts`.
 */
export function paneBadge(
  href: string,
  agentUpdateCount: number,
  runCounts: Record<string, number>,
  needsCounts: Record<string, number> = {},
  unreadCounts: Record<string, number> = {},
): { badge?: number; badgeTone?: NavBadgeTone; badgeLabel?: string } {
  if (href === "/agents") {
    return agentUpdateCount > 0
      ? {
          badge: agentUpdateCount,
          badgeTone: "warning",
          badgeLabel: `${agentUpdateCount} agent ${agentUpdateCount === 1 ? "update" : "updates"}`,
        }
      : {};
  }
  const b = runBadge(runCounts[href] ?? 0, needsCounts[href] ?? 0, unreadCounts[href] ?? 0);
  return b ? { badge: b.count, badgeTone: b.tone, badgeLabel: b.label } : {};
}

// ---------------------------------------------------------------------------
// Individual nav link
// ---------------------------------------------------------------------------

export function NavLink({
  pane,
  pathname,
  collapsed = false,
  onNavigate,
  badge,
  badgeTone = "warning",
  badgeLabel,
  needs,
  needsFloor = false,
  pinnedApps,
  shellNav = false,
  onRowMenu,
  menuOpen = false,
  href,
  aroh = false,
}: {
  pane: NavPane;
  pathname: string | null;
  collapsed?: boolean;
  onNavigate: (e: MouseEvent) => void;
  badge?: number;
  /** The badge's meaning: `warning` waits for the member, `success` runs. */
  badgeTone?: NavBadgeTone;
  /** The badge's spoken name. Defaults to the bare count. */
  badgeLabel?: string;
  /**
   * The rows that need the member in this app (`useNavNeeds`). A quiet
   * number in the trailing slot, which a run badge wins (`rowMeta`).
   */
  needs?: number;
  /** That count is a floor: "15+", "15 or more need you". */
  needsFloor?: boolean;
  pinnedApps?: PinnedApp[];
  shellNav?: boolean;
  /**
   * The row's menu: "Hide from sidebar" and "Open in new tab" (owner,
   * 2026-10-11). A right-click opens it, open or folded. Open, a "···" at
   * the row's end opens it too. It is a SIBLING of the link, so the link
   * keeps its own name and stays the click target. Home passes none.
   */
  onRowMenu?: RowMenuOpen;
  /** This row's menu is open, so its "···" stays in view (`data-pinned`). */
  menuOpen?: boolean;
  /**
   * Where the row opens (`paneOpenHref`, AH-1): the app's Home, the route
   * where the member left off, or `pane.href`. Absent: `pane.href`.
   */
  href?: string;
  /**
   * The Aroh row (`aroh_look.md` §8.1): a 20 px icon at the one stroke, one
   * line, and the tones of `arohRowTone`. The caller sets `shellNav` too, so
   * the row matches by segment and has one line.
   */
  aroh?: boolean;
}) {
  const opens = href ?? pane.href;
  // The shell nav matches by segment, so Home ("/") is active on Home only.
  const active = shellNav ? isActive(pathname, pane.href) : pathname?.startsWith(pane.href);
  // ⚠️ The shell nav draws ONE line per item, and the purpose is the hover
  // text. Measured on 2026-10-09: a second line under every item made the
  // sidebar taller than a 900px screen. A member who opens it every day reads
  // that line once and then scrolls past it for ever. The purpose matters when
  // a member is finding out what an app is, and All apps prints it there.
  // Off, the older operator line, as before.
  const purpose = pane.blurb ?? pane.note;
  // One trailing slot: a run badge wins it, else the needs count (`rowMeta`).
  // The count stays in the link's name either way (`rowName`).
  const meta = rowMeta(badge, needs, needsFloor);
  const spoken = needsSuffix(needs, needsFloor);
  const name = rowName(
    pane.label,
    needs,
    badge !== undefined && badge > 0 ? (badgeLabel ?? String(badge)) : undefined,
    needsFloor,
  );

  if (collapsed) {
    return (
      <Link
        key={pane.href}
        href={opens}
        title={
          (shellNav ? `${pane.label}: ${purpose}` : pane.label) +
          (spoken && needs !== undefined ? ` (${needsLabel(needs, needsFloor)})` : "")
        }
        onClick={onNavigate}
        onContextMenu={
          onRowMenu
            ? (e) => {
                e.preventDefault();
                onRowMenu(pane, { x: e.clientX, y: e.clientY, keyboard: false, trigger: e.currentTarget });
              }
            : undefined
        }
        data-nav-row={pane.href}
        data-rail-row=""
        aria-label={name}
        aria-current={aroh && active ? "page" : undefined}
        className={
          aroh
            ? `rounded-xl tech-transition flex items-center justify-center p-2.5 relative ${arohRowTone(!!active)}`
            : `rounded-lg glass:rounded-row tech-transition flex items-center justify-center p-2.5 relative ${
                active
                  ? "bg-primary/15 text-primary glass:bg-sidebar-accent glass:text-sidebar-foreground"
                  : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground"
              }`
        }
      >
        {/* `shrink-0`: a squeezed rail must not shrink the icon (task 998). */}
        {aroh ? (
          <Icon name={pane.icon} size={20} strokeWidth={AROH_ICON_STROKE} className={`shrink-0 ${arohIconTone(!!active)}`} />
        ) : (
          <Icon name={pane.icon} size={18} strokeWidth={active ? 2.5 : 2} className="shrink-0" />
        )}
        <RailPeekLabel weight={aroh ? arohLabelWeight(!!active) : undefined}>{pane.label}</RailPeekLabel>
        {/* The icon has no text, so the link's name starts with the pane's. */}
        {badge !== undefined && badge > 0 && <span className="sr-only">{pane.label}</span>}
        <NavBadge
          count={badge ?? 0}
          tone={badgeTone}
          label={badgeLabel ?? String(badge ?? 0)}
          placement="corner"
        />
        {/* Folded, the needs count is a bubble on the icon's corner, and a
            pill at the row's end while the rail peeks. */}
        {meta?.kind === "needs" ? <NeedsDot text={meta.text} /> : null}
      </Link>
    );
  }

  // Glass (owner's reference, 2026-10-31): white labels and grey icons, and
  // the open app takes a neutral fill. The tint is for what a member acts on.
  const tone = aroh
    ? arohRowTone(!!active)
    : active
      ? "bg-primary/15 text-primary glass:bg-sidebar-accent glass:text-sidebar-foreground"
      : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground glass:text-sidebar-foreground/85";
  const link = (
      <Link
        key={pane.href}
        href={opens}
        onClick={onNavigate}
        onContextMenu={
          onRowMenu
            ? (e) => {
                e.preventDefault();
                onRowMenu(pane, { x: e.clientX, y: e.clientY, keyboard: false, trigger: e.currentTarget });
              }
            : undefined
        }
        title={shellNav ? purpose : undefined}
        aria-label={name}
        data-nav-row={onRowMenu ? undefined : pane.href}
        aria-current={aroh && active ? "page" : undefined}
        // With a menu, the ROW carries the tone, so the "···" sits on the
        // same tint. The link keeps the full width at rest.
        className={`${aroh ? "rounded-xl tech-transition px-3 py-2.5" : "rounded-lg glass:rounded-row tech-transition px-3 py-2"} text-sm ${onRowMenu ? "min-w-0 flex-1" : tone}`}
      >
        <div className={`flex items-center ${aroh ? "gap-3" : "gap-2.5"}`}>
          {aroh ? (
            <Icon name={pane.icon} size={20} strokeWidth={AROH_ICON_STROKE} className={`shrink-0 ${arohIconTone(!!active)}`} />
          ) : (
            <Icon name={pane.icon} size={16} strokeWidth={active ? 2.5 : 2} className={`shrink-0 ${active ? "glass:text-sidebar-foreground" : "glass:text-muted-foreground"}`} />
          )}
          <span className={aroh ? `min-w-0 truncate text-[15px] ${arohLabelWeight(!!active)}` : "min-w-0 truncate font-medium text-[13px] glass:text-subhead"}>{pane.label}</span>
          {/* With a menu, the badge gives its place to the "···" on hover or
              focus, as a `RailRow` count does (`rail-row-meta`). It is
              hidden from sight only, so it stays in the link's name. The
              slot sits at the row's end, as a `RailRow` count does. */}
          <span className={onRowMenu ? "rail-row-meta ml-auto" : "contents"}>
            {meta?.kind === "needs" ? (
              <NeedsCount text={meta.text} />
            ) : (
              <NavBadge count={badge ?? 0} tone={badgeTone} label={badgeLabel ?? String(badge ?? 0)} />
            )}
          </span>
        </div>
        {!shellNav && (
          <div className="ml-[26px] text-[11px] text-muted-foreground/60 leading-tight mt-0.5">{pane.note}</div>
        )}
      </Link>
  );

  return (
    <>
      {onRowMenu ? (
        // The `RailRow` idiom (`rail-row-actions`, `rail-row-meta` in
        // globals.css): at rest the "···" takes NO width, so the name keeps
        // the whole row (the owner saw 60px lost on 2026-10-10). Hover, or
        // keyboard focus anywhere in the row, shows it, and `data-pinned`
        // holds it while its menu is open. It takes no click at rest.
        <div
          className={`group relative flex items-center rounded-lg glass:rounded-row tech-transition ${tone}`}
          data-nav-row={pane.href}
          data-has-actions=""
          data-pinned={menuOpen ? "" : undefined}
        >
          {link}
          <span className="reveal-on-hover rail-row-actions flex shrink-0 items-center">
            {/* The gap lives INSIDE the zone, so it folds away with it at rest. */}
            <span className="flex items-center pr-1.5">
            <Button
              variant="ghost"
              size="icon-xs"
              icon="MoreHorizontal"
              aria-label={`More for ${pane.label}`}
              aria-haspopup="menu"
              title="More"
              data-row-more=""
              onClick={(e) => {
                const r = e.currentTarget.getBoundingClientRect();
                onRowMenu(pane, { x: r.left, y: r.bottom + 4, keyboard: e.detail === 0, trigger: e.currentTarget });
              }}
            />
          </span>
          </span>
        </div>
      ) : (
        link
      )}
      {pinnedApps && pinnedApps.length > 0 && (
        <div className="flex flex-col gap-0.5 ml-[26px] mt-0.5 mb-1">
          {pinnedApps.map((a) => {
            const href = `/build/apps/${a.slug}`;
            const appActive = pathname?.startsWith(href);
            return (
              <Link
                key={a.slug}
                href={href}
                onClick={onNavigate}
                className={`flex items-center gap-1.5 rounded-md px-2 py-1 text-[11.5px] tech-transition truncate ${
                  appActive
                    ? "text-primary"
                    : "text-muted-foreground/80 hover:text-sidebar-foreground hover:bg-sidebar-accent"
                }`}
              >
                <span className="shrink-0">{a.icon || "▦"}</span>
                <span className="truncate">{a.name}</span>
              </Link>
            );
          })}
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// The needs count (owner, 2026-10-11)
// ---------------------------------------------------------------------------

/**
 * The needs count in a row's trailing slot: the number in a pill, as the My
 * Day row draws it (owner, 2026-11-01: "add number pills on the side bar like
 * my day for email, messages, projects/tasks, calendar"). A screen reader
 * skips it, because the link's name says it in words (`needsSuffix`). The
 * phone drawer draws the same one.
 */
export function NeedsCount({ text }: { text: string }) {
  return (
    <span aria-hidden data-nav-needs="count" className="ml-auto shrink-0 whitespace-nowrap rounded-full bg-primary/15 px-1.5 text-[11px] font-semibold tabular-nums text-primary glass:text-caption">
      {text}
    </span>
  );
}

/**
 * My Day, with everything that waits on the member (owner, 2026-11-01: "fold
 * needs you into my day from the side bar, so that there is only one
 * surface. Open as a page"). The count is the apps' needs counts and the AI
 * runs that wait on an answer. The row opens the My Day page, where the AI
 * waiting card and the Needs you list hold them. The app rows show a quiet
 * dot.
 */
function MyDayRow({
  pane,
  active,
  count,
  waiting = 0,
  collapsed,
  onNavigate,
}: {
  pane: NavPane;
  active: boolean;
  /** My Day's own number, the one its sentence says (`useNavNeeds`). */
  count: number;
  /** AI runs that wait on the member's answer or confirmation (HITL). */
  waiting?: number;
  collapsed: boolean;
  onNavigate: (e: MouseEvent) => void;
}) {
  // One number with the page: its sentence counts the feed and the AI runs
  // that wait (owner, 2026-11-01). Before My Day drew in this tab, the needs
  // view's count stands in.
  const said = useMyDayCount();
  const total = said ?? count + waiting;
  const text = total > 99 ? "99+" : String(total);
  const rowLabel = total > 0 ? `${pane.label}, ${total} need you` : pane.label;
  return (
    <Link
      href={pane.href}
      onClick={onNavigate}
      aria-label={rowLabel}
      aria-current={active ? "page" : undefined}
      title={collapsed ? rowLabel : undefined}
      data-nav-my-day=""
      data-rail-row={collapsed ? "" : undefined}
      className={`rounded-lg glass:rounded-row tech-transition ${
        active
          ? "bg-primary/15 text-primary glass:bg-sidebar-accent glass:text-sidebar-foreground"
          : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground"
      } ${collapsed ? "relative flex items-center justify-center p-2.5" : "flex items-center gap-2.5 px-3 py-2 text-sm glass:text-sidebar-foreground/85"}`}
    >
      <Icon name={pane.icon} size={collapsed ? 18 : 16} className="shrink-0 glass:text-muted-foreground" />
      {collapsed ? <RailPeekLabel>{pane.label}</RailPeekLabel> : <span className="font-medium text-[13px] glass:text-subhead">{pane.label}</span>}
      {total > 0 ? (
        collapsed ? (
          <>
            <span data-rail-corner="" className="pointer-events-none absolute top-1 right-1 h-4 min-w-4 whitespace-nowrap rounded-full bg-primary px-1 text-center text-[10px] font-semibold leading-4 tabular-nums text-primary-foreground">
              {text}
            </span>
            <span data-rail-trail="" aria-hidden className="ml-auto whitespace-nowrap rounded-full bg-primary/15 px-1.5 text-[11px] font-semibold tabular-nums text-primary glass:text-caption">
              {text}
            </span>
          </>
        ) : (
          <span className="ml-auto whitespace-nowrap rounded-full bg-primary/15 px-1.5 text-[11px] font-semibold tabular-nums text-primary glass:text-caption">
            {text}
          </span>
        )
      ) : null}
    </Link>
  );
}

/**
 * The folded rail's form of the count, as the My Day row has it: a bubble on
 * the icon's corner, and a pill at the row's end while the rail peeks.
 */
function NeedsDot({ text }: { text: string }) {
  return (
    <>
      <span aria-hidden data-nav-needs="dot" data-rail-corner="" className="pointer-events-none absolute top-1 right-1 h-4 min-w-4 whitespace-nowrap rounded-full bg-primary px-1 text-center text-[10px] font-semibold leading-4 tabular-nums text-primary-foreground">
        {text}
      </span>
      <span aria-hidden data-rail-trail="" className="ml-auto whitespace-nowrap rounded-full bg-primary/15 px-1.5 text-[11px] font-semibold tabular-nums text-primary glass:text-caption">
        {text}
      </span>
    </>
  );
}
