"use client";

/**
 * The milestones on the Timeline (WS-39 EM-7, §13.10.6): one upright line at
 * the date of each one, and its name in a strip under the dates. A click on the
 * name or on the line opens the milestone. The names take rows, so two lines
 * that are close never carry names on top of each other.
 */
import { useMemo } from "react";

import { dayPx } from "@/components/timeline/geometry";
import type { TimelineRange } from "@/components/timeline/scale";

import { type MilestoneHead, labelRows } from "../lib/milestoneGroups";
import { dueDayOf } from "../lib/quickAdd";
import { MilestoneDiamond, milestoneDate } from "./MilestoneHeading";
import { useMilestoneView } from "./milestoneView";

/** The height of one row of names. */
const NAME_ROW = 18;
const MAX_ROWS = 3;
/** A name is cut at this width. The full name is in its tooltip. */
const MAX_NAME = 176;

export interface MilestoneLine {
  head: MilestoneHead;
  /** The line, in chart pixels. */
  px: number;
  /** Where the name starts, and its width. */
  left: number;
  width: number;
  /** The row of the name, or null when no row has room. */
  row: number | null;
}

export function useMilestoneLines(range: TimelineRange): {
  lines: MilestoneLine[];
  stripPx: number;
} {
  const { on, heads } = useMilestoneView();
  return useMemo(() => {
    if (!on) return { lines: [], stripPx: 0 };
    const placed = heads.flatMap((head) => {
      // A cancelled milestone is closed and has no state. It draws no line.
      if (!head.due_at || (head.closed && !head.state)) return [];
      const day = dueDayOf(head.due_at);
      if (!day || day < range.from || day > range.to) return [];
      const px = dayPx(day, range) + Math.round(range.pxPerDay / 2);
      const width = Math.min(MAX_NAME, 26 + Math.round(head.title.length * 6.5));
      // Near the right edge the name hangs to the left of its line.
      const left = px + width > range.widthPx ? Math.max(0, px - width) : px;
      return [{ head, px, left, width }];
    });
    const rows = labelRows(
      placed.map((p) => ({ id: p.head.id, px: p.left, width: p.width })),
      MAX_ROWS,
    );
    const lines = placed.map((p) => ({ ...p, row: rows.get(p.head.id) ?? null }));
    const used = Math.max(0, ...lines.map((l) => (l.row ?? 0) + 1));
    return { lines, stripPx: lines.length ? used * NAME_ROW + 4 : 0 };
  }, [on, heads, range]);
}

const label = (head: MilestoneHead) =>
  `${head.title}, ${milestoneDate(head)}${head.state ? `, ${head.state.word}` : ""}`;

/** The names, in a strip that stays under the dates while the rows scroll. */
export function MilestoneStrip({
  lines,
  heightPx,
  topPx,
}: {
  lines: readonly MilestoneLine[];
  heightPx: number;
  topPx: number;
}) {
  const { open } = useMilestoneView();
  if (!lines.length) return null;
  return (
    <div
      className="sticky z-20 border-b border-border bg-card"
      style={{ top: topPx, height: heightPx }}
      data-milestone-strip=""
    >
      {lines.map((line) => {
        const named = line.row !== null;
        return (
          <button
            key={line.head.id}
            type="button"
            onClick={() => open(line.head.id)}
            aria-label={`Open ${label(line.head)}`}
            title={label(line.head)}
            data-milestone-name={line.head.title}
            className="cc-link absolute flex items-center gap-1 rounded-sm bg-card px-0.5 text-[11px] font-medium text-foreground hover:underline"
            style={
              named
                ? { left: Math.max(0, line.left - 7), top: (line.row as number) * NAME_ROW + 2, maxWidth: line.width, height: NAME_ROW }
                : { left: Math.max(0, line.px - 7), top: 2, height: NAME_ROW }
            }
          >
            <MilestoneDiamond head={line.head} />
            {named ? <span className="truncate">{line.head.title}</span> : null}
          </button>
        );
      })}
    </div>
  );
}

/** The upright lines, under the bars. */
export function MilestoneRules({
  lines,
  heightPx,
}: {
  lines: readonly MilestoneLine[];
  heightPx: number;
}) {
  const { open } = useMilestoneView();
  return (
    <>
      {lines.map((line) => (
        <button
          key={line.head.id}
          type="button"
          tabIndex={-1}
          aria-hidden
          onClick={() => open(line.head.id)}
          title={label(line.head)}
          data-milestone-line={line.head.title}
          className="absolute top-0 flex w-2 cursor-pointer justify-center"
          style={{ left: line.px - 4, height: heightPx }}
        >
          <span className="h-full border-l border-dashed border-foreground/50" />
        </button>
      ))}
    </>
  );
}
