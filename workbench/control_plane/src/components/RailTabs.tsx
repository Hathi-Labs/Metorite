"use client";

/**
 * RailTabs: the tabs of a window. A column down the left side from the `sm` width up, and one row that
 * scrolls sideways below it. The tab look is the one of `Tabs` (underline variant): the same active
 * colours, size and weight, with the rule on the left edge in the column.
 *
 * It lives beside `Tabs` and not in it, because `Tabs` is also in the Studio kit, and a change there
 * changes the sheet of every Studio app (`kitMainSheet.test.ts`). It is shared: any window with tabs uses it.
 * The ARIA tabs pattern is on: `panelId` names the panel, only the selected tab is in the tab order, and
 * the arrow keys, Home and End move the selection.
 */
import { useRef } from "react";

import Icon from "@/components/Icon";

import type { TabDef } from "./Tabs";

export interface RailTabsProps {
  tabs: TabDef[];
  activeTab: string;
  onTabChange: (id: string) => void;
  /** The id of the panel these tabs control. */
  panelId: string;
  className?: string;
}

export default function RailTabs({ tabs, activeTab, onTabChange, panelId, className = "" }: RailTabsProps) {
  const bar = useRef<HTMLDivElement>(null);

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const i = tabs.findIndex((t) => t.id === activeTab);
    const last = tabs.length - 1;
    const column = typeof window !== "undefined" && window.matchMedia?.("(min-width: 640px)").matches;
    const next = column ? "ArrowDown" : "ArrowRight";
    const prev = column ? "ArrowUp" : "ArrowLeft";
    const to =
      e.key === next || e.key === "ArrowRight" && !column ? (i + 1) % tabs.length
      : e.key === prev || e.key === "ArrowLeft" && !column ? (i - 1 + tabs.length) % tabs.length
      : e.key === "Home" ? 0
      : e.key === "End" ? last
      : -1;
    if (to < 0 || tabs.length === 0) return;
    e.preventDefault();
    onTabChange(tabs[to].id);
    requestAnimationFrame(() => {
      bar.current?.querySelectorAll<HTMLElement>('[role="tab"]')[to]?.focus({ preventScroll: true });
    });
  };

  return (
    <div
      ref={bar}
      role="tablist"
      aria-orientation="vertical"
      onKeyDown={onKeyDown}
      className={`flex shrink-0 items-center gap-1 overflow-x-auto scrollbar-hide sm:flex-col sm:items-stretch sm:gap-0.5 sm:overflow-x-visible sm:overflow-y-auto ${className}`}
    >
      {tabs.map((t) => {
        const active = activeTab === t.id;
        return (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${panelId}-tab-${t.id}`}
            aria-selected={active}
            aria-controls={panelId}
            tabIndex={active ? 0 : -1}
            title={t.note}
            onClick={() => onTabChange(t.id)}
            className={`tech-transition flex items-center gap-1.5 whitespace-nowrap rounded-t-lg border-b-2 px-3 py-2 text-sm font-medium sm:rounded-l-none sm:rounded-r-lg sm:border-b-0 sm:border-l-2 ${
              active
                ? "border-primary bg-primary/5 text-foreground"
                : "border-transparent text-muted-foreground hover:bg-secondary/50 hover:text-foreground"
            }`}
          >
            {t.icon && <Icon name={t.icon} className={`h-3.5 w-3.5 ${t.iconClass ?? ""}`} />}
            {t.label}
          </button>
        );
      })}
    </div>
  );
}
