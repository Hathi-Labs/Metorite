"use client";

/**
 * The New button of a project (WS-39 EM-3, §13.10.6): Task, Milestone and
 * "Set it up with Mira", each with its one line.
 *
 * The page draws it only while `PROJECTS_PLAN_VIEW_ORGS` holds the org. The
 * Mira row shows only where the shell holds the one assistant, because only
 * that assistant takes a draft.
 */
import { useRef, useState } from "react";

import Icon from "@/components/Icon";
import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { useDismiss } from "@/hooks/useDismiss";

import { MILESTONE_LINE, MIRA_LINE, TASK_LINE } from "../lib/planView";

export function NewMenu({
  compact,
  onTask,
  onMilestone,
  onMira,
}: {
  /** The phone's bar: the icon alone. */
  compact: boolean;
  onTask: () => void;
  onMilestone: () => void;
  onMira?: () => void;
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const root = useRef<HTMLDivElement | null>(null);
  const open = anchor !== null;
  const close = () => setAnchor(null);
  useDismiss(open, close, root);

  const rows = [
    { key: "task", icon: "CircleCheck", title: "Task", line: TASK_LINE, run: onTask },
    { key: "milestone", icon: "Diamond", title: "Milestone", line: MILESTONE_LINE, run: onMilestone },
    ...(onMira
      ? [{ key: "mira", icon: "Sparkles", title: "Set it up with Mira", line: MIRA_LINE, run: onMira }]
      : []),
  ];

  /** Up and Down move between the rows, as in the other menus. */
  const step = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      anchor?.focus();
      close();
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const items = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("[role=menuitem]")];
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    const next = (at + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[next]?.focus();
  };

  return (
    <div ref={root} className="shrink-0">
      <Button
        size={compact ? "icon-sm" : "sm"}
        icon="Plus"
        aria-label="New"
        aria-haspopup="menu"
        aria-expanded={open}
        data-new-menu=""
        onClick={(event) => setAnchor(open ? null : event.currentTarget)}
      >
        {/* The word gives way to the project name on a narrow window. */}
        {compact ? null : <span className="hidden lg:inline">New</span>}
      </Button>
      <AnchoredPanel
        anchor={anchor}
        open={open}
        align="end"
        containFocus
        className="w-72"
        panelProps={{ role: "menu", "aria-label": "New", onKeyDown: step }}
      >
        <div className="p-1">
          {rows.map((row) => (
            <Button
              key={row.key}
              variant="ghost"
              role="menuitem"
              layout="flex w-full items-start gap-2 whitespace-normal text-left"
              // Two lines of text: the fixed control height of the look would cut them.
              className="px-2 py-2 glass:h-auto glass:py-2 glass:pointer-coarse:h-auto"
              data-new={row.key}
              onClick={() => {
                anchor?.focus();
                close();
                row.run();
              }}
            >
              <Icon name={row.icon} className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden />
              <span className="min-w-0">
                <span className="block text-xs font-medium text-foreground">{row.title}</span>
                <span className="block whitespace-normal text-[11px] font-normal text-muted-foreground">
                  {row.line}
                </span>
              </span>
            </Button>
          ))}
        </div>
      </AnchoredPanel>
    </div>
  );
}
