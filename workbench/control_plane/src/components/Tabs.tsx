"use client";

/**
 * Shared Tabs component — Metorite Design System
 *
 * Two variants:
 *   - "segmented" — pill-group style (like Settings > Models).
 *     Best for 2–5 short text labels. Active tab has card bg + shadow.
 *   - "underline"  — bottom-border highlight style (like Integrations).
 *     Best for tabs with icons or longer labels.
 *
 * Usage:
 *   <Tabs
 *     tabs={[{ id: "apis", label: "APIs", icon: "Zap" }, ...]}
 *     activeTab={tab}
 *     onTabChange={setTab}
 *     variant="underline"
 *   />
 */

import Link from "next/link";
import React from "react";
import Icon from "@/components/Icon";

/**
 * The tab counts. They are dimmed to 60% (underline) and 50% (segmented),
 * which put them at 3.70 : 1 in Aroh light. Under the design refresh
 * (`html[data-refresh]`) they keep the tab's own ink, 4.5 : 1 or more
 * (THEME-1m, task 5451). Flag off: unchanged. A CSS variant, not
 * `DESIGN_REFRESH`: this file is in the Studio screen kit, whose runtime has
 * no `process` (`frameRuntime.test.ts`).
 */
export const UNDERLINE_COUNT_CLASS = "ml-1 text-[10px] tabular-nums opacity-60 [html[data-refresh]_&]:opacity-100";
export const SEGMENTED_COUNT_CLASS = "ml-1 opacity-50 [html[data-refresh]_&]:opacity-100";

/** The capsule track of the segmented bar. The compositional Tabs of the studio kit draws the same one. */
export const SEGMENT_TRACK = "flex items-center gap-0.5 p-0.5 rounded-lg bg-secondary/50 glass:rounded-full glass:bg-secondary glass:p-0.5";

/** One segment of the segmented bar, active or at rest. */
export function segmentClass(active: boolean): string {
  return `flex items-center gap-1.5 px-4 py-1.5 rounded-md text-xs font-medium tech-transition whitespace-nowrap glass:h-6 glass:rounded-full glass:px-3 glass:py-0 glass:text-footnote glass:pointer-coarse:h-9 ${
    active
      ? "bg-card text-foreground shadow-sm glass:bg-segment glass:shadow-md"
      : "text-muted-foreground hover:text-foreground"
  }`;
}

export interface TabDef {
  id: string;
  label: string;
  /**
   * Lucide icon NAME, e.g. "Zap". A name rather than a component so a tab bar
   * cannot pin its icons to one pack while the rest of the app follows the
   * theme — see DESIGN_SYSTEM.md.
   */
  icon?: string;
  /** Colour classes for the icon, e.g. an app's hue. */
  iconClass?: string;
  /** Optional badge count shown next to label */
  count?: number;
  /** Optional tooltip / aria-description */
  note?: string;
  /**
   * Make this tab a real LINK rather than a button.
   *
   * Added for the People app, whose six surfaces are separate ROUTES rather
   * than states of one page. Without it that app would need a second tab bar
   * of its own — a parallel look nobody would keep in step with this one.
   * A link is also the honest control for a navigation: it gets middle-click,
   * open-in-new-tab, a real `href` on hover, and prefetch, none of which an
   * `onClick` button can offer.
   *
   * When present, `onTabChange` is NOT called — the route change is the
   * state change, and calling both would fire a redundant re-render.
   */
  href?: string;
  /**
   * The CRM record sheet names its Timeline tab as a guide anchor
   * (`crm.timeline-tab`, WS-OB GD-10b). Only that call site sets it, and only
   * the underline button reads it. Every other tab draws the same DOM as
   * before. The attribute is a literal because fence F1 refuses an expression.
   */
  guideAnchor?: boolean;
  /**
   * The tab shows but does not open (underline button tabs only). It carries
   * `aria-disabled`, and a click does nothing. Pair it with a visible hint.
   */
  disabled?: boolean;
}

export interface TabsProps {
  tabs: TabDef[];
  activeTab: string;
  onTabChange: (id: string) => void;
  /** Visual variant. Default: "segmented" */
  variant?: "segmented" | "underline";
  /** Extra className applied to the outer container */
  className?: string;
  /**
   * Where this bar sits, which decides its OWN chrome.
   *
   * * `"page"` (the default, and every caller before 2026-09-21) tops a whole
   *   surface: page gutters, and a rule under it separating it from content.
   * * `"inline"` sits inside something that already has padding and a border
   *   — a panel section, a card. It drops both.
   *
   * ⚠️ **A prop, and not a `className` the caller passes.** The container's
   * padding is written as `px-4 sm:px-6`, and Tailwind decides precedence by
   * the order rules appear in the generated stylesheet, never by the order of
   * the class attribute. So a caller's `px-0` loses, silently. `Input.tsx`
   * carries the long version of this lesson; eleven call sites paid for it
   * there, and inventing a second tab bar to escape it would be worse.
   */
  chrome?: "page" | "inline";
  /**
   * The id of the panel these tabs control. When set, the underline variant
   * follows the ARIA tabs pattern: each tab gets `aria-controls`, only the
   * selected tab is in the tab order, and the arrow keys, Home and End move
   * the selection. Without it, the bar draws as before.
   */
  panelId?: string;
  /** Underline variant: less padding and gap, for a bar with many tabs. */
  dense?: boolean;
  /**
   * Underline variant: a column down the left side from the `sm` width up, one
   * scrolling row below it. For the tabs of a window (Calendar settings).
   */
  rail?: boolean;
}

