"use client";

/**
 * Shared FilterPills component — Metorite Design System
 *
 * Rounded pill buttons for filtering lists (agents, models, etc.).
 * Use this instead of ad-hoc rounded-full buttons for a consistent look.
 *
 * Usage:
 *   <FilterPills
 *     items={[{ id: "all", label: "All", count: 12 }, ...]}
 *     activeId={filter}
 *     onChange={setFilter}
 *   />
 *
 * One line inside a `ScrollStrip` (2026-10-06): a row wider than its pane
 * fades at the edge and gets an arrow there, so every pill stays reachable
 * without a scrollbar. `ScrollStrip.tsx` holds the rules.
 */

import React from "react";
import ScrollStrip from "@/components/ScrollStrip";

/**
 * The count of an inactive pill. It is dimmed to 60%, which put it at
 * 2.62 : 1 in Aroh light. Under the design refresh (`html[data-refresh]`) it
 * keeps the pill's own muted ink, 4.5 : 1 or more (THEME-1m, task 5451). Flag
 * off: unchanged. A CSS variant, not `DESIGN_REFRESH`: this file is in the
 * Studio screen kit, whose runtime has no `process` (`frameRuntime.test.ts`).
 */
export const INACTIVE_COUNT_CLASS = "ml-1 opacity-60 [html[data-refresh]_&]:opacity-100";

export interface FilterPillDef {
  id: string;
  label: string;
  count?: number;
}

export interface FilterPillsProps {
  items: FilterPillDef[];
  activeId: string;
  onChange: (id: string) => void;
  className?: string;
  /**
   * The name that a screen reader gives the strip. "Filters" unless the pills
   * do something else, such as "Sort by" (ORG-USAGE-1 fix round 2).
   */
  label?: string;
}

export default function FilterPills({
  items,
  activeId,
  onChange,
  className = "",
  label = "Filters",
}: FilterPillsProps) {
  return (
    <div
      className={`flex items-center px-3 sm:px-4 py-2 border-b border-border glass:border-(color:--frame-line) shrink-0 ${className}`}
    >
      <ScrollStrip label={label} revealKey={activeId} className="gap-1">
        {items.map((item) => (
          <button
            key={item.id}
            onClick={() => onChange(item.id)}
            aria-pressed={activeId === item.id}
            className={`text-xs px-2.5 py-1 rounded-full whitespace-nowrap shrink-0 tech-transition ${
              activeId === item.id
                ? "bg-primary text-primary-foreground font-medium"
                : "text-muted-foreground hover:text-foreground hover:bg-secondary"
            }`}
          >
            {item.label}
            {item.count !== undefined && (
              <span className={activeId === item.id ? "ml-1" : INACTIVE_COUNT_CLASS}>{item.count}</span>
            )}
          </button>
        ))}
      </ScrollStrip>
    </div>
  );
}
