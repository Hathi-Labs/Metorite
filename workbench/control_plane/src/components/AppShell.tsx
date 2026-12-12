"use client";

/**
 * AppShell — responsive application shell.
 *
 *   • Desktop (or "Request desktop" on a phone): the classic persistent Sidebar
 *     alongside the scrollable main content area.
 *   • Mobile: a minimal top bar (hamburger + centered title + overflow menu),
 *     and a unified slide-in drawer.  Child pages inject their own content
 *     (e.g. conversation list) into the drawer via useMobileDrawer().
 *
 * Layout decisions come from useViewMode(); component-level tweaks elsewhere can
 * rely on plain Tailwind responsive prefixes (kept in sync via the viewport meta).
 *
 * ⚠️ The page never mounts again when the layout changes (task 4807). The two
 * layouts are two frames, but the page renders through ONE portal at ONE place
 * in the React tree. A frame only lends its `<main>` to the portal's host.
 * Before, a turn of a tablet mounted the page again, and a box token that
 * shows once was lost. Fence: `e2e/shell-breakpoint-keeps-page.spec.ts`.
 */

import Button from "@/components/ui/Button";
import AppIcon, { themedIcon, type ThemedIcon } from "@/components/Icon";
import dynamic from "next/dynamic";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { useSession } from "next-auth/react";
import { useChatScope, useChatSignOutClear } from "@/hooks/useChatSessions";
import Sidebar, { AROH_NAV_LABEL, AROH_NAV_ROWS, ArohSettingsFoot, NavSectionBlock, NeedsCount } from "@/components/Sidebar";
import { useViewMode } from "@/components/ViewModeProvider";
import { useRunActivity } from "@/hooks/useActiveSessions";
import NavBadge from "@/components/NavBadge";
import { runBadge } from "@/lib/runActivity";
import { bindIdentity } from "@/lib/dataCache";
import { isChromeless, visibleSections } from "@/lib/nav";
import AccessGate from "@/components/AccessGate";
import AccountStateBanner from "@/components/AccountStateBanner";
import WelcomeDialog from "@/components/WelcomeDialog";
import { ModeQuestion } from "@/components/onboarding/ModeQuestion";
import { useAccess } from "@/components/AccessProvider";
import { ThemeToggleMenuItem } from "@/components/ThemeToggle";
import { DrawerAccountFoot, DrawerAccountHeader, MemberRow } from "@/components/AccountSwitcher";
import { clearSignOutNotice, useAccountTabSync } from "@/lib/accountSwitch";
import { ShellFrame } from "@/lib/shell/ShellBar";
import { useRovingRows } from "@/lib/shell/rovingFocus";
import { MAIN_CONTENT_ID, SkipToContent } from "@/lib/shell/skipLink";
import { OPEN_COMMAND_BAR, shellBarOn } from "@/lib/shell/registry";
import { ActivityControl, ActivityHost } from "@/lib/shell/ActivityControl";
import { shellDockOn } from "@/lib/shell/dockFlag";
import { useInstallNav } from "@/lib/shell/packageManifest";
import { ShellBell, ShellBellHost } from "@/lib/shell/ShellBell";
import { AgentPill, RunSignalsHost } from "@/lib/shell/RunSignals";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { AssistantWorkArea } from "@/lib/shell/ChatBar";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { usePinOpenCount } from "@/lib/shell/usePinOpenCount";
import { ChatNudge, useChatFirstLanding } from "@/lib/shell/ChatNudge";
import { ASSISTANT_NAME, closeAssistant, openAssistant, useAssistant } from "@/lib/shell/assistant";
// D99: the one assistant, loaded on demand, so a shell with the flag off
// never carries the chat in its bundle.
const AssistantDock = dynamic(() => import("@/lib/shell/AssistantDock"), { ssr: false });
// WS-OB GD-4: the guide runner's one host. It is a shell part, so no app mounts it.
const GuideHost = dynamic(() => import("@/lib/shell/GuideHost"), { ssr: false });
import AppLauncher from "@/lib/shell/AppLauncher";
import { listenForAppStore } from "@/lib/shell/appStoreFlag";
import { GUIDE_MENU_EVENT } from "@/lib/shell/guide";
import {
  ADD_APPS_HINT,
  accountLinks,
  arohSidebar,
  desktopFrame,
  homePane,
  isActive,
  launcherGroups,
  shellNavOn,
  shellSidebar,
} from "@/lib/shell/shellNav";
import { arohLook } from "@/lib/brand";
import { inSettingsArea } from "@/lib/shell/settingsArea";
import { useAssistantProfileEnabled } from "@/lib/useAssistantProfileEnabled";
import { useAgentGuidanceEnabled } from "@/lib/useAgentGuidanceEnabled";
import { rowMeta, rowName } from "@/lib/shell/navNeeds";
import { useNavNeeds } from "@/lib/shell/useNavNeeds";
import { canUseFeature, hasCapability, isOrgless, shouldPollWorkspace } from "@/lib/access";
import { useSaveZone } from "@/lib/shell/saveZone";
import { useShellPending, useShellPrefs } from "@/lib/shell/shellPrefs";
import OrgBrandLockup from "@/components/OrgBrandLockup";
import { SidebarFoldProvider } from "@/components/SidebarFold";
// The task manager's Focus Mode session (room + minimizable timer dock). Lives
// in the SHELL so the running timer stays visible across every app in the
// control plane; renders nothing when no focus session is active.
import { FocusSession } from "@/app/tasks/components/FocusMode";
import { SubtaskPromptHost } from "@/app/tasks/components/SubtaskPromptHost";
// The note-taker's live recording dock — same shell-level pattern, so an
// in-progress meeting recording follows the user across every app (spec §5.2).
import { LiveDock } from "@/app/notes/components/LiveDock";
import { navDetail, type PhoneNav } from "@/app/crm/lib/phoneNav";
import { sendBarTap } from "@/lib/phoneBarTap";
import { hrefSelected, phoneBarFor, resolvePhoneTabs } from "@/lib/shell/phoneBar";
import { PHONE_BAR_EVENT, currentPhoneBarReport, type PhoneBarReport } from "@/lib/shell/phoneBarEvent";
import { RecordingDock } from "@/app/notes/components/RecordingDock";
import { LAYER_CLASS } from "@/lib/layers";
import { productName } from "@/lib/brand";
// ---------------------------------------------------------------------------
// Mobile drawer context — lets child pages inject content into the hamburger
// drawer without AppShell needing to know about sessions or filters.
// ---------------------------------------------------------------------------

/** What the open drawer shows: the shell's Menu, or a page's own sheet. */
type DrawerKind = "menu" | "sheet";

type MobileDrawerCtx = {
  /** True when the drawer is currently open. */
  isOpen: boolean;
  /** What the open drawer shows. A page's `open(content)` is a `sheet`. */
  shows: DrawerKind;
  /** Open the drawer with the given React content. */
  open: (content: ReactNode, kind?: DrawerKind) => void;
  /** Close the drawer. */
  close: () => void;
};

/** The drawer of a desktop: there is none, so open and close do nothing. */
const NO_DRAWER: MobileDrawerCtx = {
  isOpen: false,
  shows: "sheet",
  open: () => {},
  close: () => {},
};

const MobileDrawerCtx = createContext<MobileDrawerCtx>(NO_DRAWER);

export function useMobileDrawer(): MobileDrawerCtx {
  return useContext(MobileDrawerCtx);
}