/**
 * Unified tab bar. Use this component on every page that has tabs
 * to keep the look-and-feel consistent across the Control Plane.
 */
export default function Tabs({
  tabs,
  activeTab,
  onTabChange,
  variant = "segmented",
  className = "",
  chrome = "page",
  panelId,
  dense = false,
  rail = false,
}: TabsProps) {
  const CONTAINER =
    chrome === "inline"
      ? ""
      : "px-4 sm:px-6 pt-3 border-b border-border";
  if (variant === "underline") {
    // Arrow keys, Home and End move the selection (panelId only).
    const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
      if (!panelId) return;
      const i = tabs.findIndex((t) => t.id === activeTab);
      const last = tabs.length - 1;
      const to =
        e.key === "ArrowRight" ? (i + 1) % tabs.length
        : e.key === "ArrowLeft" ? (i - 1 + tabs.length) % tabs.length
        : e.key === "Home" ? 0
        : e.key === "End" ? last
        : -1;
      if (to < 0 || tabs.length === 0) return;
      e.preventDefault();
      onTabChange(tabs[to].id);
      const bar = e.currentTarget;
      requestAnimationFrame(() => {
        const el = bar.querySelectorAll<HTMLElement>('[role="tab"]')[to];
        // Focus without a scroll: the owner of the bar scrolls the tab into view.
        el?.focus({ preventScroll: true });
      });
    };
    return (
      <div
        className={`flex items-center ${dense ? "gap-0" : "gap-1"} pb-0 shrink-0 overflow-x-auto scrollbar-hide${rail ? " sm:flex-col sm:items-stretch sm:gap-0.5 sm:overflow-x-visible sm:overflow-y-auto" : ""} ${CONTAINER} ${className}`}
        role="tablist"
        onKeyDown={onKeyDown}
      >
        {tabs.map((t) => {
          const active = activeTab === t.id;
          const cls = `flex items-center gap-1.5 ${dense ? "px-2" : "px-3"} py-2 text-sm font-medium rounded-t-lg border-b-2 tech-transition whitespace-nowrap${rail ? " sm:rounded-lg sm:border-b-0 sm:border-l-2 sm:rounded-l-none" : ""} ${
            active
              ? "border-primary text-foreground bg-primary/5"
              : "border-transparent text-muted-foreground hover:text-foreground hover:bg-secondary/50"
          }`;
          const inner = (
            <>
              {t.icon && <Icon name={t.icon} className={`w-3.5 h-3.5 ${t.iconClass ?? ""}`} />}
              {t.label}
              {t.count !== undefined && (
                <span className={UNDERLINE_COUNT_CLASS}>{t.count}</span>
              )}
            </>
          );
          return t.href ? (
            <Link
              key={t.id}
              href={t.href}
              role="tab"
              aria-selected={active}
              // `page`, not `true`: for a link-tab the active one IS the
              // current document, and that is the value a screen reader
              // announces as "current page" rather than merely "selected".
              aria-current={active ? "page" : undefined}
              title={t.note}
              className={cls}
            >
              {inner}
            </Link>
          ) : t.guideAnchor ? (
            <button
              key={t.id}
              data-guide="crm.timeline-tab"
              role="tab"
              aria-selected={active}
              onClick={() => onTabChange(t.id)}
              title={t.note}
              className={cls}
            >
              {inner}
            </button>
          ) : (
            <button
              key={t.id}
              role="tab"
              id={panelId ? `${panelId}-tab-${t.id}` : undefined}
              aria-selected={active}
              aria-controls={panelId}
              tabIndex={panelId ? (active ? 0 : -1) : undefined}
              aria-disabled={t.disabled ? true : undefined}
              onClick={() => (t.disabled ? undefined : onTabChange(t.id))}
              title={t.note}
              className={cls}
            >
              {inner}
            </button>
          );
        })}
      </div>
    );
  }

  // Default: segmented control
  return (
    <div
      className={`flex items-center gap-0.5 shrink-0 ${
        chrome === "inline" ? "" : "pb-3"
      } ${CONTAINER} ${className}`}
    >
      <div
        // Glass (D143, GL-2): Aroh's TabBar, a capsule track holding capsule segments.
        // GL-6: the track is 28 px, the toolbar size. Each segment is 24 px.
        className={SEGMENT_TRACK}
        role="tablist"
      >
        {tabs.map((t) => {
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              role="tab"
              aria-selected={active}
              onClick={() => onTabChange(t.id)}
              title={t.note}
              className={segmentClass(active)}
            >
              {t.icon && <Icon name={t.icon} className="w-3.5 h-3.5" />}
              {t.label}
              {t.count !== undefined && (
                <span className={SEGMENTED_COUNT_CLASS}>{t.count}</span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
