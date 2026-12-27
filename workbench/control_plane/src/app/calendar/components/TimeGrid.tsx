"use client";

import Icon, { themedIcon } from "@/components/Icon";
import Button from "@/components/ui/Button";
import { ParentCrumb } from "@/components/TaskMeta";
import { useCallback, useRef, useState } from "react";
import {
  type EnergyWindow,
  type DayTemplate,
} from "@/app/tasks/lib/api";
import { MyTask } from "@/app/tasks/lib/types";
import { useRemoval } from "@/app/tasks/lib/useRemoval";
import {
  sameDay,
  blocksForDay,
  type Block,
} from "@/app/tasks/lib/scheduling";
import {
} from "@/app/tasks/lib/focusPrefs";
import {
  HOUR_PX,
  DOW,
  SNAP_MINS,
  blockLayout,
  DRAG_TYPE,
  elapsedPct,
  snap,
  minutesInto,
  fmtClockShort,
  fmtLeft,
  fmtRange,
  leftText,
  type RangeForm,
  deadlinesForDay,
  layoutBlocks,
  openConflicts,
  reservedWindowsForDay,
  type DragPayload,
  type OutcomeById,
} from "./shared";
import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import {
  MOVE_NOTE,
  REMINDER_DRAG_TYPE,
  clockText,
  dropTime,
  nudgeTime,
  pinGlyphTone,
  pinNeedsCompact,
  pinSegments,
  pinTone,
  pinTop,
  remindersOnDay,
  type BlockBox,
  type CalReminder,
  type ZonedTime,
} from "../lib/reminders";
import { STRIP_SHARE_DAY, STRIP_SHARE_WEEK, allDayRow, laneSegments, entryLabel, segmentsForDay, splitByTasks, taskInset, type ExternalView } from "../lib/externalEntries";
import { ExternalAllDayRow } from "./ExternalAllDayRow";
import { MeetingActions } from "./MeetingActions";
import { MEETING_DRAG_TYPE, canChange } from "../lib/meetingChange";
import { externalLook } from "./externalLook";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { categoricalAccent } from "@/lib/categorical";


// ── the card ─────────────────────────────────────────────────────────────────
// A block is a task, so it is drawn as the boards draw a task card
// (`TaskCardShell`): a neutral raised surface, a hairline and a soft lift.
// A state has ONE carrier of colour, the bar on the left edge. It never
// tints the card or its border (owner, 2026-11-03: the tinted cards did not
// fit the rest of Metorite). The "Now" and "Overlaps" marks are words in a
// status colour, as a board card's chips are, not filled pills.
//
// The surfaces are opaque: no hour line and no now line shows through a
// card. Text on a card is `META` (below) or `text-foreground`, and both clear
// 4.5 : 1 on each surface, in light and dark (DESIGN_SYSTEM.md §7).
// `text-muted-foreground` does not: it falls under 4.5 on the done surface.
type CardTone = {
  bar: string;
  /** The bar of the current block, before "now" fills it. */
  track: string;
  /** The faint layer over the elapsed part of the current block. */
  elapsed: string;
};
const CARD_TONE: Record<
  "base" | "leveraged" | "one" | "conflict" | "done",
  CardTone
> = {
  base: { bar: "bg-primary", track: "bg-primary/35", elapsed: "bg-primary/[0.06]" },
  leveraged: { bar: "bg-warning", track: "bg-warning/35", elapsed: "bg-warning/[0.06]" },
  one: { bar: "bg-warning", track: "bg-warning/35", elapsed: "bg-warning/[0.06]" },
  conflict: {
    bar: "bg-destructive",
    track: "bg-destructive/35",
    elapsed: "bg-destructive/[0.06]",
  },
  done: { bar: "bg-success", track: "bg-success/35", elapsed: "bg-success/[0.06]" },
};
/** The surface by time. Ahead: raised. Now: raised a step more. Past: flat.
 *  Done: sunk into the grid, because it is context, not work.
 *
 *  The grid sits on `--card`, so a card in `bg-card` would not lift in dark.
 *  `RAISED` goes half a step toward `--popover`: a lighter grey in dark,
 *  white in light. `SUNK` mixes into `--background`: the grid's own grey in
 *  dark, a pale grey in light. Both are opaque. */
const RAISED = "bg-[color-mix(in_srgb,var(--popover)_50%,var(--card))]";
const SUNK = "bg-[color-mix(in_srgb,var(--muted-foreground)_8%,var(--background))]";
const CARD_SURFACE = {
  rest: `border-border ${RAISED} shadow-sm hover:border-primary/40`,
  now: `border-primary/30 ${RAISED} shadow-md`,
  past: `border-border ${RAISED} hover:border-primary/40`,
  done: `border-transparent ${SUNK} hover:border-border`,
} as const;
/** Secondary text on a card: `--muted-foreground` pulled 30% toward the
 *  foreground, so it reads at 4.5 : 1 or more on each tint. */
const META = "text-[color-mix(in_srgb,var(--muted-foreground),var(--foreground)_30%)]";