/**
 * The page of the full frame. In glass (GL-10c) it is ONE rounded card on the
 * grouped frame, so every app draws inside one surface and its inner panes
 * clip to the card's corners. The margins match the rail's 8px inset.
 * `overflow-auto` clips to the radius, so the card still scrolls its page.
 * ⚠️ No `backdrop-filter`, `filter`, `transform`, `opacity` or `mask` here:
 * each one makes the card the containing block of every fixed modal and menu
 * inside an app (`globals.css`, the blur and containing-block note).
 */
const FULL_MAIN =
  "min-h-0 min-w-0 flex-1 overflow-auto glass:mt-2 glass:mr-2 glass:mb-2 glass:rounded-2xl glass:bg-card glass:shadow-card";

/**
 * The door to the run panel in the foot of the Aroh phone drawer (task 6144).
 * It is flat, as the Settings row beside it is: the glass chrome of the
 * control draws a raised disc, and in the drawer that disc read as a button
 * that floats over it. The `!` beats the chrome's own shadow, fill and blur.
 */
const AROH_FOOT_DOOR =
  "h-10 w-10 shrink-0 glass:bg-transparent! glass:shadow-none! glass:backdrop-blur-none!";

/**
 * The host of the page (task 4807). The shell makes it once, and the page
 * renders into it through a portal. Each frame's `<main>` takes it in its ref,
 * so the host moves to the new `<main>` and React keeps the page as it is.
 * `display: contents` gives the host no box of its own, so the page lays out
 * in `<main>` as it did before. The server never draws the page here: the
 * shell holds the door until access resolves, and that happens in the browser.
 */
function makePageHost(): HTMLDivElement | null {
  if (typeof document === "undefined") return null;
  const host = document.createElement("div");
  host.setAttribute("data-shell-page", "");
  host.style.display = "contents";
  return host;
}

