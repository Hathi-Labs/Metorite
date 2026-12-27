"use client";

/**
 * The APP BAR — the title bar every app opens with.
 *
 * **The rule (owner, 2026-10-10):** the shell bar at the top of the window is
 * constant across Metorite, and an app never renders into it. Every app opens
 * with THIS bar, under the shell bar, at the top of its own content area. It
 * holds, left to right:
 *
 *   [rail toggle] | [icon] <h1>App</h1> subtitle  [actions]        [tools …]
 *
 * - `back` — a sub-page's way back to its app (Teams to Organisation). It
 *   takes the rail toggle's place at the left end.
 * - `rail` — the toggle for the app's left rail. Omit it where there is none.
 *   The Email app's in-app toggle is the model the owner named.
 * - `icon` — the app's icon. By default it is the icon of the nav pane that
 *   owns this route, so the bar and the sidebar cannot disagree. Pass a name
 *   for a route no pane owns (My Day at `/`), or `null` for none.
 * - `title` — the app's name. **This is the app's one `<h1>`.** A pane or a
 *   page under the bar titles itself with an `<h2>` (`PageHeader`,
 *   `SettingsHeader`).
 * - `subtitle` — the scope line beside the name.
 * - `actions` — app-level verbs that sit next to the name (Capture).
 * - `tools` — pushed to the right end: the bell, the assistant, refresh,
 *   settings.
 *
 * One height (`h-10`, more only when the row wraps), one order and one look
 * in every app. That sameness is the point: the eye finds the name at the
 * left and the tools at the right, whichever app is open.
 *
 * `compact` is the phone bar. It has no rail and no divider, and the title is
 * what you are looking at, so it reads at body size and takes the free width.
 * On a phone the bar is ALWAYS the compact one, so an app that passes no
 * `compact` still gets the phone's shape there, not the desktop row. The
 * compact bar keeps the scope line, muted, after the name, and it gives way
 * first.
 *
 * History. Until 2026-09-24 the bar had no component, and Projects and My
 * Tasks each drew their own. From 2026-10-08 (NS-1) the desktop bar portalled
 * its contents into slots in the shell bar. The owner reversed that on
 * 2026-10-10: the shell bar is the product's frame, and an app's name and
 * tools belong to the app, where the eye looks for them.
 *
 * Fences: `AppTopBar.test.ts` (the markup), `lib/shell/appBar.test.ts` (every
 * live pane renders this bar, and nothing renders into the shell bar),
 * `pageHeading.test.ts` (the one `<h1>`) and `sharedTaskUi.test.ts` (nobody
 * declares a second bar).
 */

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { useViewMode } from "@/components/ViewModeProvider";
import { useFloor } from "@/lib/floorContext";
import { PANES, type NavPane } from "@/lib/nav";
import { contextPane, shellBarOn } from "@/lib/shell/registry";

export interface AppTopBarRail {
  open: boolean;
  onToggle: () => void;
  /** What the rail holds, for the label: "the project tree", "your lists". */
  noun: string;
}

export interface AppTopBarBack {
  href: string;
  /** Read by a screen reader, and the tooltip: "Back to Organisation". */
  label: string;
}

export interface AppTopBarProps {
  title: ReactNode;
  subtitle?: ReactNode;
  /**
   * A Lucide name. Omitted, the bar takes the icon of the nav pane that owns
   * the route (`appBarIcon`). `null` draws no icon.
   */
  icon?: string | null;
  rail?: AppTopBarRail;
  /** A sub-page's way back, drawn at the left end, before the name. */
  back?: AppTopBarBack;
  actions?: ReactNode;
  tools?: ReactNode;
  /** The phone bar: no rail, no divider, the title at body size. */
  compact?: boolean;
}

/** The rail toggle's label. Says what a press will do. */
export function railLabel(rail: Pick<AppTopBarRail, "open" | "noun">): string {
  return `${rail.open ? "Hide" : "Show"} ${rail.noun}`;
}

/**
 * The app that owns a route: the nav pane with the longest matching `href`.
 * So `/people/me` is My Profile, and `/people/chart` is the People app. Null
 * when no pane owns the route. A layout that serves two panes (People and My
 * Profile) names its bar from this.
 */
export function appBarPane(pathname: string | null): NavPane | null {
  if (!pathname) return null;
  return contextPane(pathname, PANES);
}

/** The icon of the app that owns a route, or null. */
export function appBarIcon(pathname: string | null): string | null {
  return appBarPane(pathname)?.icon ?? null;
}

/**
 * The heading element of an app: the one place that writes it
 * (`pageHeading.test.ts`). The bar below draws the name with it. A page with
 * no bar may draw its own first heading with it, and pass its own class. The
 * full view of the chat does so: it covers the page and its bar, and both are
 * inert under it (QA-1). A page takes one of these, never two, and never one
 * beside a bar.
 */
export function AppHeading({ className, children }: { className: string; children: ReactNode }) {
  return <h1 className={className}>{children}</h1>;
}

