"use client";

import { useCloseOnBarTap } from "@/lib/phoneBarTap";
import { useClampedMenu } from "@/lib/menuClamp";
import AppIcon from "@/components/Icon";
import type { ThemedIcon } from "@/components/Icon";
import { useEffect } from "react";
import { isSecondPress, type PressEvent } from "@/lib/repeatPress";

/**
 * THE right-click menu (WS-27bd item 5).
 *
 * A lightweight menu with no primitive behind it: it follows the established
 * click-away popover pattern (a full-screen catcher + an absolute `bg-popover`
 * panel — see StatusPicker/SnoozeMenu) and adds viewport-flip so it never opens
 * off-screen. Flat item list (with optional section labels / separators /
 * checkmarks) — no flyout submenus, which keeps it robust; a "Change stage"
 * group is just labelled items.
 *
 * **Promoted here from `app/tasks/components/` unchanged**, because /projects
 * needed the same interaction and writing a second one is the defect CLAUDE.md
 * §5 names. `/tasks` reaches it through a re-export shim at the old path, so
 * its five call sites are untouched. `src/lib/sharedTaskUi.test.ts` fences the
 * "only one of these exists" half — including the pre-existing THIRD copy
 * inside `app/email/components/EmailList.tsx`, which is recorded there as an
 * exemption naming it rather than swept into this slice.
 *
 * What it deliberately does NOT own: the items. A surface builds its own
 * `CtxItem[]` — /projects builds them from the declared registry in
 * `app/projects/lib/taskMenu.ts`, /tasks from `useCardActions`.
 */

export type CtxItem =
  | {
      kind: "item";
      label: string;
      icon?: ThemedIcon;
      onSelect: () => void;
      danger?: boolean;
      checked?: boolean;
    }
  | { kind: "label"; label: string }
  | { kind: "sep" };

/** The items the arrow keys move between. */
const MENU_ITEMS = '[role="menuitem"], [role="menuitemcheckbox"]';

/**
 * Pick one item, and close the menu. The pick always runs. It notes its press
 * first: the menu closes at once, so the second tap of a double tap lands on
 * what was under it, and a guarded Done there must ignore it (task 6714).
 */
export function pickItem(e: PressEvent, item: { onSelect: () => void }, onClose: () => void): void {
  isSecondPress(e);
  item.onSelect();
  onClose();
}

export function ContextMenu({
  x,
  y,
  items,
  onClose,
  autoFocus = false,
}: {
  x: number;
  y: number;
  items: CtxItem[];
  onClose: () => void;
  /**
   * Move the focus to the first item when the menu opens. A menu opened from
   * the keyboard (a "···" button) needs it, or Tab walks the page behind it.
   * Escape still closes it, and the caller puts the focus back.
   */
  autoFocus?: boolean;
}) {
  // Flip into view if the click was near a screen edge. The foot is the phone
  // bar's top edge when a bar shows, and a menu taller than the room scrolls.
  const { ref, pos, maxHeight } = useClampedMenu(x, y);

  useEffect(() => {
    if (autoFocus) ref.current?.querySelector<HTMLButtonElement>("button")?.focus();
  }, [autoFocus]);

  // A bar tap closes the menu (MOB-9).
  useCloseOnBarTap(onClose);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
        return;
      }
      // Arrow keys move between the items, and wrap. Home and End jump to
      // the ends. From outside the menu, ArrowDown enters it at the top.
      const items = [...(ref.current?.querySelectorAll<HTMLElement>(MENU_ITEMS) ?? [])];
      if (items.length === 0) return;
      const at = items.indexOf(document.activeElement as HTMLElement);
      const go = (i: number) => {
        e.preventDefault();
        items[(i + items.length) % items.length].focus();
      };
      if (e.key === "ArrowDown") go(at < 0 ? 0 : at + 1);
      else if (e.key === "ArrowUp") go(at < 0 ? items.length - 1 : at - 1);
      else if (e.key === "Home" && at >= 0) go(0);
      else if (e.key === "End" && at >= 0) go(items.length - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-[80]"
      onClick={onClose}
      onContextMenu={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div
        ref={ref}
        style={{ left: pos.x, top: pos.y, ...(maxHeight ? { maxHeight, overflowY: "auto" as const } : {}) }}
        onClick={(e) => e.stopPropagation()}
        role="menu"
        className="absolute min-w-[196px] max-w-[240px] overflow-hidden rounded-lg border border-border bg-popover py-1 text-popover-foreground shadow-xl"
      >
        {items.map((it, i) => {
          if (it.kind === "sep") {
            return <div key={i} role="separator" className="my-1 h-px bg-border" />;
          }
          if (it.kind === "label") {
            return (
              <div
                key={i}
                role="presentation"
                className="px-3 pb-0.5 pt-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground"
              >
                {it.label}
              </div>
            );
          }
          const Icon = it.icon;
          return (
            <button
              key={i}
              type="button"
              role={it.checked === undefined ? "menuitem" : "menuitemcheckbox"}
              aria-checked={it.checked === undefined ? undefined : it.checked}
              onClick={(e) => pickItem(e, it, onClose)}
              className={[
                "tech-transition flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm hover:bg-secondary",
                it.danger ? "text-destructive" : "text-foreground",
              ].join(" ")}
            >
              {Icon && <Icon className="h-3.5 w-3.5 shrink-0" />}
              <span className="min-w-0 flex-1 truncate">{it.label}</span>
              {it.checked && (
                <AppIcon name="Check" className="h-3.5 w-3.5 shrink-0 text-primary" />
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