// ---------------------------------------------------------------------------
// AppShell
// ---------------------------------------------------------------------------

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { isMobile, isNarrow, forceDesktop, toggleView } = useViewMode();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerContent, setDrawerContent] = useState<ReactNode>(null);
  const [drawerKind, setDrawerKind] = useState<DrawerKind>("sheet");
  const pathname = usePathname();
  const { access, loading: accessLoading } = useAccess();

  /**
   * ⚠️ Bind the read cache to whoever is signed in.
   *
   * `src/lib/dataCache.ts` keys cached rows by request path, and a path says
   * nothing about who asked for it. Two members on one browser therefore share
   * every key, so an unbound cache would serve the second one the first one's
   * rows — from memory, below the gateway, somewhere row-level security cannot
   * reach.
   *
   * Bound HERE because this shell wraps every app and already holds the
   * session. Beside the sign-out buttons would be wrong: there are two of them
   * today, and the guard has to hold for the ones nobody has written yet.
   */
  const { data: cacheSession } = useSession();
  const signedInAs = cacheSession?.user?.email ?? null;
  // ⚠️ The organization binds too (WS-53, 2026-10-19). An email alone let a
  // cached answer of org A, such as a CRM gate that was off, hide org B's
  // section in the same tab. An unknown org (the access read has not
  // answered) changes nothing, so the first load does not empty it twice.
  const cacheOrg = access.organization?.id ?? null;
  // PKG-19a-2: one pane open for each route change, behind its own flag.
  usePinOpenCount(pathname, signedInAs);
  useEffect(() => {
    bindIdentity(signedInAs, cacheOrg);
  }, [signedInAs, cacheOrg]);
  // ⚠️ A switch (or a sign-in as someone else) in ANOTHER tab changes the
  // cookie under this one. This reloads the tab, so it never writes as an
  // account it does not show (`lib/accountSwitch.ts`).
  useAccountTabSync(signedInAs);
  // A signed-in shell means any "we signed out of all accounts" notice is
  // over, shown or not. Without this, a member who left `/signin` early kept
  // the flag, and a later `/signin?add=1` told them a false story (review of
  // 2026-10-12). The sign-in pages are chromeless, so they keep it.
  const inShell = !isChromeless(pathname ?? "");
  useEffect(() => {
    if (signedInAs && inShell) clearSignOutNotice();
  }, [signedInAs, inShell]);
  // RX-5: a member who stays on My Day still gets a saved zone. It replaces the
  // UTC default only. RX-7: the route needs no app feature, so every member gets it.
  useSaveZone(inShell ? signedInAs : null, cacheOrg);
  // The chat caches follow the same rule (PR #652): one namespace per account.
  // `useChatScope` binds the member's namespace, and a switch deletes nothing.
  // `useChatSignOutClear` clears the namespace of an account that signed out,
  // by any path, never on a sign-out button alone.
  useChatScope();
  useChatSignOutClear();
  // NS-7: the layout read starts here, beside the access read, because the
  // route needs only the session. The sidebar mounts once access resolves,
  // and by then the answer is often in memory (`shellPrefs.ts`).
  useShellPrefs();
  // WS-62 CF-2: a phone that lands on `/` opens the assistant, once per
  // browser session, with the chat-first flag on. Off, it does nothing.
  useChatFirstLanding(isMobile);

  // The shell nav flag, read once as the Sidebar reads it: the dev override
  // must not flip mid-session, and the two must agree on the frame.
  // AROH-10d (`aroh_look.md` §8.1): an Aroh build draws its own sidebar and
  // the slim header over the page column. So it takes the `column` frame with
  // the bar on and the `classic` frame with it off, and never the `full` one.
  const aroh = arohLook();
  const [navOn] = useState(() => shellNavOn() && !arohLook());
  // NS-6: the one bell, behind its own flag. Read once, as above.
  const [dockOn] = useState(() => shellDockOn());
  // D99: the chat bar and the one assistant, behind their own flag. An Aroh
  // build carries the same assistant (AROH-10j, task 6216, `aroh_look.md` §8.1).
  const [chatOn] = useState(() => shellChatOn());

  // Task 4807: the one host of the page, and the ref that puts it in a frame's `<main>`.
  const [pageHost] = useState(makePageHost);
  const holdPage = useCallback(
    (main: HTMLElement | null) => {
      if (main && pageHost && pageHost.parentNode !== main) main.appendChild(pageHost);
    },
    [pageHost],
  );

  // Aroh (`aroh_look.md` §6a): the page region is the target of the skip link.
  // It carries no `tabIndex`: a lasting one makes `<main>` take the focus on
  // each click of the page, and pages expect `<body>` there. The link lends
  // one for the jump. A Metorite build adds nothing.
  const mainMark = aroh ? { id: MAIN_CONTENT_ID } : undefined;

  const openDrawer = useCallback((content: ReactNode, kind: DrawerKind = "sheet") => {
    setDrawerContent(content);
    setDrawerKind(kind);
    setDrawerOpen(true);
  }, []);
  const closeDrawer = useCallback(() => setDrawerOpen(false), []);
  // AROH-10d (§8.5): the Aroh Menu drawer is the sidebar, at the left edge.
  // It closes when the page changes, so a link of the member menu closes it
  // too. A sheet of a tab stays, as before.
  const sideDrawer = aroh && drawerKind === "menu";
  useEffect(() => {
    if (aroh && drawerKind === "menu") setDrawerOpen(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the page alone starts it
  }, [pathname]);

  // ── Onboarding routes carry NO application chrome ────────────────────────
  // Sign-in and sign-up are the doorway, not the house: the sidebar, docks
  // and bottom nav all assert "you are inside a workspace", which is exactly
  // what someone on these pages is not yet (owner directive 2026-08-24 — the
  // signup form rendered beside the full sidebar). One bare main, both form
  // factors.
  if (isChromeless(pathname ?? "")) {
    return (
      <main className="h-dvh overflow-auto bg-background">{children}</main>
    );
  }

  // ── Hold the door until access resolves (LS-4 §8.1, whole-shell form) ────
  // The nav already obeys "an unresolved viewer sees nothing, never
  // everything" — but the SHELL didn't: during the resolve round-trip it
  // painted the skeleton sidebar and the page body, so an org-less sign-in
  // flashed a working-looking app before snapping to the org-less card
  // (owner report, 2026-08-24). Until the first resolution lands, show a
  // neutral holding state that asserts nothing about what this person can
  // reach. `loading` is true only until the FIRST resolve (AccessProvider
  // keeps it false across refresh()), so this never strobes afterwards.
  if (accessLoading) {
    // Owner feedback (2026-08-24, r2): the first cut was two faint pulsing
    // blocks, which read as "nothing happening" — the opposite of what a hold
    // screen owes the person waiting. Say it: spinner + sentence. Still
    // neutral about WHAT loads (workspace, org-less card, denial) — the word
    // "workspace" here means "your view of Metorite", not a resolved org.
    return (
      <div
        className="flex h-screen flex-col items-center justify-center gap-3 bg-background"
        aria-busy="true"
        aria-live="polite"
      >
        <AppIcon
          name="Loader2"
          size={24}
          className="animate-spin text-muted-foreground"
        />
        <p className="text-sm text-muted-foreground">
          Loading your workspace…
        </p>
      </div>
    );
  }

  // ── No organization: one page, and no app around it (task 6025) ──────────
  // `AccessGate` draws that page, and it keeps the org-aware link. Before, only
  // the page went. The command bar, the assistant, the phone's Ask tab and the
  // polls stayed, so such a person could chat, and each run was refused: 269
  // runs in 15 minutes (production, 2026-12-10).
  // Fence: `src/components/onboarding/noMembership.test.tsx`.
  if (isOrgless(access)) {
    return (
      <main className="h-dvh overflow-auto bg-background">
        <AccessGate>{children}</AccessGate>
      </main>
    );
  }

  // ── The page, at one place in the tree (task 4807) ───────────────────────
  // CP-2j: the banner sits INSIDE the scrolling column, above the page, so it
  // scrolls away rather than eating vertical space on every screen. It
  // renders nothing for an `active` org, the common case.
  const pageBody = (
    <>
      <AccountStateBanner />
      <AccessGate>{children}</AccessGate>
    </>
  );
  // With no host (no document), the page draws in `<main>` itself.
  const page = pageHost ? createPortal(pageBody, pageHost, "page") : null;
  const inMain = page ? null : pageBody;
  // ── The chrome hosts, at one place in the tree (task 5205) ────────────────
  // Each one holds state that a resize must not lose: a running focus timer
  // (`FocusSession`), a live recording (`RecordingDock`, `LiveDock`), an open
  // dialog (`ModeQuestion`, `WelcomeDialog`) and the guide's step
  // (`GuideHost`). They draw as fixed layers or in a portal, so they need no
  // frame to sit in. Both layouts get this one list, and it comes BEFORE the
  // chrome, so a drawer and the "Mobile view" pill still paint over a dock of
  // the same layer, as they did. One order changed on purpose: the page sits in
  // the chrome, so a page overlay of the same layer (a modal scrim at z-60, 70
  // or 80) now paints over a dock or the focus room, where it painted under
  // them before. The scrim then dims the dock behind it. The phone's one difference is a prop:
  // `GuideHost` takes `phone`. The docks place themselves with responsive
  // classes and `--phone-bar-h`. Before, each frame mounted its own copy, and
  // a turn of a tablet stopped the timer and dropped the recording. Fences:
  // `src/components/appShellHosts.test.ts` and
  // `e2e/shell-hosts-keep-state.spec.ts`.
  const hosts = (
    <>
      <GuideHost phone={isMobile} />
      {/* THEME-1: "Light or dark?" at an invited member's first sign-in. */}
      <ModeQuestion />
      <WelcomeDialog />
      {/* Focus Mode session: full-screen room, or, minimized, a compact timer
          strip that extends the bottom bar upward on a phone. */}
      <FocusSession />
      {/* D-PM-38 (S5) — the store's subtask question. Global, like the
          store: Focus Mode and the Calendar complete tasks too. */}
      <SubtaskPromptHost />
      {/* Live recording dock — on a phone it sits above the bottom nav (and
          above the Focus pill when both are up), so the menu bar never clips it. */}
      <RecordingDock />
      {/* Server-side "live now" presence (bot calls / other devices). */}
      <LiveDock />
    </>
  );
  // Both layouts return this one wrapper, so React matches the two trees down
  // to `page`, and only the chrome changes. The fold has no rail on a phone,
  // so it is off there. The drawer is a phone's only, so a desktop gets none.
  const shell = (chrome: ReactNode) => (
    <SidebarFoldProvider placement="rail" off={isMobile}>
      <MobileDrawerCtx.Provider
        value={
          isMobile
            ? { isOpen: drawerOpen, shows: drawerKind, open: openDrawer, close: closeDrawer }
            : NO_DRAWER
        }
      >
        {hosts}
        {chrome}
        {page}
      </MobileDrawerCtx.Provider>
    </SidebarFoldProvider>
  );

  // ── Desktop layout ───────────────────────────────────────────────────────
  if (!isMobile) {
    // Three frames (`desktopFrame`, fenced in `shellNav.test.ts`). `full` is
    // the owner's of 2026-10-09: one bar across the whole width, then the
    // sidebar and the page under it. The other two are exactly as before.
    const frame = desktopFrame(shellBarOn(), navOn);
    // The shell root is `relative` and `overflow-clip` (owner report,
    // 2026-10-10). `relative` makes it the containing block of each absolute
    // box that no page positions, so no such box can make the document taller
    // than the window. `clip`, not `hidden`, because a script can scroll a
    // `hidden` box, and a reveal or a focus then shifts the whole shell.
    // Fence: `src/lib/scrollWithin.test.ts` and `e2e/email-composer-scroll.spec.ts`.
    // The sidebar runs the full height and owns its head: the organization's
    // logo and the fold control, on the thing it folds (owner, 2026-11-01,
    // "Full-height sidebar"). The shell bar sits over the page column only.
    // It replaces the full-width bar of 2026-10-09, whose fold control sat
    // outside the sidebar.
    return shell(
      <div data-app-shell="" className="relative flex h-dvh overflow-clip glass:bg-grouped">
        {aroh ? <SkipToContent /> : null}
        {frame === "full" ? (
          <>
            <Sidebar />
            <div className="flex min-w-0 flex-1 flex-col">
              <ShellFrame row={false}>
                <div className="flex min-h-0 flex-1">
                  {/* D99: with the chat flag on, the assistant sits beside the
                      page or over it. Its field is in the shell bar above (D102,
                      2026-10-14). Only this frame carries it: production runs
                      both shell flags. */}
                  {chatOn ? (
                    <AssistantWorkArea assistant={<AssistantDock />}>
                      <main ref={holdPage} className={FULL_MAIN}>
                        {inMain}
                      </main>
                    </AssistantWorkArea>
                  ) : (
                    <main ref={holdPage} className={FULL_MAIN}>
                      {inMain}
                    </main>
                  )}
                </div>
              </ShellFrame>
            </div>
          </>
        ) : (
          <Sidebar />
        )}
        {/* NS-1: with the shell bar on, one constant row across the top
            holds the command bar. Each app draws its own title bar under it
            (`AppTopBar`, owner 2026-10-10). Off, the page column is exactly
            as it was. */}
        {frame === "column" ? (
          <div className="flex min-w-0 flex-1 flex-col">
            <ShellFrame>
              {/* AROH-10j (task 6216, `aroh_look.md` §8.1): an Aroh build takes
                  this frame, and the one assistant sits beside its page, as in
                  the `full` frame. A Metorite build in this frame is as before. */}
              {chatOn && aroh ? (
                <div className="flex min-h-0 min-w-0 flex-1">
                  <AssistantWorkArea assistant={<AssistantDock />}>
                    <main ref={holdPage} className="min-h-0 min-w-0 flex-1 overflow-auto" {...mainMark}>
                      {inMain}
                    </main>
                  </AssistantWorkArea>
                </div>
              ) : (
                <main ref={holdPage} className="min-h-0 min-w-0 flex-1 overflow-auto" {...mainMark}>
                  {inMain}
                </main>
              )}
            </ShellFrame>
          </div>
        ) : frame === "classic" ? (
          <main ref={holdPage} className="flex-1 min-w-0 overflow-auto" {...mainMark}>
            {inMain}
          </main>
        ) : null}
        {/* WS-51 S3: the one activity panel, in every frame. Under the shell
            bar's right end when the bar is on. Near the top, beside the
            sidebar head that holds the control, when it is off. */}
        <ActivityHost placement={frame === "column" ? "end" : "top"} />
        {/* NS-6 slice 6a: the one bell's panel, placed as the activity panel
            is. With the flag off it is not mounted at all. */}
        {dockOn ? <ShellBellHost placement={frame === "column" ? "end" : "top"} /> : null}
        {/* WS-51 S5: unread marks, the finished toast, and the hidden tab's
            title and favicon. It draws nothing. */}
        <RunSignalsHost />

        {/* Floating "Mobile view" pill — only when desktop is forced on a phone. */}
        {isNarrow && forceDesktop && (
          <button
            onClick={toggleView}
            className="fixed bottom-4 right-4 z-[60] flex items-center gap-1.5 rounded-full border border-border bg-popover/95 px-3 py-2 text-xs text-muted-foreground shadow-lg backdrop-blur hover:border-primary/50 tech-transition"
          >
            <AppIcon name="Smartphone" size={14} />
            Mobile view
          </button>
        )}
      </div>,
    );
  }

  // ── Mobile layout ────────────────────────────────────────────────────────
  return shell(
    <>
      <PhoneNavFlag />
      {/* No top app bar on mobile — every screen is reachable from the bottom
          nav, so pages get the full viewport. pt-safe on the shell keeps
          content out of the notch/status bar. */}
      {/* `relative overflow-clip` for the reason of the desktop root above. */}
      <div data-app-shell="" className="relative flex flex-col overflow-clip bg-background glass:bg-grouped pt-safe" style={{ height: "100dvh" }}>
        {aroh ? <SkipToContent /> : null}
        {/* Page content — pb-nav reserves the fixed bottom bar's FULL height
            (content + safe-area inset), so nothing hides under it */}
        {shellBarOn() ? (
          // The same command bar, and its keys, with no row on the phone. An
          // Aroh phone gets the slim header, and `lead` is its lockup.
          <ShellFrame
            bar={false}
            lead={aroh ? <OrgBrandLockup fallbackCaption="Control Plane" height={24} maxWidth={160} compact /> : undefined}
          >
            <main ref={holdPage} className="flex-1 min-h-0 overflow-y-auto pb-nav" {...mainMark}>
              {inMain}
            </main>
          </ShellFrame>
        ) : (
          <main ref={holdPage} className="flex-1 min-h-0 overflow-y-auto pb-nav" {...mainMark}>
            {inMain}
          </main>
        )}
        {/* WS-51 S3: the one activity panel, as a bottom sheet. The Menu
            drawer holds the control, with the shell bar flag on or off. */}
        <ActivityHost placement="sheet" />
        {/* NS-6 slice 6a: the bell's panel, as a bottom sheet. */}
        {dockOn ? <ShellBellHost placement="sheet" /> : null}
        {/* WS-51 S5: the same signals, and the agent pill above the bottom
            nav while a run goes on. */}
        <RunSignalsHost />
        {/* D99: the bottom nav's Ask tab takes the pill's place, and its
            badge carries the pill's count. */}
        {chatOn ? null : <AgentPill />}

        {/* Bottom navigation bar — fixed at viewport bottom, never scrolls.
            MOB-9: it is `--phone-bar-h` tall (3.5rem plus its foot), and it paints above every
            overlay (`LAYER_CLASS.bottomNav`). `globals.css` ends each full-height fixed layer at
            its top edge while `data-phone-nav` is on <html>.
            The foot (`--phone-bar-foot`) is the home-indicator inset and never less than 0.75rem,
            so the labels keep clear of a rounded iPhone corner (owner, 2026-11-07).
            The top edge is SQUARE and keeps its hairline, in the glass look too: a sheet ends on
            that edge, and round corners with no line left two gaps where the sheet seemed to run
            on behind the bar (owner, 2026-11-07, on the Calendar Schedule sheet). Fence:
            `layers.test.ts`. */}
        <div data-phone-nav-bar="" className={`fixed bottom-0 inset-x-0 box-border h-[var(--phone-bar-h)] ${LAYER_CLASS.bottomNav} border-t border-border bg-card/90 backdrop-blur pb-[var(--phone-bar-foot)] glass:glass-chrome`}>
          {/* CF-2: one nudge above the Ask tab, for a member who never wrote
              to the assistant. Behind the chat-first flag. */}
          {chatOn ? <ChatNudge placement="tab" /> : null}
          <MobileBottomNavInner pathname={pathname} toggleView={toggleView} />
        </div>

        {/* D99: the one assistant, as a full-height sheet that ends at the nav's top edge (MOB-9). */}
        {chatOn ? <AssistantDock phone /> : null}

        {/* Unified drawer (slide-up panel for bottom-nav tab content). It ends at the bar's top
            edge (MOB-9), so every tab stays in reach. */}
        {drawerOpen && (
          <div className="fixed inset-0 z-[70]">
            <div
              className="absolute inset-0 bg-black/60"
              onClick={closeDrawer}
            />
            {/* Solid, not glass: the page's words read through a translucent
                sheet and made every menu look broken (owner, 2026-10-09).
                Glass keeps the reason: the sheet takes the menu material, the
                near-opaque one (95%) that is made to read over anything, so
                no word of the page shows through it (D143, GL-3). */}
            <aside
              data-drawer={sideDrawer ? "side" : "sheet"}
              className={
                sideDrawer
                  ? "absolute inset-y-0 left-0 flex w-72 max-w-[86%] flex-col border-r border-sidebar-border bg-sidebar pt-safe shadow-2xl"
                  : "absolute inset-x-0 bottom-0 flex max-h-[85%] flex-col rounded-t-2xl border-t border-border bg-card shadow-2xl chat-fade-in glass:border-t-0 glass:glass-menu-flat"
              }
            >
              {/* Drag handle */}
              {sideDrawer ? null : (
              <div className="flex justify-center pt-2 pb-1">
                <div className="w-10 h-1 rounded-full bg-muted-foreground/30" />
              </div>
              )}
              <div className="flex-1 min-h-0 overflow-y-auto pb-safe">
                {drawerContent}
              </div>
            </aside>
          </div>
        )}
      </div>
    </>,
  );
}