export function AppTopBar({
  title,
  subtitle,
  icon,
  rail,
  back,
  actions,
  tools,
  compact = false,
}: AppTopBarProps) {
  const pathname = usePathname();
  const { isMobile } = useViewMode();
  const glyph = icon === undefined ? appBarIcon(pathname) : icon;

  // Both bars end in a hairline, in glass too (owner, 2026-11-01: "a
  // horizontal separator line under the app headings, so that the cutoff
  // scroll is more deliberate"). The bar stays clear: a fill drew a band.
  //
  // The name and the scope line, one spelling in both bars. ⚠️ The order of
  // giving way is the point (round 2, measured at 1024px). The scope line
  // shrinks first, to nothing. Only then does the name give way, and it
  // truncates with an ellipsis: `max-w-full` holds it to the box it is in, so
  // it never paints over the control beside it.
  const name = (
    <div className="flex min-w-0 items-baseline">
      <AppHeading className="max-w-full shrink-0 truncate text-sm font-medium text-foreground">{title}</AppHeading>
      {subtitle ? (
        <span className="ml-2 min-w-0 truncate text-xs text-muted-foreground">{subtitle}</span>
      ) : null}
    </div>
  );

  if (compact || isMobile) {
    return (
      <div data-app-bar="compact" className="flex h-10 shrink-0 items-center gap-1 border-b border-border bg-card px-2 glass:relative glass:z-10 glass:bg-transparent">
        {back ? <BackLink back={back} /> : null}
        <div className="flex min-w-0 flex-1">{name}</div>
        {actions || tools ? (
          <div data-app-bar-actions className="flex shrink-0 items-center gap-0.5">
            {actions}
            {tools}
          </div>
        ) : null}
      </div>
    );
  }

  // ⚠️ The row WRAPS when it runs out of room (round 2). The tools go to a
  // second line, right-aligned, and the bar grows. Nothing leaves the screen
  // and nothing sits under the name. A "More" menu was the other choice. It
  // was not taken, because the tools carry their own anchored popovers (the
  // bell's list, Calendar's settings), and a menu would unmount them on every
  // resize. `components/ui` has no menu primitive that can hold them.
  return (
    <div
      data-app-bar="desktop"
      className="flex min-h-10 min-w-0 shrink-0 flex-wrap items-center gap-x-2 gap-y-1 border-b border-border bg-card px-2 py-1 glass:relative glass:z-10 glass:bg-transparent"
    >
      {/* ⚠️ The LEFT group is ONE flex item that never wraps (round 3): the
          way back or the rail toggle, the divider, the icon and the name.
          So the toggle and the name never land on two lines. When the group
          has no room, it shrinks: the scope line first, then the name. Only
          the actions and the tools wrap to a second line. */}
      <div data-app-bar-name className="flex min-w-0 flex-nowrap items-center gap-2">
        {back ? <BackLink back={back} /> : null}
        {rail ? (
          <>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-expanded={rail.open}
              icon={rail.open ? "PanelLeftClose" : "PanelLeftOpen"}
              aria-label={railLabel(rail)}
              title={railLabel(rail)}
              onClick={rail.onToggle}
              className="shrink-0"
            />
            <div className="h-4 w-px shrink-0 bg-border" aria-hidden />
          </>
        ) : null}
        {glyph ? (
          <Icon name={glyph} size={15} className="ml-1 shrink-0 text-muted-foreground" />
        ) : null}
        {name}
      </div>
      {actions ? <div data-app-bar-actions className="flex shrink-0 items-center gap-1">{actions}</div> : null}
      {tools ? (
        <div className="ml-auto flex min-w-0 max-w-full flex-wrap items-center justify-end gap-1">{tools}</div>
      ) : null}
    </div>
  );
}

/**
 * The touch size of the back link, in the floor view of a Studio app only (STU-D23a-2). A
 * `Button` of the same size grows to 40 px on a touch screen. This link is not a `Button`, so it
 * adds the same classes itself. It adds them only inside the floor view (`lib/floorContext.ts`):
 * on every other page its classes stay as they were, also on a phone.
 */
export const BACK_LINK_FLOOR = " pointer-coarse:h-10 pointer-coarse:w-10";

/** The way back out of a sub-page, such as Teams back to Organisation. */
function BackLink({ back }: { back: AppTopBarBack }) {
  const floor = useFloor();
  return (
    <>
      <Link
        href={back.href}
        aria-label={back.label}
        title={back.label}
        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-muted-foreground tech-transition hover:bg-secondary hover:text-foreground${floor ? BACK_LINK_FLOOR : ""}`}
      >
        <Icon name="ArrowLeft" size={15} />
      </Link>
      <div className="h-4 w-px shrink-0 bg-border" aria-hidden />
    </>
  );
}

/**
 * The search trigger for the bar. It opens the same palette ⌘K opens.
 *
 * One component, so the label, the glyph and the shortcut hint are one
 * spelling in both apps.
 */
export function AppSearchButton({
  onOpen,
  title = "Search every project (⌘K)",
  disabled,
}: {
  onOpen: () => void;
  title?: string;
  disabled?: boolean;
}) {
  // The command bar is the one search (§6.7 rule 1). With the shell bar on,
  // an app's own search button would be a second box that says "Search".
  if (shellBarOn()) return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      icon="Search"
      onClick={onOpen}
      title={title}
      disabled={disabled}
    >
      Search
    </Button>
  );
}

export default AppTopBar;
