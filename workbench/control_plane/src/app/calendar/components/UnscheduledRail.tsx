"use client";

import Icon, { themedIcon } from "@/components/Icon";
import { useState } from "react";
import { MyTask } from "@/app/tasks/lib/types";
import { useRemoval } from "@/app/tasks/lib/useRemoval";
import { priorityCell, priorityRank } from "@/app/tasks/lib/priority";
import {
  DEFAULT_BLOCK_MINS,
} from "@/app/tasks/lib/scheduling";
import {
  DRAG_TYPE,
} from "./shared";
import { ContextMenu } from "@/components/ContextMenu";
import { TaskCardShell, TaskCardTitle } from "@/components/TaskCardShell";
import { PriorityChip, TaskMeta } from "@/components/TaskMeta";
import { priorityChip, taskMeta, type MetaChip } from "@/lib/taskCard";
import { DESIGN_REFRESH } from "@/lib/designRefresh";


// ── Unscheduled rail ─────────────────────────────────────────────────────────
export function UnscheduledRail({
  tasks,
  capacityMins,
  capacityTarget,
  leveragedMins,
  oneThingId,
  onToggleOneThing,
  dueSoon,
  urgentWindowHours,
  doneStats,
  onPlan,
  onOpen,
  onTimebox,
  onReschedulePopup,
  onDelete,
  embedded = false,
}: {
  /** In the side panel (CAL-UX-4): no box, title or footer of its own. The tab holds the title, and the bar holds Rebuild my day. */
  embedded?: boolean;
  tasks: MyTask[];
  capacityMins: number;
  capacityTarget: number;
  /** of the booked minutes, how many sit on leveraged/important work (80/20). */
  leveragedMins: number;
  oneThingId: string | null;
  onToggleOneThing: (id: string) => void;
  /** approaching deadlines — rendered as a badge + sort boost ON the normal
   *  cards (one list, no duplication; every card drags + timeboxes alike). */
  dueSoon: { item: MyTask; days: number }[];
  urgentWindowHours: number;
  doneStats: { count: number; mins: number };
  onPlan: () => void;
  onOpen: (id: string) => void;
  /** context menu: timebox into the first free slot (no dragging needed). */
  onTimebox: (t: MyTask) => void;
  /** context menu: exact date/time via the global Schedule popup. */
  onReschedulePopup: (id: string) => void;
  /** context menu: confirm-first delete flow. */
  onDelete: (id: string) => void;
}) {
  const over = capacityMins > capacityTarget;
  // Right-click menu on a card (the rail is desktop-only, so no long-press).
  const removal = useRemoval();
  const [ctx, setCtx] = useState<{ x: number; y: number; item: MyTask } | null>(
    null,
  );
  const leveragePct =
    capacityMins > 0 ? Math.round((leveragedMins / capacityMins) * 100) : 0;
  // ONE list: ★ One Thing first, then approaching deadlines (soonest first),
  // then the rest by the priority matrix. Deadline pressure is a property of
  // a card, not a separate pile.
  const dueDays = new Map(dueSoon.map((d) => [d.item.id, d.days]));
  const ordered = [...tasks].sort((a, b) => {
    const oa = a.id === oneThingId ? 0 : 1;
    const ob = b.id === oneThingId ? 0 : 1;
    if (oa !== ob) return oa - ob;
    const da = dueDays.get(a.id) ?? Infinity;
    const db = dueDays.get(b.id) ?? Infinity;
    if (da !== db) return da - db;
    return (
      priorityRank(a, urgentWindowHours) - priorityRank(b, urgentWindowHours)
    );
  });
  const Box = embedded ? "div" : "aside";
  return (
    <Box
      className={embedded ? "flex min-h-0 flex-1 flex-col" : "hidden w-64 shrink-0 flex-col border-l border-border bg-card md:flex"}
      {...(DESIGN_REFRESH ? { "data-rf-cal-rail": "tasks" } : {})}
    >
      <div className="border-b border-border px-3 py-2">
        {!embedded && (
        <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground" {...(DESIGN_REFRESH ? { "data-rf-cal-title": "" } : {})}>
          <Icon name="CalendarPlus" className="h-3.5 w-3.5 text-primary" />
          Unscheduled
          {tasks.length > 0 && (
            <span className="font-normal tabular-nums text-muted-foreground">{tasks.length}</span>
          )}
        </div>
        )}
        <p className="mt-0.5 text-[11px] text-muted-foreground">
          Drag a card onto the grid to timebox it · click to open.
        </p>
        <div
          className={[
            "mt-1 text-[11px]",
            over ? "font-medium text-warning" : "text-muted-foreground",
          ].join(" ")}
        >
          {embedded && dueSoon.length > 0 ? `${dueSoon.length} due soon · ` : ""}
          {Math.round((capacityMins / 60) * 10) / 10}h /{" "}
          {Math.round((capacityTarget / 60) * 10) / 10}h booked
          {over ? " — over capacity" : ""}
        </div>
        {/* leverage meter (80/20): how much of the booked day is the 20% */}
        {capacityMins > 0 && (
          <div
            className="mt-0.5 text-[11px] text-warning"
            title="Share of booked focus-time on leveraged/important work (the 80/20 scoreboard)"
          >
            ★ {Math.round((leveragedMins / 60) * 10) / 10}h leveraged ·{" "}
            {leveragePct}%
            <span className="mt-0.5 block h-1 overflow-hidden rounded-full bg-secondary">
              <span
                className="block h-full rounded-full bg-warning/80"
                style={{ width: `${Math.min(100, leveragePct)}%` }}
              />
            </span>
          </div>
        )}
        {doneStats.count > 0 && (
          <div className="mt-0.5 inline-flex items-center gap-1 text-[11px] font-medium text-success">
            <Icon name="Check" className="h-3 w-3" />
            {doneStats.count} done ·{" "}
            {Math.round((doneStats.mins / 60) * 10) / 10}h
          </div>
        )}
      </div>
      <div className="flex-1 overflow-y-auto p-2">
        {tasks.length === 0 ? (
          <p className="px-1 py-4 text-center text-[11px] text-muted-foreground">
            Nothing to schedule — My tasks is clear. 🎉
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            {ordered.map((t) => {
              const one = t.id === oneThingId;
              // The chips a board card draws for the same facts, in the same
              // order and words (`taskMeta`): the due day by RX-5's local-day
              // rule, then the estimate. A task with no estimate is booked at
              // the default length, so the rail says that length.
              const chips: MetaChip[] = taskMeta({
                dueAt: t.dueAt,
                completedAt: t.completedAt,
                estimateMins: t.timeEstimateMins ?? DEFAULT_BLOCK_MINS,
              });
              if (t.energy) {
                chips.push({
                  key: "energy",
                  icon: "Zap",
                  label: t.energy[0].toUpperCase() + t.energy.slice(1),
                  tone: "muted",
                  title: `Energy: ${t.energy}`,
                });
              }
              return (
                // The board's task card (`TaskCardShell`), so a task looks
                // the same in Projects, My Tasks and here. Same grammar as a
                // calendar block: a click (or Enter) opens the task, a drag
                // puts it on the grid at a slot, and a right-click opens the
                // rest, with the first free slot.
                <TaskCardShell
                  key={t.id}
                  ariaLabel={one ? `${t.title}, your One Thing` : t.title}
                  parent={t.parent}
                  draggable
                  dense
                  // The rail lists open tasks only (`plannerCandidates`), and
                  // it has no keyboard cursor: Tab walks the cards.
                  completed={false}
                  atCursor={false}
                  className="w-full min-w-0 cursor-grab active:cursor-grabbing"
                  onActivate={() => onOpen(t.id)}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    setCtx({ x: e.clientX, y: e.clientY, item: t });
                  }}
                  onDragStart={(e) => {
                    e.dataTransfer.setData(
                      DRAG_TYPE,
                      JSON.stringify({
                        id: t.id,
                        durationMins: t.timeEstimateMins ?? DEFAULT_BLOCK_MINS,
                        grabOffsetMins: 0,
                      }),
                    );
                    e.dataTransfer.effectAllowed = "move";
                  }}
                >
                  <div className="flex min-w-0 items-start gap-1">
                    <TaskCardTitle className="flex-1">
                      {one && <span className="text-warning">★ </span>}
                      {t.title}
                    </TaskCardTitle>
                    <button
                      type="button"
                      aria-label={one ? "Unset the One Thing" : "Make this the One Thing"}
                      title={
                        one
                          ? "Your One Thing today. Click to unset."
                          : "If only one thing gets done today… make it this."
                      }
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleOneThing(t.id);
                      }}
                      // The card takes Enter and Space too. A key on the star
                      // must not also open the task.
                      onKeyDown={(e) => e.stopPropagation()}
                      className={[
                        "tech-transition -mr-1 -mt-0.5 shrink-0 rounded p-0.5 focus-visible:ring-2 focus-visible:ring-ring",
                        one
                          ? "text-warning"
                          : "text-muted-foreground hover:text-warning reveal-on-hover",
                      ].join(" ")}
                    >
                      <Icon name="Star" className="h-3.5 w-3.5" fill={one ? "currentColor" : "none"} />
                    </button>
                  </div>
                  <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                    {/* Leveraged work gets the shared priority chip, because
                        the leverage meter above counts it and its block wears
                        the warning bar. Other levels get none here: "Urgent"
                        comes from the due day, which the due chip already
                        says, and two red marks for one fact is noise. */}
                    {t.leveraged && (
                      <PriorityChip chip={priorityChip(priorityCell(t, urgentWindowHours))} />
                    )}
                    <TaskMeta chips={chips} />
                  </div>
                </TaskCardShell>
              );
            })}
          </div>
        )}
      </div>
      {/* AI plan-my-day — the assistant timeboxes My tasks. */}
      {!embedded && (
      <div className="border-t border-border p-2">
        <button
          type="button"
          onClick={onPlan}
          title="Rebuild your day: reshuffle what's scheduled + fill from your list, around priority, energy + deadlines"
          className="tech-transition flex w-full items-center justify-center gap-1.5 rounded-md bg-primary/10 px-2 py-2 text-[11px] font-medium text-primary hover:bg-primary/20"
        >
          <Icon name="Sparkles" className="h-3.5 w-3.5" />
          Rebuild my day
        </button>
      </div>
      )}

      {/* card context menu */}
      {ctx && (
        <ContextMenu
          x={ctx.x}
          y={ctx.y}
          items={[
            {
              kind: "item",
              label: "Open task",
              icon: themedIcon("ExternalLink"),
              onSelect: () => onOpen(ctx.item.id),
            },
            {
              kind: "item",
              label: "Timebox → first free slot",
              icon: themedIcon("CalendarPlus"),
              onSelect: () => onTimebox(ctx.item),
            },
            { kind: "sep" },
            {
              kind: "item",
              label:
                ctx.item.id === oneThingId
                  ? "Unset One Thing"
                  : "Make it the One Thing",
              icon: themedIcon("Star"),
              checked: ctx.item.id === oneThingId,
              onSelect: () => onToggleOneThing(ctx.item.id),
            },
            { kind: "sep" },
            {
              kind: "item",
              label: "Schedule…",
              icon: themedIcon("CalendarClock"),
              onSelect: () => onReschedulePopup(ctx.item.id),
            },
            {
              kind: "item",
              // S6g, P0 — a board task leaves my lists, and says so.
              label: removal.canPurge(ctx.item) ? "Delete task…" : "Remove from my lists…",
              icon: themedIcon(removal.canPurge(ctx.item) ? "Trash2" : "UserX"),
              danger: true,
              onSelect: () => onDelete(ctx.item.id),
            },
          ]}
          onClose={() => setCtx(null)}
        />
      )}
    </Box>
  );
}
