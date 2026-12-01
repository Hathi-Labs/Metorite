"use client";

/**
 * AMR-21b (task 4744): the "View options" menu of the Agents toolbar.
 *
 * Reading this as: below 56 rem, "Collapse all", "Expand all" and "Group by
 * machine" leave the row and sit in one menu, so the toolbar keeps one row
 * with the Machines button and the question pager. From 56 rem the three
 * controls sit in the row, as before. The same three acts serve both places.
 *
 * It uses the shared `ContextMenu` and the shared `Button`, as the "…" menu of
 * a Knowledge page does. It adds no control of its own. The menu opens with
 * focus on its first item when a key opens it, and Escape gives the focus back.
 */
import { useState } from "react";

import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import { themedIcon } from "@/components/Icon";
import Button from "@/components/ui/Button";

import { GROUP_BY_MACHINE_LABEL } from "../lib/agentMap";

/** The name and the tip of the menu button. "More" alone would match the "More" of each row of the nav rail. */
export const MORE_LABEL = "View options";
export const MORE_TIP = "View options: fold all, unfold all, group by machine";
const COLLAPSE_WORD = "Collapse all";
const EXPAND_WORD = "Expand all";

/**
 * The container width from which the folds and the machine switch sit in the
 * row. Below it the menu holds them. `hidden` first, so a narrow row draws none.
 * 56 rem is 896 px of toolbar: the widest row (Active and All with words, the
 * Machines button, the question pager and Find at its floor) fits there.
 */
export const FOLDS_INLINE = "hidden @min-[56rem]:flex";
/** The menu button shows below the width where the folds sit in the row. */
export const MORE_HIDDEN_FROM = "@min-[56rem]:hidden";
/**
 * A tighter padding for the buttons of the row below 46 rem, as the select
 * and the words already narrow there. It moves no colour and no type size.
 */
export const TIGHT_PAD = "@max-[46rem]:px-1.5 glass:@max-[46rem]:px-1.5";

export interface MoreMenuActs {
  byMachine: boolean;
  onByMachine: (next: boolean) => void;
  onCollapseAll: () => void;
  onExpandAll: () => void;
}

/** The rows of the menu, in the order of the controls that they replace. */
export function moreMenuItems(acts: MoreMenuActs): CtxItem[] {
  return [
    { kind: "item", label: COLLAPSE_WORD, icon: themedIcon("ChevronsDownUp"), onSelect: acts.onCollapseAll },
    { kind: "item", label: EXPAND_WORD, icon: themedIcon("ChevronsUpDown"), onSelect: acts.onExpandAll },
    { kind: "sep" },
    {
      kind: "item",
      label: GROUP_BY_MACHINE_LABEL,
      icon: themedIcon("Server"),
      checked: acts.byMachine,
      onSelect: () => acts.onByMachine(!acts.byMachine),
    },
  ];
}

export function ToolbarMore(props: MoreMenuActs) {
  const [menu, setMenu] = useState<{ x: number; y: number; keyboard: boolean; button: HTMLElement } | null>(null);
  return (
    <span className={`flex shrink-0 ${MORE_HIDDEN_FROM}`} data-agent-toolbar-more="">
      <Button
        variant="ghost"
        size="icon-sm"
        icon="MoreHorizontal"
        aria-label={MORE_LABEL}
        title={MORE_TIP}
        aria-haspopup="menu"
        aria-expanded={menu !== null}
        onClick={(event) => {
          const button = event.currentTarget;
          const rect = button.getBoundingClientRect();
          setMenu({ x: rect.left, y: rect.bottom + 2, keyboard: event.detail === 0, button });
        }}
      />
      {menu ? (
        <ContextMenu
          x={Math.max(4, menu.x)}
          y={menu.y}
          items={moreMenuItems(props)}
          autoFocus={menu.keyboard}
          onClose={() => {
            setMenu(null);
            if (menu.keyboard) menu.button.focus();
          }}
        />
      ) : null}
    </span>
  );
}

export default ToolbarMore;