// ── Day / Week hour grid ─────────────────────────────────────────────────────
export function TimeGrid({
  days,
  items,
  now,
  dayStart,
  dayEnd,
  workStart,
  workEnd,
  energyWindows,
  lunchStartHour,
  lunchEndHour,
  dayTemplates,
  oneThingId,
  outcomeById,
  onToggleOneThing,
  onFocusMode,
  onOpen,
  onUnschedule,
  onComplete,
  reschedule,
  onPickSlot,
  onSetFlexible,
  onReschedulePopup,
  onMoveToFree,
  onDelete,
  reminders = [],
  reminderZone = "UTC",
  onOpenReminder,
  onMoveReminder,
  onPickReminderMove,
  onResolveReminder,
  externals = [],
  onOpenExternal,
  onMeetingCopy,
  onMeetingRetry,
  onMoveMeeting,
  reserveAllDay = false,
}: {
  days: Date[];
  items: MyTask[];
  now: Date;
  /** Grid extent — always the full day (0…24), Google-Calendar style. */
  dayStart: number;
  dayEnd: number;
  /** The user's working window — not a wall, just a soft zone: the off-hours
   *  outside it are shaded, and it's the default the AI planner / auto-place
   *  fills. You can still drag / tap / resize anywhere in the 24h grid. */
  workStart: number;
  workEnd: number;
  energyWindows: EnergyWindow[];
  /** Protected lunch + recurring windows — drawn as labeled bands so reserved
   *  time (lunch, hobbies, themed focus) is visible and clearly not filled. */
  lunchStartHour?: number | null;
  lunchEndHour?: number | null;
  dayTemplates?: DayTemplate[];
  /** today's ★ One Thing (gold, protected-feeling) — null when unset. */
  oneThingId: string | null;
  outcomeById: OutcomeById;
  onToggleOneThing: (id: string) => void;
  /** enter the full-screen Focus room for a block. */
  onFocusMode: (item: MyTask) => void;
  onOpen: (id: string) => void;
  onUnschedule: (item: MyTask) => void;
  onComplete: (item: MyTask) => void;
  reschedule: (id: string, start: Date, end: Date, label?: string) => void;
  /** Tap an empty grid slot → schedule a task at that snapped time. */
  onPickSlot: (day: Date, at: Date) => void;
  /** Pin (false) / unpin (true) a block so the auto-mover skips / includes it. */
  onSetFlexible: (item: MyTask, flexible: boolean) => void;
  /** "Reschedule…" → the global Schedule popup (date/time picker + Unschedule). */
  onReschedulePopup: (id: string) => void;
  /** "Move to next free slot" — re-timebox into today's first opening (the
   *  one-gesture fix for an overdue block). */
  onMoveToFree: (item: MyTask) => void;
  /** "Delete task…" → the store's confirm-first delete flow. */
  onDelete: (id: string) => void;
  /** The open reminders (WS-66 RM-5). Each draws as a line with no height. It
   *  takes no lane and no capacity, and it never joins `blocksForDay`. */
  reminders?: CalReminder[];
  /** The zone whose wall clock places a pin. */
  reminderZone?: string;
  /** A tap on a pin opens the chat of the reminder (RM-4). */
  onOpenReminder?: (id: string) => void;
  /** A drop or an Alt+Arrow moves a reminder to a named time. */
  onMoveReminder?: (id: string, to: ZonedTime) => void;
  /** "Move to…" opens the date and time form. */
  onPickReminderMove?: (id: string) => void;
  onResolveReminder?: (id: string, action: "done" | "drop") => void;
  /** Google and Outlook events (CE-5a). Read only: no handle, no lane of a task. */
  externals?: ExternalView[];
  onOpenExternal?: (id: string) => void;
  /** Copy the call link of a meeting (MEET-2). */
  onMeetingCopy?: (url: string) => void;
  /** Try the send of a failed meeting again (MEET-2). */
  onMeetingRetry?: (id: string) => void;
  /** MEET-3: a drop moved a sent meeting. The parent asks the confirm before anything goes. */
  onMoveMeeting?: (id: string, to: ZonedTime) => void;
  /** Flag on: keep the all-day row's height, so the body does not jump on a load. */
  reserveAllDay?: boolean;
}) {
  const allDay = allDayRow(externals, days);
  const hasAllDay = allDay.bars.length > 0 || allDay.more.some(Boolean) || reserveAllDay;
  const hours = Array.from({ length: dayEnd - dayStart }, (_, i) => dayStart + i);
  const gridHeight = hours.length * HOUR_PX;
  // Where the time pill sits in the gutter: day view, today, inside the grid.
  const pillRaw = ((minutesInto(now) - dayStart * 60) / 60) * HOUR_PX;
  const pillTop =
    days.length === 1 && sameDay(days[0], now) && pillRaw >= 0 && pillRaw <= gridHeight
      ? pillRaw
      : null;
  // Live resize (transient end while dragging the handle) + drop-target column.
  const removal = useRemoval();
  const [resizing, setResizing] = useState<{ id: string; endMs: number } | null>(null);
  const resizingRef = useRef(false); // suppress the native block-drag while resizing
  const [dragOverKey, setDragOverKey] = useState<string | null>(null);
  // Block context menu — right-click on desktop, LONG-PRESS on touch (the
  // hover micro-buttons don't exist on a phone, so this menu IS the mobile
  // path to unschedule / pin / star / focus / reschedule / delete).
  const [ctx, setCtx] = useState<{
    x: number;
    y: number;
    item: MyTask;
    day: Date;
    /** Opened from the keyboard: the menu takes the focus, and gives it back. */
    kbd?: boolean;
    /** The ⋯ button that opened it. */
    button?: HTMLElement;
  } | null>(null);
  // The width of a day column, so a card knows its real width in px.
  const [colW, setColW] = useState(0);
  const colObs = useRef<ResizeObserver | null>(null);
  const measureCol = useCallback((el: HTMLDivElement | null) => {
    colObs.current?.disconnect();
    colObs.current = null;
    if (!el) return;
    setColW(Math.round(el.getBoundingClientRect().width));
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      setColW(Math.round(entries[0].contentRect.width));
    });
    ro.observe(el);
    colObs.current = ro;
  }, []);
  const [rctx, setRctx] = useState<{ x: number; y: number; row: CalReminder } | null>(null);
  const lpTimer = useRef<number | null>(null);
  const lpFired = useRef(false);
  const startLongPress = (e: React.PointerEvent, item: MyTask, day: Date) => {
    if (e.pointerType === "mouse") return; // mouse has real right-click
    const { clientX, clientY } = e;
    lpFired.current = false;
    lpTimer.current = window.setTimeout(() => {
      lpFired.current = true;
      setCtx({ x: clientX, y: clientY, item, day });
    }, 450);
  };
  const cancelLongPress = () => {
    if (lpTimer.current != null) {
      clearTimeout(lpTimer.current);
      lpTimer.current = null;
    }
  };

  // Drop a dragged task/block onto `day` at the cursor's Y → snapped start+end.
  const handleDrop = (e: React.DragEvent, day: Date) => {
    e.preventDefault();
    setDragOverKey(null);
    // A reminder pin has its own drag type. It moves a reminder and never
    // reaches the task `reschedule` below.
    const pin = e.dataTransfer.getData(REMINDER_DRAG_TYPE);
    if (pin) {
      dropReminder(e, day, pin);
      return;
    }
    // MEET-3: a sent meeting has its own drag type too. It never reaches `reschedule`.
    const meet = e.dataTransfer.getData(MEETING_DRAG_TYPE);
    if (meet) {
      dropMeeting(e, day, meet);
      return;
    }
    const raw = e.dataTransfer.getData(DRAG_TYPE);
    if (!raw) return;
    let p: DragPayload;
    try {
      p = JSON.parse(raw) as DragPayload;
    } catch {
      return;
    }
    const rect = e.currentTarget.getBoundingClientRect();
    const windowMins = (dayEnd - dayStart) * 60;
    let mins = snap(((e.clientY - rect.top) / HOUR_PX) * 60 - p.grabOffsetMins);
    mins = Math.max(0, Math.min(mins, windowMins - p.durationMins));
    const start = new Date(day);
    start.setHours(dayStart, 0, 0, 0);
    start.setMinutes(start.getMinutes() + mins);
    // Honest undo label: a rail card lands as "Scheduled", an existing block
    // as "Moved block".
    const wasScheduled = !!items.find((i) => i.id === p.id)?.scheduledStart;
    reschedule(
      p.id,
      start,
      new Date(start.getTime() + p.durationMins * 60000),
      wasScheduled ? "Moved block" : "Scheduled",
    );
  };

  const dropReminder = (e: React.DragEvent, day: Date, raw: string) => {
    let p: { id: string; grabOffsetMins: number };
    try {
      p = JSON.parse(raw) as { id: string; grabOffsetMins: number };
    } catch {
      return;
    }
    const rect = e.currentTarget.getBoundingClientRect();
    const mins =
      dayStart * 60 + snap(((e.clientY - rect.top) / HOUR_PX) * 60 - p.grabOffsetMins);
    const to = dropTime(day, mins, reminderZone);
    if (to) onMoveReminder?.(p.id, to);
  };

  const dropMeeting = (e: React.DragEvent, day: Date, raw: string) => {
    let p: { id: string; grabOffsetMins: number };
    try {
      p = JSON.parse(raw) as { id: string; grabOffsetMins: number };
    } catch {
      return;
    }
    const rect = e.currentTarget.getBoundingClientRect();
    const mins = dayStart * 60 + snap(((e.clientY - rect.top) / HOUR_PX) * 60 - p.grabOffsetMins);
    const to = dropTime(day, mins, reminderZone);
    if (to) onMoveMeeting?.(p.id, to);
  };

  const onMeetingDragStart = (e: React.DragEvent, id: string) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const grabOffsetMins = ((e.clientY - rect.top) / HOUR_PX) * 60;
    e.dataTransfer.setData(MEETING_DRAG_TYPE, JSON.stringify({ id, grabOffsetMins }));
    e.dataTransfer.effectAllowed = "move";
  };

  const onPinDragStart = (e: React.DragEvent, row: CalReminder) => {
    const rect = e.currentTarget.getBoundingClientRect();
    // The line sits at the middle of the button.
    const grabOffsetMins = ((e.clientY - (rect.top + rect.height / 2)) / HOUR_PX) * 60;
    e.dataTransfer.setData(REMINDER_DRAG_TYPE, JSON.stringify({ id: row.id, grabOffsetMins }));
    e.dataTransfer.effectAllowed = "move";
  };

  const onPinKeyDown = (e: React.KeyboardEvent, row: CalReminder) => {
    if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    e.stopPropagation();
    const to = nudgeTime(row, e.key === "ArrowDown" ? 1 : -1, reminderZone);
    if (to) onMoveReminder?.(row.id, to);
  };

  const onBlockDragStart = (e: React.DragEvent, b: Block) => {
    if (resizingRef.current) {
      e.preventDefault(); // grabbing the resize handle, not moving the block
      return;
    }
    const rect = e.currentTarget.getBoundingClientRect();
    const grabOffsetMins = ((e.clientY - rect.top) / HOUR_PX) * 60;
    const durationMins = (b.end.getTime() - b.start.getTime()) / 60000;
    e.dataTransfer.setData(
      DRAG_TYPE,
      JSON.stringify({ id: b.item.id, durationMins, grabOffsetMins }),
    );
    e.dataTransfer.effectAllowed = "move";
  };

  // Resize via pointer events (native DnD is poor for edge-drag). Window
  // listeners track the drag; commit on pointer-up.
  const startResize = (e: React.PointerEvent, b: Block) => {
    e.stopPropagation();
    e.preventDefault();
    resizingRef.current = true;
    const startY = e.clientY;
    const startMs = b.start.getTime();
    const originEndMs = b.end.getTime();
    const dayEndAt = new Date(b.start);
    dayEndAt.setHours(dayEnd, 0, 0, 0);
    const clampEnd = (clientY: number) => {
      const dyMins = ((clientY - startY) / HOUR_PX) * 60;
      const endMs = originEndMs + snap(dyMins) * 60000;
      return Math.max(
        startMs + SNAP_MINS * 60000,
        Math.min(endMs, dayEndAt.getTime()),
      );
    };
    const onMove = (ev: PointerEvent) =>
      setResizing({ id: b.item.id, endMs: clampEnd(ev.clientY) });
    const onUp = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      reschedule(
        b.item.id,
        new Date(startMs),
        new Date(clampEnd(ev.clientY)),
        "Resized block",
      );
      setResizing(null);
      // Release AFTER the trailing click event, so finishing a resize doesn't
      // also open the task card (the block's click handler checks this ref).
      window.setTimeout(() => {
        resizingRef.current = false;
      }, 0);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  return (
    <>
    {/* `isolate`: the whole grid is one stacking context. Its sticky header is
        z-10, the same layer as the app top bar. Without this, the header and the
        all-day row paint over the Calendar settings panel, which hangs from the
        bar. The context menus stay OUTSIDE it, so their z-80 beats the rail
        and the top bar. */}
    <div className="isolate min-w-fit">
      {/* Column headers (week). The grid body below is its own stacking
          context (`relative z-0`), so no pin, now line or block in it can
          draw over this header when the grid scrolls under it. */}
      {(days.length > 1 || hasAllDay) && (
        <div className="sticky top-0 z-10 bg-background">
      {days.length > 1 && (
        <div className="flex border-b border-border">
          <div className="w-14 shrink-0" />
          {days.map((d) => {
            const today = sameDay(d, now);
            return (
              <div
                key={d.toISOString()}
                {...(DESIGN_REFRESH ? { "data-rf-cal-day": today ? "today" : "" } : {})}
                style={{ minWidth: 96 }}
                className="flex-1 border-l border-border px-2 py-1.5 text-center"
              >
                <div className="text-[10px] font-medium uppercase text-muted-foreground">
                  {DOW[(d.getDay() + 6) % 7]}
                </div>
                <div
                  className={[
                    "text-sm font-semibold",
                    today ? "text-primary" : "text-foreground",
                  ].join(" ")}
                >
                  {d.getDate()}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {hasAllDay && <ExternalAllDayRow days={days} externals={externals} onOpen={(id) => onOpenExternal?.(id)} />}
        </div>
      )}

      {/* `relative z-0`: one stacking context for the whole body. The z-20 of
          a pin stays inside it, under the sticky week header (z-10) above.
          The now line and the cards have no z-index, so they stay there too. */}
      <div className="relative z-0 flex">
        {/* Hour gutter — each row is EXACTLY HOUR_PX so the labels stay in
            lockstep with the day-column hour lines and the now-line (a per-row
            negative margin here used to compound, drifting the labels ~3h up by
            late evening). The label is centred on the hour line at the row top. */}
        <div className="relative w-14 shrink-0" {...(DESIGN_REFRESH ? { "data-rf-cal-hours": "" } : {})}>
          {hours.map((h) => (
            <div
              key={h}
              style={{ height: HOUR_PX }}
              className="relative pr-2 text-right text-[10px] text-muted-foreground"
            >
              {/* the pill below hides the label it would sit on */}
              {!(
                pillTop != null && Math.abs(pillTop - (h - dayStart) * HOUR_PX) < 14
              ) && (
                <span className="absolute right-2 top-0 -translate-y-1/2">
                  {h % 12 === 0 ? 12 : h % 12}
                  {h < 12 ? "am" : "pm"}
                </span>
              )}
            </div>
          ))}
          {/* The live time (day view), in the gutter and level with the now
              line, so it never covers a card. */}
          {pillTop != null && (
            <span
              className="pointer-events-none absolute right-0.5 -translate-y-1/2 whitespace-nowrap rounded bg-primary px-1 text-[11px] font-semibold leading-4 tabular-nums text-primary-foreground shadow-sm"
              style={{ top: pillTop }}
            >
              {fmtClockShort(now)}
            </span>
          )}
        </div>

        {/* Day columns */}
        {days.map((day, di) => {
          const blocks = blocksForDay(items, day);
          const deadlines = deadlinesForDay(items, day);
          const today = sameDay(day, now);
          const pins = remindersOnDay(reminders, day, reminderZone);
          // The task blocks of this column as spans of minutes. A pin whose
          // label would sit on one draws compact (`pinNeedsCompact`). The
          // block height is at least 20 px, as drawn below.
          const spans = blocks.map((b) => {
            const start = minutesInto(b.start);
            const mins = (b.end.getTime() - b.start.getTime()) / 60000;
            return { start, end: start + Math.max(mins, (20 / HOUR_PX) * 60) };
          });
          // The blocks in their lanes, drawn below. A pin line stops at the
          // edge of each lane a block holds at its height (`pinSegments`).
          const laid = layoutBlocks(blocks);
          const clashes = openConflicts(blocks, now);
          const boxes: BlockBox[] = laid.map(({ block: b, lane, lanes }) => {
            const end = resizing?.id === b.item.id ? new Date(resizing.endMs) : b.end;
            const mins = (end.getTime() - b.start.getTime()) / 60000;
            return {
              top: Math.max(0, ((minutesInto(b.start) - dayStart * 60) / 60) * HOUR_PX),
              height: Math.max(20, (mins / 60) * HOUR_PX - 2),
              lane,
              lanes,
            };
          });
          const dayKey = day.toISOString();
          // An event that shares time with a task takes a strip on the right.
          // The task cards give up the same share, so no text is under it.
          const stripShare = days.length > 1 ? STRIP_SHARE_WEEK : STRIP_SHARE_DAY;
          const { clear: clearExt, beside: besideExt } = splitByTasks(
            segmentsForDay(externals, day, reminderZone),
            spans,
          );
          const nowTop =
            ((minutesInto(now) - dayStart * 60) / 60) * HOUR_PX;
          return (
            <div
              key={dayKey}
              ref={di === 0 ? measureCol : undefined}
              {...(DESIGN_REFRESH ? { "data-rf-cal-col": "" } : {})}
              onDragOver={(e) => {
                e.preventDefault();
                e.dataTransfer.dropEffect = "move";
                if (dragOverKey !== dayKey) setDragOverKey(dayKey);
              }}
              onDragLeave={(e) => {
                if (e.currentTarget === e.target) setDragOverKey(null);
              }}
              onDrop={(e) => handleDrop(e, day)}
              onClick={(e) => {
                // Empty-slot tap → schedule-here sheet. Blocks and deadline
                // markers stopPropagation, so this only fires on bare grid.
                const rect = e.currentTarget.getBoundingClientRect();
                const rawMins = ((e.clientY - rect.top) / HOUR_PX) * 60;
                const at = new Date(day);
                at.setHours(dayStart, 0, 0, 0);
                at.setMinutes(at.getMinutes() + Math.max(0, snap(rawMins)));
                onPickSlot(day, at);
              }}
              className={[
                "relative flex-1 cursor-pointer border-l border-border",
                dragOverKey === dayKey ? "bg-primary/5" : "",
              ].join(" ")}
              // Week view on a phone: 7 columns keep a readable minimum width
              // and the grid scrolls horizontally instead of crushing blocks.
              style={{
                height: gridHeight,
                minWidth: days.length > 1 ? 96 : undefined,
              }}
            >
              {/* hour lines */}
              {hours.map((h) => (
                <div
                  key={h}
                  {...(DESIGN_REFRESH ? { "data-rf-cal-hour": "" } : {})}
                  style={{ height: HOUR_PX }}
                  className="border-b border-border/60"
                />
              ))}

              {/* off-hours shade — the hours OUTSIDE your working window read
                  dimmer so the day has a natural shape (Google-Calendar style),
                  but they're still live: tap / drag / resize a block into the
                  early morning or late night whenever you want to. */}
              {workStart > dayStart && (
                <div
                  aria-hidden
                  className="pointer-events-none absolute inset-x-0 top-0 bg-muted/25"
                  style={{ height: (workStart - dayStart) * HOUR_PX }}
                />
              )}
              {workEnd < dayEnd && (
                <div
                  aria-hidden
                  className="pointer-events-none absolute inset-x-0 bg-muted/25"
                  style={{
                    top: (workEnd - dayStart) * HOUR_PX,
                    height: (dayEnd - workEnd) * HOUR_PX,
                  }}
                />
              )}

              {/* energy windows — peak/trough tint the planner places work into */}
              {energyWindows.map((w, wi) => {
                const bandTop = (w.start_hour - dayStart) * HOUR_PX;
                const bandH = (w.end_hour - w.start_hour) * HOUR_PX;
                if (bandH <= 0) return null;
                const tone =
                  w.energy === "high"
                    ? "bg-success/10"
                    : w.energy === "low"
                      ? "bg-muted/40"
                      : "bg-warning/10";
                return (
                  <div
                    key={`ew-${wi}`}
                    title={`${w.energy} energy ${w.start_hour}:00–${w.end_hour}:00`}
                    className={`pointer-events-none absolute inset-x-0 ${tone}`}
                    style={{ top: Math.max(0, bandTop), height: bandH }}
                  />
                );
              })}

              {/* reserved windows — protected lunch + recurring Block/Focus
                  windows, drawn as labeled bands so the user SEES the time the
                  planner won't fill (block) or reserves for a theme (focus).
                  Non-blocking: you can still tap to schedule here manually. */}
              {reservedWindowsForDay(
                day,
                lunchStartHour,
                lunchEndHour,
                dayTemplates,
              ).map((b, bi) => {
                const top = (b.startHour - dayStart) * HOUR_PX;
                const h = (b.endHour - b.startHour) * HOUR_PX;
                if (h <= 0) return null;
                const isBlock = b.kind === "block";
                return (
                  <div
                    key={`rb-${bi}`}
                    aria-hidden
                    title={
                      isBlock
                        ? `${b.label} — protected time, the planner keeps this free of tasks`
                        : `${b.label} — reserved for this kind of work`
                    }
                    className={[
                      "pointer-events-none absolute inset-x-0 overflow-hidden border-y",
                      isBlock
                        ? "border-muted-foreground/20 bg-muted/50"
                        : "border-primary/20 bg-primary/[0.06]",
                    ].join(" ")}
                    style={{
                      top: Math.max(0, top),
                      height: h,
                      ...(isBlock
                        ? {
                            backgroundImage:
                              "repeating-linear-gradient(45deg, transparent, transparent 5px, rgba(128,128,128,0.10) 5px, rgba(128,128,128,0.10) 10px)",
                          }
                        : {}),
                    }}
                  >
                    <span
                      className={[
                        "absolute left-1 top-0.5 rounded px-1 text-[9px] font-medium",
                        isBlock
                          ? "bg-muted text-muted-foreground"
                          : "bg-primary/15 text-primary",
                      ].join(" ")}
                    >
                      {isBlock ? "🔒 " : "◆ "}
                      {b.label}
                    </span>
                  </div>
                );
              })}

              {/* deadline markers (all-day, pinned top) */}
              {deadlines.length > 0 && (
                <div className="absolute inset-x-1 top-0 flex flex-col gap-0.5">
                  {deadlines.map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onOpen(d.id);
                      }}
                      title={`Due today: ${d.title}`}
                      className="tech-transition truncate rounded border border-destructive/40 bg-destructive/10 px-1.5 py-0.5 text-left text-[10px] font-medium text-destructive hover:bg-destructive/20"
                    >
                      ⚑ {d.title}
                    </button>
                  ))}
                </div>
              )}

              {/* now line. It has no z-index and it comes before the cards, so
                  every card draws over it: the line never strikes through a
                  title. The time pill is in the gutter. The current card shows
                  the elapsed part as a layer that ends at this line. */}
              {today && nowTop >= 0 && nowTop <= gridHeight && (
                <div
                  className="pointer-events-none absolute inset-x-0 border-t-2 border-primary"
                  style={{ top: nowTop }}
                >
                  <span className="absolute -left-1 -top-1 h-2 w-2 rounded-full bg-primary motion-safe:animate-pulse" />
                </div>
              )}

              {/* external events (CE-5a) — hatched, read only, no handle. They
                  take lanes among themselves and never join `blocksForDay`.
                  They come before the task cards in the DOM, so a card draws
                  over one. A click opens the sheet and stops here, so it does
                  not open the schedule-here sheet. */}
              {(() => {
                // A task at the same time would cover an event, so an event that
                // shares time with a task takes a strip on the right edge, above
                // the cards (z-10, under the pins). The rest keep the column.
                const clear = clearExt;
                const beside = besideExt;
                const draw = (laid: ReturnType<typeof laneSegments>, strip: boolean) =>
                  laid.map(({ seg, lane, lanes }) => {
                    const top = ((seg.startMin - dayStart * 60) / 60) * HOUR_PX;
                    const height = Math.max(20, ((seg.endMin - seg.startMin) / 60) * HOUR_PX - 2);
                    if (top + height < 0 || top > gridHeight) return null;
                    const x = seg.entry;
                    const span = strip ? stripShare * 100 : 100;
                    const from = strip ? 100 - span : 0;
                    // MEET-2: a meeting that Metorite sends. The block holds the title as a
                    // button and, under it, the send state with Join, Copy link or Try again.
                    if (x.meeting) {
                      // MEET-3: a sent meeting moves by drag, after the confirm of the parent.
                      const movable = !!onMoveMeeting && canChange(x);
                      return (
                        <div
                          key={`ex-${x.id}-${seg.startMin}`}
                          data-external-strip={strip ? "" : undefined}
                          data-meeting-state={x.meeting.state}
                          draggable={movable || undefined}
                          onDragStart={movable ? (e) => onMeetingDragStart(e, x.id) : undefined}
                          className={`absolute flex flex-col overflow-hidden rounded-md px-1.5 py-0.5 text-[11px] leading-tight ${strip ? "z-10" : ""} ${externalLook(x)}`}
                          style={{
                            top: Math.max(0, top) + 1,
                            height,
                            left: `calc(${from + (lane / lanes) * span}% + 2px)`,
                            width: `calc(${span / lanes}% - 4px)`,
                          }}
                        >
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onOpenExternal?.(x.id);
                            }}
                            title={x.title}
                            aria-label={entryLabel(x)}
                            className="min-w-0 rounded text-left focus-visible:ring-2 focus-visible:ring-ring"
                          >
                            <span className="line-clamp-2 break-words font-medium">{x.title}</span>
                          </button>
                          {height >= 40 && (
                            <MeetingActions
                              view={x}
                              compact
                              onCopy={(url) => onMeetingCopy?.(url)}
                              onRetry={(id) => onMeetingRetry?.(id)}
                            />
                          )}
                        </div>
                      );
                    }
                    return (
                      <button
                        key={`ex-${x.id}-${seg.startMin}`}
                        type="button"
                        data-external-strip={strip ? "" : undefined}
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenExternal?.(x.id);
                        }}
                        title={x.title}
                        aria-label={entryLabel(x)}
                        className={`absolute overflow-hidden rounded-md px-1.5 py-0.5 text-left text-[11px] leading-tight focus-visible:ring-2 focus-visible:ring-ring ${strip ? "z-10" : ""} ${externalLook(x)}`}
                        style={{
                          top: Math.max(0, top) + 1,
                          height,
                          left: `calc(${from + (lane / lanes) * span}% + 2px)`,
                          width: `calc(${span / lanes}% - 4px)`,
                        }}
                      >
                        {x.calendar && !x.declined && !x.cancelled && (
                          <span aria-hidden data-calendar-colour="" className={`absolute inset-y-0 left-0 w-[3px] ${categoricalAccent(x.calendar).dot}`} />
                        )}
                        <span className="line-clamp-2 break-words font-medium">{x.title}</span>
                      </button>
                    );
                  });
                return (
                  <>
                    {draw(laneSegments(clear), false)}
                    {draw(laneSegments(beside), true)}
                  </>
                );
              })()}

              {/* reminder pins (WS-66 RM-5) — a line with no height at the
                  minute of the reminder. Not a block: no lane, no capacity.
                  The line is pointer-events-none. The button is the handle.
                  The line stops at the edge of a block, so it never strikes
                  through the block's title (`pinSegments`). */}
              {pins.map(({ row, minutes }) => {
                const top = pinTop(minutes, dayStart, HOUR_PX);
                if (top < 0 || top > gridHeight) return null;
                const clock = clockText(row.fireMs, reminderZone);
                const compact = pinNeedsCompact(minutes, spans, HOUR_PX);
                return (
                  <div
                    key={`rm-${row.id}`}
                    className="pointer-events-none absolute inset-x-0 z-20"
                    style={{ top }}
                  >
                    {pinSegments(top, boxes).map((s) => (
                      <div
                        key={s.from}
                        aria-hidden
                        className={`absolute top-0 border-t-2 ${pinTone(row.state)}`}
                        style={{ left: `${s.from * 100}%`, width: `${(s.to - s.from) * 100}%` }}
                      />
                    ))}
                    <button
                      type="button"
                      draggable
                      onDragStart={(e) => onPinDragStart(e, row)}
                      onClick={(e) => {
                        e.stopPropagation();
                        onOpenReminder?.(row.id);
                      }}
                      onKeyDown={(e) => onPinKeyDown(e, row)}
                      onContextMenu={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        setRctx({ x: e.clientX, y: e.clientY, row });
                      }}
                      aria-label={`Reminder, ${clock}: ${row.title}`}
                      aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown"
                      title={`${clock} · ${row.title}. Drag to move it, or press Alt+Arrow. ${MOVE_NOTE}`}
                      className={[
                        compact
                          ? // Over a block: a small bell on the left edge of
                            // the column, half out in the gutter. It has no
                            // text, so it covers no block title.
                            "-left-2 -top-2 h-4 w-4 justify-center rounded-full"
                          : "left-0 -top-2.5 max-w-full gap-0.5 rounded-sm px-1 text-[10px] leading-4",
                        // A finger needs 24 px. On a touch screen an empty
                        // layer grows the target to 24 px, and the look stays.
                        "pointer-coarse:before:absolute pointer-coarse:before:-inset-1",
                        `pointer-events-auto absolute inline-flex cursor-grab items-center bg-background focus-visible:ring-2 focus-visible:ring-ring active:cursor-grabbing ${pinGlyphTone(row.state)}`,
                      ].join(" ")}
                    >
                      <Icon name="Bell" className="h-3 w-3 shrink-0" />
                      {!compact && <span className="shrink-0 tabular-nums">{clock}</span>}
                      {!compact && days.length === 1 && (
                        <span data-ux="member" className="min-w-0 truncate text-foreground">{row.title}</span>
                      )}
                    </button>
                  </div>
                );
              })}

              {/* scheduled blocks — overlaps split into side-by-side lanes.
                  One card anatomy: a 3 px accent bar carries the state colour,
                  the surface is opaque (so no hour line and no now line shows
                  through), and each state sets its own bar and tint without
                  stacking (task 1124). What a card draws follows its REAL
                  width (`blockLayout`), not the view. */}
              {laid.map(({ block: b, lane, lanes }) => {
                const end =
                  resizing?.id === b.item.id ? new Date(resizing.endMs) : b.end;
                const top =
                  ((minutesInto(b.start) - dayStart * 60) / 60) * HOUR_PX;
                const mins = (end.getTime() - b.start.getTime()) / 60000;
                const height = Math.max(20, (mins / 60) * HOUR_PX - 2);
                // Any overlap splits the lanes. Only a clash of two open
                // blocks, still ahead, is marked (`openConflicts`).
                const conflict = lanes > 1 && clashes.has(b.item.id);
                const isDone = b.item.disposition === "DONE";
                // The block that contains "now" — the one you should be in.
                const isNow =
                  !isDone &&
                  b.start.getTime() <= now.getTime() &&
                  b.end.getTime() > now.getTime();
                // Past and not done: muted, so the eye goes to now and next.
                const isPast = !isDone && b.end.getTime() <= now.getTime();
                // Fixed (meeting) block — roll-over/replan leave it put.
                const isFixed = b.item.flexible === false;
                // ★ One Thing: the warning bar and tint. Leveraged work
                // (80/20) takes the warning bar and keeps the default tint.
                const isOneThing = b.item.id === oneThingId && !isDone;
                const isLeveraged =
                  !isDone && !conflict && (b.item.leveraged || isOneThing);
                const outcome = b.item.projectId
                  ? outcomeById.get(b.item.projectId)
                  : undefined;
                // Planned-vs-actual: for a completed, timed block, how far off
                // the plan the real work-time was (the estimate-accuracy signal).
                const plannedMins = Math.round(
                  (b.end.getTime() - b.start.getTime()) / 60000,
                );
                const actualMins =
                  isDone && b.item.actualStart && b.item.actualEnd
                    ? Math.max(
                        1,
                        Math.round(
                          (new Date(b.item.actualEnd).getTime() -
                            new Date(b.item.actualStart).getTime()) /
                            60000,
                        ),
                      )
                    : null;
                const inset = taskInset(
                  besideExt,
                  { start: minutesInto(b.start), end: minutesInto(b.start) + Math.max(mins, (20 / HOUR_PX) * 60) },
                  stripShare,
                );
                const leftPct = (lane / lanes) * 100 * (1 - inset);
                const widthPct = (100 / lanes) * (1 - inset);
                // The card's width in px: the column, split by its lanes.
                const cardW = (colW || 600) * (widthPct / 100) - 4;
                const layout = blockLayout(mins, cardW, Boolean(b.item.parent), {
                  isNow,
                  overlaps: conflict,
                  hasActual: actualMins != null,
                  isFixed,
                });
                const one = layout.rows === "one";
                const cardTop = Math.max(0, top) + 1;
                // The elapsed part of the current block: a faint layer from
                // the card's top down to "now", and the fill of the accent bar.
                const elapsed = isNow ? elapsedPct(b.start, end, now) : 0;
                const tone = isDone
                  ? CARD_TONE.done
                  : conflict
                    ? CARD_TONE.conflict
                    : isOneThing
                      ? CARD_TONE.one
                      : isLeveraged
                        ? CARD_TONE.leveraged
                        : CARD_TONE.base;
                const surface = isDone
                  ? CARD_SURFACE.done
                  : isPast
                    ? CARD_SURFACE.past
                    : isNow
                      ? CARD_SURFACE.now
                      : CARD_SURFACE.rest;
                const planned = fmtLeft(Math.max(1, Math.round(mins)));
                // A one-row card is 21 px tall, so its toolbar buttons are small.
                const btnCls = `tech-transition relative rounded ${one ? "p-px" : "p-0.5"} focus-visible:ring-2 focus-visible:ring-ring pointer-coarse:before:absolute pointer-coarse:before:-inset-1`;
                const titleCls = [
                  "min-w-0 flex-1 text-left text-xs font-medium",
                  layout.wrapTitle ? "line-clamp-2" : "truncate",
                  isDone || isPast ? `${META} ${isDone ? "line-through" : ""}` : "text-foreground",
                ].join(" ");
                // A range shows whole or not at all (`blockLayout` picks the form).
                const rangeText = (form: RangeForm) =>
                  form === "full"
                    ? fmtRange(b.start, end)
                    : form === "compact"
                      ? fmtRange(b.start, end, { compact: true })
                      : form === "start"
                        ? fmtClockShort(b.start)
                        : "";
                // Words in a status colour, as a board card's chips are
                // (`TaskMeta`). The status blue is fixed, so an accent never
                // moves it.
                const nowChip = isNow ? (
                  <span className="shrink-0 text-[11px] font-medium leading-4 tabular-nums text-info">
                    Now · {leftText(end, now)}
                  </span>
                ) : null;
                const overlapChip = conflict ? (
                  <span className="inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium leading-4 text-destructive">
                    <Icon name="AlertTriangle" className="h-3 w-3" aria-hidden />
                    Overlaps
                  </span>
                ) : null;
                const actualChip =
                  actualMins != null ? (
                    <span
                      title={`Planned ${plannedMins}m · actually took ${actualMins}m`}
                      className={[
                        "shrink-0 text-[11px] font-medium leading-4 tabular-nums",
                        actualMins > plannedMins
                          ? "text-warning"
                          : actualMins < plannedMins
                            ? "text-success"
                            : META,
                      ].join(" ")}
                    >
                      {actualMins === plannedMins
                        ? "on time"
                        : (actualMins > plannedMins ? "+" : "−") +
                          fmtLeft(Math.abs(actualMins - plannedMins))}
                    </span>
                  ) : null;
                const lockMark = isFixed ? (
                  <span
                    title="Fixed — the planner does not move this block"
                    className={`inline-flex shrink-0 ${META}`}
                  >
                    <Icon name="Lock" className="h-3 w-3" aria-label="Fixed" role="img" />
                  </span>
                ) : null;
                const openFocus = (e: React.MouseEvent) => {
                  e.stopPropagation();
                  onFocusMode(b.item);
                };
                return (
                  <div
                    key={b.item.id}
                    {...(DESIGN_REFRESH ? { "data-rf-cal-event": isDone ? "done" : isPast ? "past" : isNow ? "now" : "rest" } : {})}
                    draggable
                    onDragStart={(e) => onBlockDragStart(e, b)}
                    onClick={(e) => {
                      // Click anywhere on the block → open the task card
                      // (controls stopPropagation; drag/resize never emit a
                      // plain click). stopPropagation keeps the day column's
                      // empty-slot tap from also firing.
                      e.stopPropagation();
                      if (resizingRef.current) return; // trailing resize click
                      onOpen(b.item.id);
                    }}
                    onClickCapture={(e) => {
                      // a long-press already opened the menu — swallow the
                      // click that follows so it doesn't also open the task
                      if (lpFired.current) {
                        e.preventDefault();
                        e.stopPropagation();
                        lpFired.current = false;
                      }
                    }}
                    onContextMenu={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      setCtx({ x: e.clientX, y: e.clientY, item: b.item, day });
                    }}
                    onPointerDown={(e) => startLongPress(e, b.item, day)}
                    onPointerMove={cancelLongPress}
                    onPointerUp={cancelLongPress}
                    onPointerCancel={cancelLongPress}
                    style={{
                      top: cardTop,
                      height,
                      left: `calc(${leftPct}% + 2px)`,
                      width: `calc(${widthPct}% - 4px)`,
                    }}
                    title={
                      conflict ? "Overlaps another open block — double-booked" : undefined
                    }
                    className={[
                      "group absolute cursor-grab overflow-hidden rounded-md border text-left active:cursor-grabbing",
                      "transition-[box-shadow,border-color] duration-[var(--motion-duration)] hover:shadow-md",
                      "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring",
                      surface,
                    ].join(" ")}
                  >
                    {/* elapsed part of the current block: a faint layer. No
                        text sits on a dark band. */}
                    {elapsed > 0 && (
                      <span
                        aria-hidden
                        className={`pointer-events-none absolute inset-x-0 top-0 ${tone.elapsed}`}
                        style={{ height: `${elapsed}%` }}
                      />
                    )}
                    {/* the one place a state shows its colour. On the current
                        block the elapsed part is solid and the rest is faint. */}
                    <span
                      aria-hidden
                      className={`absolute inset-y-0 left-0 w-[3px] ${isNow ? tone.track : tone.bar} ${isPast ? "opacity-50" : ""}`}
                    >
                      {isNow && (
                        <span
                          className={`absolute inset-x-0 top-0 ${tone.bar}`}
                          style={{ height: `${elapsed}%` }}
                        />
                      )}
                    </span>
                    <div
                      className={[
                        "relative flex h-full min-w-0 flex-col pl-2 pr-1",
                        layout.rows === "three" ? "pt-0.5" : "justify-center",
                      ].join(" ")}
                    >
                      <div
                        className={[
                          "flex min-w-0 gap-1.5",
                          layout.wrapTitle ? "items-start" : "items-center",
                          // keep the Focus button clear of the title
                          layout.focus === "label"
                            ? "pr-[62px]"
                            : layout.focus === "icon"
                              ? "pr-[26px]"
                              : "",
                        ].join(" ")}
                      >
                        {layout.check && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onComplete(b.item);
                          }}
                          aria-label={isDone ? "Mark not done" : "Mark done"}
                          title={isDone ? "Mark as not done" : "Mark done"}
                          className={[
                            "flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
                            layout.wrapTitle ? "mt-px" : "",
                            isDone
                              ? "border-success bg-success text-success-foreground"
                              : "border-muted-foreground/60 text-transparent hover:border-success hover:text-success/70",
                          ].join(" ")}
                        >
                          <Icon name="Check" className="h-3 w-3" strokeWidth={3} />
                        </button>
                        )}
                        {/* the title is a real button, so Tab reaches it. A click
                            bubbles to the card, which opens the task. */}
                        <button data-ux="member" type="button" className={titleCls}>
                          {isOneThing && <span className="text-warning">★ </span>}
                          {b.item.title}
                        </button>
                        {one && (
                          <>
                            {layout.chips && nowChip}
                            {layout.chips && overlapChip}
                            {layout.actual && actualChip}
                            {layout.lock && lockMark}
                            {layout.rangeOnTitle && (
                              <span
                                className={`shrink-0 text-[11px] tabular-nums ${META}`}
                              >
                                {rangeText(layout.rangeOnTitle)}
                              </span>
                            )}
                          </>
                        )}
                      </div>
                      {/* D-PM-38 S4 — a scheduled step names its parent with
                          the shared crumb. Under 90 minutes it shares the
                          meta row, from 90 it has its own line
                          (`blockLayout`). */}
                      {layout.crumb === "own" && (
                        <ParentCrumb
                          parent={b.item.parent}
                          className={`${layout.check ? "pl-[22px]" : ""} text-[11px]! leading-[14px]! ${META}!`}
                        />
                      )}
                      {/* outcome ribbon — why this block matters (tall blocks) */}
                      {outcome && layout.outcome === "own" && (
                        <div className={`truncate ${layout.check ? "pl-[22px]" : ""} text-[11px] font-medium leading-[14px] text-warning`}>
                          → {outcome}
                        </div>
                      )}
                      {!one && (
                        <div
                          className={`flex min-w-0 items-center gap-1.5 ${layout.check ? "pl-[22px]" : ""} text-[11px] leading-[14px] ${META}`}
                        >
                          {layout.chips && nowChip}
                          {layout.metaRange && (
                            <span className="shrink-0 tabular-nums">
                              {rangeText(layout.metaRange)}
                              {layout.duration && layout.metaRange === "full" && ` · ${planned}`}
                            </span>
                          )}
                          {layout.crumb === "inline" && (
                            <ParentCrumb
                              parent={b.item.parent}
                              className={`min-w-0 text-[11px]! ${META}!`}
                            />
                          )}
                          {layout.energy && b.item.energy && (
                            <span className="capitalize">· {b.item.energy}</span>
                          )}
                          {layout.lock && lockMark}
                          {layout.chips && overlapChip}
                          {layout.actual && actualChip}
                          {outcome && layout.outcome === "inline" && (
                            <span className="min-w-0 truncate font-medium text-warning">
                              → {outcome}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                    {/* The toolbar: on hover and on keyboard focus, on a solid
                        background so it never overlaps text. Hidden, it takes
                        no tap, so a tap on the card's end opens the task.
                        The current block shows its own Focus button, as a
                        label or an icon (`blockLayout`). Pin, unschedule and
                        the rest are in the ⋯ menu. */}
                    <div
                      className={`absolute right-1 z-[1] flex items-center gap-1 ${one ? "inset-y-0" : "top-0.5"}`}
                    >
                      <div className="reveal-on-hover reveal-on-hover-live flex items-center gap-0.5 rounded border border-border bg-background px-0.5 shadow-sm">
                        {!isDone && !layout.focus && (
                          <button
                            type="button"
                            aria-label="Focus on this block"
                            title="Focus — full-screen room + timer"
                            onClick={openFocus}
                            className={`${btnCls} text-muted-foreground hover:text-primary`}
                          >
                            <Icon name="Play" className="h-3.5 w-3.5" fill="currentColor" />
                          </button>
                        )}
                        {/* ★ commit / uncommit the One Thing (today only). */}
                        {!isDone && sameDay(day, now) && cardW >= 130 && (
                          <button
                            type="button"
                            aria-label={
                              isOneThing ? "Unset the One Thing" : "Make this the One Thing"
                            }
                            title={
                              isOneThing
                                ? "Your One Thing today. Click to unset."
                                : "If only one thing gets done today… make it this."
                            }
                            onClick={(e) => {
                              e.stopPropagation();
                              onToggleOneThing(b.item.id);
                            }}
                            className={`${btnCls} ${isOneThing ? "text-warning" : "text-muted-foreground hover:text-warning"}`}
                          >
                            <Icon
                              name="Star"
                              className="h-3.5 w-3.5"
                              fill={isOneThing ? "currentColor" : "none"}
                            />
                          </button>
                        )}
                        <button
                          type="button"
                          aria-label="More actions"
                          aria-haspopup="menu"
                          aria-expanded={ctx?.button != null && ctx.item.id === b.item.id}
                          title="More actions — pin, reschedule, remove"
                          onClick={(e) => {
                            e.stopPropagation();
                            // Anchor on the button. A keyboard press has
                            // detail 0, so the menu takes the focus, and the
                            // focus comes back here when it closes.
                            const button = e.currentTarget;
                            const r = button.getBoundingClientRect();
                            setCtx({
                              x: Math.max(4, r.right - 196),
                              y: r.bottom + 2,
                              item: b.item,
                              day,
                              kbd: e.detail === 0,
                              button,
                            });
                          }}
                          className={`${btnCls} text-muted-foreground hover:text-foreground`}
                        >
                          <Icon name="MoreHorizontal" className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      {layout.focus === "label" && (
                        <Button
                          variant="primary"
                          size="none"
                          aria-label="Focus on this block"
                          title="Focus — full-screen room + timer"
                          onClick={openFocus}
                          className="relative h-4 gap-1 px-1.5 text-[11px] leading-none pointer-coarse:before:absolute pointer-coarse:before:-inset-1"
                        >
                          <Icon name="Play" className="h-3 w-3" fill="currentColor" />
                          Focus
                        </Button>
                      )}
                      {layout.focus === "icon" && (
                        <Button
                          variant="primary"
                          size="none"
                          aria-label="Focus on this block"
                          title="Focus — full-screen room + timer"
                          onClick={openFocus}
                          className="relative h-4 w-4 p-0 pointer-coarse:before:absolute pointer-coarse:before:-inset-1"
                        >
                          <Icon name="Play" className="h-3 w-3" fill="currentColor" />
                        </Button>
                      )}
                    </div>
                    {/* drag the bottom edge to change duration */}
                    <div
                      onPointerDown={(e) => startResize(e, b)}
                      title="Drag to change duration"
                      className="absolute inset-x-0 bottom-0 flex h-2 cursor-ns-resize items-end justify-center pb-0.5 reveal-on-hover"
                    >
                      <div className="h-0.5 w-6 rounded-full bg-primary/60" />
                    </div>
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>

      {/* block context menu (right-click / long-press) */}
      {ctx &&
        (() => {
          const it = ctx.item;
          const isDone = it.disposition === "DONE";
          const isFixed = it.flexible === false;
          const isOT = it.id === oneThingId;
          const today = sameDay(ctx.day, now);
          const menu: CtxItem[] = [
            {
              kind: "item",
              label: "Open task",
              icon: themedIcon("ExternalLink"),
              onSelect: () => onOpen(it.id),
            },
            ...(!isDone
              ? [
                  {
                    kind: "item",
                    label: "Focus on this",
                    icon: themedIcon("Play"),
                    onSelect: () => onFocusMode(it),
                  } as CtxItem,
                ]
              : []),
            {
              kind: "item",
              label: isDone ? "Mark not done" : "Mark done",
              icon: themedIcon("Check"),
              onSelect: () => onComplete(it),
            },
            { kind: "sep" },
            ...(!isDone && today
              ? [
                  {
                    kind: "item",
                    label: isOT ? "Unset One Thing" : "Make it the One Thing",
                    icon: themedIcon("Star"),
                    checked: isOT,
                    onSelect: () => onToggleOneThing(it.id),
                  } as CtxItem,
                ]
              : []),
            ...(!isDone
              ? [
                  {
                    kind: "item",
                    label: isFixed
                      ? "Make flexible (auto-moves)"
                      : "Pin as fixed (won't move)",
                    icon: isFixed ? themedIcon("Unlock") : themedIcon("Lock"),
                    checked: isFixed,
                    onSelect: () => onSetFlexible(it, isFixed),
                  } as CtxItem,
                ]
              : []),
            { kind: "sep" },
            ...(!isDone
              ? [
                  {
                    kind: "item",
                    label: "Move to next free slot",
                    icon: themedIcon("CalendarPlus"),
                    onSelect: () => onMoveToFree(it),
                  } as CtxItem,
                ]
              : []),
            {
              kind: "item",
              label: "Reschedule…",
              icon: themedIcon("CalendarClock"),
              onSelect: () => onReschedulePopup(it.id),
            },
            {
              kind: "item",
              label: "Remove from calendar",
              icon: themedIcon("X"),
              onSelect: () => onUnschedule(it),
            },
            {
              kind: "item",
              // S6g, P0 — a board task leaves my lists, and says so.
              label: removal.canPurge(it) ? "Delete task…" : "Remove from my lists…",
              icon: themedIcon(removal.canPurge(it) ? "Trash2" : "UserX"),
              danger: true,
              onSelect: () => onDelete(it.id),
            },
          ];
          return (
            <ContextMenu
              x={ctx.x}
              y={ctx.y}
              items={menu}
              autoFocus={ctx.kbd}
              onClose={() => {
                const button = ctx.button;
                const kbd = ctx.kbd;
                setCtx(null);
                if (kbd) button?.focus();
              }}
            />
          );
        })()}

      {rctx && (
        <ContextMenu
          x={rctx.x}
          y={rctx.y}
          onClose={() => setRctx(null)}
          items={[
            {
              kind: "item",
              label: "Open in chat",
              icon: themedIcon("ExternalLink"),
              onSelect: () => onOpenReminder?.(rctx.row.id),
            },
            {
              kind: "item",
              label: "Move to…",
              icon: themedIcon("CalendarClock"),
              onSelect: () => onPickReminderMove?.(rctx.row.id),
            },
            {
              kind: "item",
              label: "Done",
              icon: themedIcon("Check"),
              onSelect: () => onResolveReminder?.(rctx.row.id, "done"),
            },
            {
              kind: "item",
              label: "Drop",
              icon: themedIcon("X"),
              danger: true,
              onSelect: () => onResolveReminder?.(rctx.row.id, "drop"),
            },
          ]}
        />
      )}
    </>
  );
}