// ---------------------------------------------------------------------------
// The full-width bar's first zone: the fold control and the logo
// ---------------------------------------------------------------------------


// ---------------------------------------------------------------------------
// Mobile bottom navigation bar — ChatGPT/DeepSeek-style 3-tab bar
// ---------------------------------------------------------------------------

function MobileBottomNavInner({
  pathname,
  toggleView,
}: {
  pathname: string | null;
  toggleView: () => void;
}) {
  const { isOpen, shows, open, close } = useMobileDrawer();
  const menuOpen = isOpen && shows === "menu";
  // MOB-9: the assistant's sheet is open when it is open and not the strip.
  const assistantSt = useAssistant();
  const sheetOpen = assistantSt.open && assistantSt.mode !== "peek";
  // The tab whose tap opened the sheet that shows now, for the second tap.
  // `pendingTab` holds a tab for a moment after its tap. The drawer that
  // opens in that moment is that tab's.
  const openedBy = useRef<string | null>(null);
  const pendingTab = useRef<string | null>(null);
  useEffect(() => {
    openedBy.current = isOpen ? pendingTab.current : null;
  }, [isOpen]);
  // Same access filter as the desktop Sidebar — the two navs must agree, or a
  // pane hidden on desktop reappears in the phone drawer. Same unresolved rule
  // too: `null` yields nothing and the skeleton below holds the space.
  const { access, loading: accessLoading } = useAccess();
  const navSections = visibleSections(
    accessLoading ? null : access.features,
    access.is_admin,
  );
  // The shell nav (NS-2): the drawer takes the sidebar's shape (§9).
  // AROH-10d: the Aroh drawer takes the Aroh sidebar's groups, and none of
  // the shell nav's rows, as the desktop sidebar does.
  // `navOn` is the nav flag less the look, as in `Sidebar.tsx`. The needs
  // counts read the flag itself in both files.
  const aroh = arohLook();
  const [shellNav] = useState(() => shellNavOn());
  const navOn = shellNav && !aroh;
  // WS-63 PZ-25: the "Assistant settings" account row, only with the profile on for this org.
  const assistant = useAssistantProfileEnabled();
  const agents = useAgentGuidanceEnabled();
  // "Home", or "My Day" with that flag on (NS-3). Read once, as above.
  // ⚠️ Read in `useState`, as `shellNavOn` is: with the dev-only
  // `localStorage` override the server and the browser can disagree, and
  // React warns once. Production reads the build-time flag on both sides,
  // so it never disagrees. `app/page.tsx` needs `useSyncExternalStore`
  // because it swaps the whole page; a label here does not.
  const [home] = useState(() => homePane());
  // NS-6: the one bell sits beside the activity control here, as on the bar.
  const [dockOn] = useState(() => shellDockOn());
  // D99: the chat bar replaces each app's own assistant tab. An Aroh build
  // carries it too (AROH-10j, task 6216).
  const [chatOn] = useState(() => shellChatOn());
  const [launcherOpen, setLauncherOpen] = useState(false);
  const [launcherHint, setLauncherHint] = useState<string | undefined>(undefined);
  // STORE-1: the phone half of the store's open request (the Sidebar holds the desktop half).
  const [launcherAt, setLauncherAt] = useState<string | undefined>(undefined);
  useEffect(() => listenForAppStore((section) => {
    close();
    setLauncherHint(undefined);
    setLauncherAt(section);
    setLauncherOpen(true);
  }), [close]);
  // The member's stars (owner, 2026-10-11), the same model as the desktop
  // sidebar: each category lists only the apps they starred.
  const shell = useShellPrefs();
  // PKG-8a: the panes of the installs join "Apps" here too, through the hook that
  // the desktop sidebar calls, so the phone shows the same installs.
  const drawerSections = useInstallNav(
    aroh
      ? arohSidebar(navSections, home)
      : shellNav
        ? shellSidebar(navSections, shell.loading ? undefined : shell.layout)
        : navSections,
    access.features,
    navOn ? { held: navSections, layout: shell.loading ? undefined : shell.layout } : undefined,
  );
  // The skeleton holds the place while the first layout read is out, as on
  // the desktop sidebar (`useShellPending`).
  const shellPending = useShellPending(navOn && shell.loading);
  const navWaiting = accessLoading || shellPending;
  // The run badge (WS-51 S1), from the one shared poller. Each drawer link
  // shows its app's count. The bottom bar shows the total on every page: on
  // the Chats tab on /chat, and on the Menu tab everywhere else, because the
  // Chats tab exists on /chat only.
  const drawerKey = drawerSections.map((s) => s.items.map((p) => p.href).join(",")).join("|");
  const drawerHrefs = useMemo(
    () => new Set(drawerKey.split(/[|,]/).filter(Boolean)),
    [drawerKey],
  );
  const {
    total: activeCount, byApp: runCounts, needsTotal, needsByApp: needsCounts,
    unreadTotal, unreadByApp: unreadCounts,
  } = useRunActivity(drawerHrefs);
  // One rule for every run badge (WS-51 S2, S5): a run that waits on the
  // member turns it amber, an unread reply blue, and a running count green
  // (`lib/runActivity.ts`).
  const drawerBadge = (href: string) => runBadge(runCounts[href] ?? 0, needsCounts[href] ?? 0, unreadCounts[href] ?? 0);
  // What needs the member in each app, as on the desktop sidebar: the one
  // feed and the one slot rule (`useNavNeeds`, `rowMeta`).
  const heldHrefs = navSections.flatMap((s) => s.items.map((p) => p.href));
  // The same gate as the desktop sidebar: no workspace, no read.
  const navNeeds = useNavNeeds(shellNav && shouldPollWorkspace(access, accessLoading), heldHrefs);
  const appNeeds = navNeeds.counts;
  // "Add apps" carries no count (owner, 2026-11-01): My Day counts what
  // waits in an app the drawer does not show, as on the desktop sidebar.

  // The Aroh drawer (AROH-10d, `aroh_look.md` §8.5): the sidebar itself. The
  // lockup, the member row, the groups and Settings above the hill, drawn by
  // the sidebar's own parts. The search and the bell are in the slim header.
  // The drawer's rows are one roving-tabindex list, as the sidebar's are (§6a).
  const roveDrawer = useRovingRows(AROH_NAV_ROWS, aroh);
  const arohMenu = (
    <div data-aroh-drawer="" className="flex min-h-full flex-col">
      <div className="flex items-center gap-2 px-4 pb-3 pt-4">
        <div className="min-w-0 flex-1">
          <OrgBrandLockup fallbackCaption="Control Plane" height={24} maxWidth={176} compact />
        </div>
        {/* With the bar flag off the phone has no header, so the one bell
            sits here. */}
        {dockOn && !shellBarOn() ? <ShellBell onBeforeOpen={close} className="h-10 w-10 shrink-0" /> : null}
        <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the menu" title="Close" onClick={close} />
      </div>
      <MemberRow collapsed={false} sections={navSections} />
      <nav data-guide="home.app-list" aria-label={AROH_NAV_LABEL} ref={roveDrawer} className="flex flex-col">
        {navWaiting ? (
          <div className="px-2 py-3" aria-hidden data-testid="nav-skeleton">
            {[0, 1, 2, 3, 4, 5].map((row) => (
              <div key={row} className="mb-1 flex items-center gap-2.5 px-3 py-2.5">
                <div className="h-5 w-5 shrink-0 motion-safe:animate-pulse rounded bg-secondary" />
                <div className="h-3 flex-1 motion-safe:animate-pulse rounded bg-secondary" />
              </div>
            ))}
          </div>
        ) : (
          drawerSections.map((section) => (
            <NavSectionBlock
              key={section.id}
              section={section}
              pathname={pathname}
              collapsed={false}
              folded={false}
              onToggle={() => {}}
              onNavigate={close}
              runCounts={runCounts}
              needsCounts={needsCounts}
              unreadCounts={unreadCounts}
              appNeeds={appNeeds}
              appFloors={navNeeds.floors}
              shellNav
              aroh
            />
          ))
        )}
      </nav>
      <div className="mt-auto pt-4">
        {/* The run panel has no other steady door on a phone: the Aroh header
            holds the search, the bell and the mode only (§8.1). The door sits
            flat beside Settings, so the head row keeps its width for the
            organization name (task 6144, Vijay's answer of 2026-12-12). */}
        <ArohSettingsFoot
          collapsed={false}
          active={inSettingsArea(pathname)}
          onNavigate={close}
          aside={
            <>
              {/* AROH-10j (task 6216): the one assistant's door, beside the run
                  panel's. It opens the same full-height sheet as the Ask tab. */}
              {chatOn ? (
                <Button
                  variant="ghost"
                  size="icon-sm"
                  layout=""
                  onClick={() => {
                    close();
                    openAssistant({ mode: "full" });
                  }}
                  aria-label={`Open ${ASSISTANT_NAME}`}
                  title={`Open ${ASSISTANT_NAME}`}
                  data-aroh-assistant-door=""
                  className={AROH_FOOT_DOOR}
                >
                  <AppIcon name="Sparkles" size={20} strokeWidth={1.75} className="text-primary" />
                </Button>
              ) : null}
              <ActivityControl onBeforeOpen={close} className={AROH_FOOT_DOOR} />
            </>
          }
        >
          <Button variant="ghost" size="none" layout="flex items-center" onClick={() => { toggleView(); close(); }} className="mt-1 w-full gap-3 rounded-xl px-3 py-2.5 text-[15px] font-medium text-sidebar-foreground">
            <AppIcon name="Monitor" size={20} strokeWidth={1.75} className="shrink-0 text-sidebar-foreground/80" />
            Desktop view
          </Button>
        </ArohSettingsFoot>
      </div>
    </div>
  );

  const menuContent = aroh ? arohMenu : (
    <>
      {/* The header is the account surface (owner, 2026-10-09): the mark and
          the organization, the signed-in address under it, and a tap opens
          the other accounts and the account actions. */}
      <DrawerAccountHeader onClose={close} />
      {/* NS-1 on the phone: the one search. Beside it, the activity control
          (WS-51 S3), as on the desktop bar: the phone draws no shell row, so
          the drawer opens the shell's one panel, as a sheet. The control shows
          with the shell bar flag off too. With NS-6's flag on, the one bell
          sits before it, as on the bar. */}
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        {shellBarOn() ? (
          <button
            type="button"
            onClick={() => {
              close();
              window.dispatchEvent(new CustomEvent(OPEN_COMMAND_BAR, { detail: { query: "" } }));
            }}
            className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg border border-border bg-background px-3 text-left text-sm text-muted-foreground"
          >
            <AppIcon name="Sparkles" size={16} className="shrink-0 text-primary" />
            Search or ask anything
          </button>
        ) : (
          <span className="min-w-0 flex-1 px-1 text-sm text-muted-foreground">Assistants</span>
        )}
        {dockOn ? <ShellBell onBeforeOpen={close} className="h-10 w-10 shrink-0" /> : null}
        <ActivityControl onBeforeOpen={close} className="h-10 w-10 shrink-0" />
      </div>
      <nav data-guide="home.app-list" className="flex flex-col overflow-y-auto">
        {/* Same rule as the desktop rail (§8.1): an unresolved viewer gets
            placeholders, never the full list. The drawer opens on tap, so a
            list that rearranges under the thumb is worse here than on desktop. */}
        {navWaiting ? (
          <div className="px-2 py-3" aria-hidden data-testid="nav-skeleton">
            {[0, 1, 2, 3, 4, 5].map((row) => (
              <div key={row} className="mb-1 flex items-center gap-2.5 px-3 py-2.5">
                <div className="h-7 w-7 shrink-0 animate-pulse rounded-lg bg-secondary" />
                <div className="h-3 flex-1 animate-pulse rounded bg-secondary" />
              </div>
            ))}
          </div>
        ) : null}
        {shellNav && !navWaiting && (
          <div className="px-2 pt-2">
            <Link
              href={home.href}
              onClick={close}
              {...(DESIGN_REFRESH && isActive(pathname, home.href) ? { "data-drawer-row": "active" } : {})}
              className={`rounded-lg glass:rounded-row px-3 py-2.5 tech-transition flex items-center gap-2.5 ${
                isActive(pathname, home.href)
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-secondary hover:text-foreground"
              }`}
            >
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground glass:bg-transparent glass:text-primary">
                <AppIcon name={home.icon} size={15} />
              </span>
              <span className="text-sm font-medium glass:text-subhead">{home.label}</span>
            </Link>
          </div>
        )}
        {!navWaiting && drawerSections.map((section) => (
          <div key={section.id} className="px-2 pt-1 pb-1.5" data-nav-section={section.id}>
            <div
              className={
                section.sub
                  ? "px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground/60 glass:normal-case glass:tracking-normal glass:text-caption"
                  : "px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground glass:normal-case glass:tracking-normal glass:text-footnote"
              }
            >
              {section.label}
            </div>
            <div className="flex flex-col gap-0.5">
              {section.items.map((p) => {
                const active = shellNav ? isActive(pathname, p.href) : pathname?.startsWith(p.href);
                // One slot: the run badge wins it, else the needs count (`rowMeta`).
                const b = drawerBadge(p.href);
                const floor = navNeeds.floors.has(p.href);
                const meta = rowMeta(b?.count, appNeeds[p.href], floor);
                return (
                  <Link
                    key={p.href}
                    href={p.href}
                    onClick={close}
                    aria-label={rowName(p.label, appNeeds[p.href], b?.label, floor)}
                    {...(DESIGN_REFRESH && active ? { "data-drawer-row": "active" } : {})}
                    className={`rounded-lg glass:rounded-row px-3 py-2.5 tech-transition flex items-center gap-2.5 ${
                      active
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-secondary hover:text-foreground"
                    }`}
                  >
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground glass:bg-transparent glass:text-primary">
                      <AppIcon name={p.icon} size={15} strokeWidth={active ? 2.5 : 2} />
                    </span>
                    <span className="text-sm font-medium glass:text-subhead">{p.label}</span>
                    {b ? (
                      <NavBadge count={b.count} tone={b.tone} label={b.label} />
                    ) : meta?.kind === "needs" ? (
                      <NeedsCount text={meta.text} />
                    ) : null}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
        {/* "Add apps" (owner, 2026-10-11): the last item of the list, always,
            as on the desktop sidebar. The drawer closes first. It and All
            apps wear `cc-link`, the house focus ring of the account foot. */}
        {shellNav && !navWaiting && (
          <div className="px-2 pb-1">
            <button
              type="button"
              onClick={() => {
                close();
                setLauncherHint(ADD_APPS_HINT);
                setLauncherOpen(true);
              }}
              aria-haspopup="dialog"
              data-nav-add-apps=""
              className="cc-link flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-muted-foreground hover:bg-secondary hover:text-foreground tech-transition"
            >
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground">
                <AppIcon name="Plus" size={15} />
              </span>
              <span className="text-sm">Add apps</span>
            </button>
          </div>
        )}
        {/* All apps (NS-2), only when it would list something. The drawer
            closes first, so one overlay shows. */}
        {shellNav && !navWaiting && launcherGroups(navSections).length > 0 && (
          <div className="px-2 pb-2">
            <button
              type="button"
              onClick={() => {
                close();
                setLauncherHint(undefined);
                setLauncherOpen(true);
              }}
              data-nav-all-apps=""
              className="cc-link flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-muted-foreground hover:bg-secondary hover:text-foreground tech-transition"
            >
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
                <AppIcon name="LayoutGrid" size={15} />
              </span>
              <span className="text-sm font-medium">All apps</span>
            </button>
          </div>
        )}
      </nav>
      {/* The rare acts, after the apps: the member's pages, the settings and
          sign-out, in one list (owner review, 2026-10-09). */}
      <div className="mt-auto border-t border-border px-2 py-3">
        <DrawerAccountFoot you={shellNav ? accountLinks(navSections, { assistant, agents }) : undefined} onNavigate={close}>
          <ThemeToggleMenuItem onClick={close} />
          <Button variant="ghost" size="none" layout="flex items-center" onClick={() => { toggleView(); close(); }} className="w-full gap-3 px-3 py-2.5 text-sm">
            <AppIcon name="Monitor" size={16} className="shrink-0" />
            Desktop view
          </Button>
        </DrawerAccountFoot>
      </div>
    </>
  );

  const tabBadge = runBadge(activeCount, needsTotal, unreadTotal);
  // The bar of this app (MOB-12): the registry names the tabs by the path
  // (`lib/shell/phoneBar.ts`), and the page tells the shell, in ONE event,
  // which tab is selected, which tabs to hide and which counts to draw.
  const bar = phoneBarFor(pathname);
  const [report, setReport] = useState<PhoneBarReport | null>(null);
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- a page that painted first left its report in the store */
    setReport(currentPhoneBarReport());
    /* eslint-enable react-hooks/set-state-in-effect */
    const h = (e: Event) => setReport((e as CustomEvent<PhoneBarReport | null>).detail ?? null);
    window.addEventListener(PHONE_BAR_EVENT, h);
    return () => window.removeEventListener(PHONE_BAR_EVENT, h);
  }, []);
  // The member's access gates a tab. While access resolves, a gated tab waits,
  // so the bar does not draw a tab and then take it back.
  const barTabs = resolvePhoneTabs(bar, pathname ?? "", {
    ask: chatOn,
    hide: report?.hide,
    allowed: (t) =>
      (!t.feature || (!accessLoading && canUseFeature(access, t.feature))) &&
      (!t.capability || (!accessLoading && hasCapability(access, t.capability))),
  });
  const barDefault = bar && "tabs" in bar.entry ? bar.entry.defaultActive : undefined;
  // A page may name the assistant tab (the Studio IDE says "Mira"), while it draws tabs of its own.
  const askLabel = (barTabs.length ? bar?.askLabel : undefined) ?? "Ask";
  // The accessible name holds the visible word, so a voice command finds the tab.
  const askName = askLabel === "Ask" ? productName() : askLabel;
  const selectedTab = report?.active ?? barDefault ?? null;
  // On a page with a Chats tab, that tab carries the run badge. Elsewhere the
  // Menu tab does (when the Ask tab is absent).
  const chatsTab = barTabs.some((t) => t.runBadge);
  // CRM (CRM-U10): the one dynamic bar. The page names the lists of the bar
  // and the one on screen, because it knows the mode, the source's labels and
  // the rows Zoho turned off. It emits `cc-crm-nav`, and `null` when it
  // unmounts.
  const hasDynamicBar = !!bar && "dynamic" in bar.entry;
  const [crmNav, setCrmNav] = useState<PhoneNav | null>(null);
  useEffect(() => {
    const h = (e: Event) => setCrmNav((e as CustomEvent<PhoneNav | null>).detail ?? null);
    window.addEventListener("cc-crm-nav", h);
    return () => window.removeEventListener("cc-crm-nav", h);
  }, []);

  // WS-OB GD-4: the guide opens and closes the Menu drawer, which holds the
  // phone's app list (`GuideHost` sends the event). The ref keeps the content
  // current, so the listener binds once.
  const menuRef = useRef(menuContent);
  menuRef.current = menuContent;
  useEffect(() => {
    const h = (e: Event) => {
      if ((e as CustomEvent<string>).detail === "open") open(menuRef.current, "menu");
      else close();
    };
    window.addEventListener(GUIDE_MENU_EVENT, h);
    return () => window.removeEventListener(GUIDE_MENU_EVENT, h);
  }, [open, close]);

  // The drawer holds a SNAPSHOT: `open` keeps the node of the tap. So the open
  // Menu takes the new content when the list it draws changes (task 3587). A
  // tap while the first layout read was out caught the skeleton, and the
  // drawer kept it until it closed. The key holds only strings and booleans,
  // so a re-inject cannot loop through the drawer's context.
  // Fences: `e2e/shell-presets.spec.ts`, "a tap before the layout read
  // answers", and `appShellMenuLive.test.ts`.
  const menuShape = `${navWaiting}|${drawerKey}|${assistant}|${agents}`;
  useEffect(() => {
    if (menuOpen) open(menuRef.current, "menu");
  }, [menuShape, menuOpen, open]);

  // MOB-9 (task 2002): a tap on a bar tab first closes what is open, then
  // does its job. The assistant's sheet always closes. The drawer closes too,
  // and the event goes one tick later, so the page sees the closed drawer
  // before it answers. The exception is a second tap on the tab that opened
  // the sheet that shows: that tap closes it and sends nothing.
  const dispatchNav = (detail: string) => {
    // Every overlay that is not the drawer or the assistant gives way first.
    sendBarTap(detail);
    if (sheetOpen) closeAssistant();
    if (isOpen && shows === "sheet" && openedBy.current === detail) {
      close();
      return;
    }
    pendingTab.current = detail;
    window.setTimeout(() => {
      if (pendingTab.current === detail) pendingTab.current = null;
    }, 600);
    const send = () => window.dispatchEvent(new CustomEvent("cc-mobile-nav", { detail }));
    if (isOpen) {
      close();
      window.setTimeout(send, 0);
    } else {
      send();
    }
  };

  // A link tab: the same first step as a tab with an event, then the route.
  const goLink = (id: string) => {
    sendBarTap(id);
    pendingTab.current = null;
    if (sheetOpen) closeAssistant();
    if (isOpen) close();
  };

  return (
    <>
    <nav className="flex h-full items-stretch justify-around gap-0.5 px-2 py-1">
        <button
          onClick={() => {
            // A second tap on Menu closes it. A page's sheet gives way to the Menu.
            sendBarTap("menu");
            pendingTab.current = null;
            if (sheetOpen) closeAssistant();
            if (menuOpen) close();
            else open(menuContent, "menu");
          }}
          aria-pressed={menuOpen}
          className={`relative ${BAR_TAB}`}
        >
          <BarIcon look={menuOpen ? "selected" : "idle"}>
            <AppIcon name="Menu" size={20} strokeWidth={menuOpen ? 2.4 : 2} />
            {!chatsTab && !chatOn && tabBadge && (
              <NavBadge count={tabBadge.count} tone={tabBadge.tone} label={tabBadge.label} placement="tab" />
            )}
          </BarIcon>
          <span className={`pb-0.5 text-[10px] leading-none ${BAR_LABEL[menuOpen ? "selected" : "idle"]}`}>Menu</span>
        </button>
        {barTabs.map((tab) => {
          // Menu and Ask each draw their own pill while open. A place tab gives
          // its pill up then, so two pills never show (MOB-12).
          const selected =
            tab.kind === "place" &&
            !menuOpen &&
            !sheetOpen &&
            (hrefSelected(tab, pathname) || selectedTab === tab.id);
          const count = report?.counts?.[tab.id] ?? 0;
          return (
            <TaskTab
              key={tab.id}
              href={tab.href}
              active={selected}
              onClick={tab.href ? () => goLink(tab.id) : () => dispatchNav(tab.event ?? tab.id)}
              icon={themedIcon(tab.icon)}
              label={tab.label}
              accent={tab.accent}
              badge={count > 0 && tab.countLabel ? count : null}
              badgeLabel={tab.countLabel ? `${count} ${tab.countLabel}` : undefined}
              runBadge={tab.runBadge ? tabBadge : null}
            />
          );
        })}
        {hasDynamicBar && crmNav && (
          <>
            {crmNav.tabs.map((tab) => (
              <TaskTab
                key={tab.id}
                active={crmNav.active === tab.id}
                onClick={() => dispatchNav(navDetail(tab.id))}
                icon={themedIcon(tab.icon)}
                label={tab.label}
              />
            ))}
            <TaskTab
              active={crmNav.active === "more"}
              onClick={() => dispatchNav(navDetail("more"))}
              icon={themedIcon("LayoutGrid")}
              label="More"
              badge={crmNav.badge}
            />
          </>
        )}
        {/* D99 on the phone: the one assistant is a tab of its own, at the
            right end of every page's bar, so the thumb learns one place.
            It opens the assistant as a full-screen sheet with the keyboard
            in its composer, and its badge is the activity control: green
            while a chat runs, amber when one waits on the member. A bar
            above the nav cost every screen a row, and a floating button
            collided with the Calendar and Focus buttons (owner, 2026-10-13). */}
        {chatOn && (
          <button
            type="button"
            onClick={() => {
              // A second tap on Ask closes the sheet (MOB-9).
              sendBarTap("ask");
              pendingTab.current = null;
              if (sheetOpen) {
                closeAssistant();
                return;
              }
              close();
              openAssistant({ mode: "full" });
            }}
            aria-label={tabBadge ? `Ask ${askName}, ${tabBadge.label}` : `Ask ${askName}`}
            aria-pressed={sheetOpen}
            data-ask-tab=""
            data-guide="home.ask"
            className={`relative ${BAR_TAB}`}
          >
            {/* Ask keeps the brand's sparkle in the primary colour, idle or
                open, so the thumb finds it. Its pill shows while it is open. */}
            <BarIcon look={sheetOpen ? "selected" : "idle"}>
              <AppIcon name="Sparkles" size={20} strokeWidth={2.4} className="text-primary" />
              {tabBadge && (
                <NavBadge count={tabBadge.count} tone={tabBadge.tone} label={tabBadge.label} placement="tab" />
              )}
            </BarIcon>
            <span className={`pb-0.5 text-[10px] leading-none ${BAR_LABEL[sheetOpen ? "selected" : "idle"]}`}>{askLabel}</span>
          </button>
        )}
    </nav>
    {shellNav && (
      <AppLauncher
        open={launcherOpen}
        onClose={() => {
          setLauncherOpen(false);
          setLauncherAt(undefined);
        }}
        sections={navSections}
        pathname={pathname}
        hint={launcherHint}
          startAt={launcherAt}
      />
    )}
    </>
  );
}

/**
 * MOB-9: the phone layout is on screen. `data-phone-nav` on <html> turns on
 * the rule in `globals.css` that ends every full-height fixed layer at the
 * bar's top edge. It goes with the layout: the member who switches to the
 * desktop view, or a route with no chrome, gets no attribute.
 */
function PhoneNavFlag() {
  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("data-phone-nav", "");
    return () => root.removeAttribute("data-phone-nav");
  }, []);
  return null;
}

/**
 * The one look of a bar tab (MOB-12, owner 2026-11-07: the bar must make it
 * "as obvious as possible" how to use the app).
 *
 * - `selected`: a place that shows now. Its icon sits in a tinted pill.
 * - `accent`: the app's one "new". Its icon sits in a filled circle.
 * - `idle`: every other tab, bare and muted.
 *
 * Before this, a selected place, the accent and Ask all drew in the same
 * blue, so on Studio and Organisation three tabs looked chosen at once.
 * Menu and Ask take the same wells. Fence: `phoneBar.test.ts`.
 */
type BarLook = "idle" | "selected" | "accent";

const BAR_TAB =
  "flex flex-1 min-w-0 flex-col items-center gap-0.5 rounded-lg px-1 py-1 text-muted-foreground transition-colors hover:text-foreground";

const BAR_LABEL: Record<BarLook, string> = {
  idle: "font-medium",
  selected: "font-semibold text-foreground",
  accent: "font-medium text-foreground",
};

function BarIcon({ look, children }: { look: BarLook; children: ReactNode }) {
  return (
    <span
      data-bar-look={look}
      className={`flex h-7 w-12 items-center justify-center rounded-full transition-colors ${
        look === "selected" ? "bg-primary/15 text-primary" : ""
      }`}
    >
      {look === "accent" ? (
        <span className="relative flex h-7 w-7 items-center justify-center rounded-full bg-primary text-primary-foreground">
          {children}
        </span>
      ) : (
        <span className="relative flex items-center justify-center">{children}</span>
      )}
    </span>
  );
}

function TaskTab({
  active,
  onClick,
  href,
  icon: Icon,
  label,
  accent,
  badge,
  badgeLabel,
  runBadge: run,
}: {
  active?: boolean;
  onClick: () => void;
  /** A route: the tab is a link, and `onClick` is its first step. */
  href?: string;
  icon: ThemedIcon;
  label: string;
  accent?: boolean;
  /** A count that waits for the member, drawn on the icon. */
  badge?: number | null;
  /** The words of that count, for a screen reader. */
  badgeLabel?: string;
  /** The run badge (`runBadge`): the Chats tab carries it. */
  runBadge?: ReturnType<typeof runBadge>;
}) {
  const look: BarLook = accent ? "accent" : active ? "selected" : "idle";
  const inner = (
    <>
      <BarIcon look={look}>
        <Icon size={look === "accent" ? 16 : 20} strokeWidth={look === "idle" ? 2 : 2.4} />
        {badge ? (
          <NavBadge count={badge} tone="info" label={badgeLabel ?? `${badge} waiting`} placement="tab" />
        ) : run ? (
          <NavBadge count={run.count} tone={run.tone} label={run.label} placement="tab" />
        ) : null}
      </BarIcon>
      <span className={`w-full truncate pb-0.5 text-center text-[10px] leading-none ${BAR_LABEL[look]}`}>{label}</span>
    </>
  );
  const cls = BAR_TAB;
  if (href) {
    return (
      <Link href={href} onClick={onClick} aria-current={active ? "page" : undefined} className={cls}>
        {inner}
      </Link>
    );
  }
  return (
    <button onClick={onClick} aria-current={active ? "page" : undefined} className={cls}>
      {inner}
    </button>
  );
}
