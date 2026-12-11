"use client";

/**
 * One lane of a Kanban board — the one column of Projects, My Tasks and the
 * CRM (WS-53 CRM-C2, `crm_platform.md` §20.5).
 *
 * The owner saw three boards that drew one object three ways: two widths, two
 * radii, two fills, and a colour cap that the round corner clipped. This file
 * is now the only place a lane gets its shape. `src/lib/boards.test.ts` fails
 * a board that draws a column of its own, in any class order.
 *
 * ## The shape
 *
 * - **The frame** is `w-72 rounded-lg border border-border bg-muted/30 p-2`,
 *   and it stays neutral. The cards (`TaskCardShell`, `bg-card`) stand on it.
 * - **The colour** lives in the header's `StageChip`, inset in the frame's
 *   padding. No stripe, so no corner can clip it.
 * - **A drop target** adds `ring-2 ring-primary/40`. A ring takes no layout
 *   space, so the frame keeps its size during a drag. The ring follows the
 *   member's accent, and the lane hue does not.
 * - **An empty lane** shows a dashed `rounded-md` box with the `empty` text.
 * - **The body** scrolls down when the board gives the lane a height (My
 *   Tasks, the CRM). The board scrolls across (`Board.tsx`).
 *
 * WHAT a card shows, and what a drop does, stays each app's business. Pass the
 * drag handlers as props: they land on the frame.
 *
 * **The add.** A lane with `onAdd` has two ways in: the "+" in its header,
 * which opens the title box at the top of the lane, and "+ Add" at its foot.
 * The header one is always on screen, however long the lane (owner,
 * 2026-11-02: the floating Ask bar sat on the foot of the lanes).
 */

import type React from "react";
import { useState } from "react";

import Icon from "@/components/Icon";

import { QuickAdd } from "@/components/QuickAdd";

import { StageChip, type StageHeader } from "./StageChip";

export type { StageHeader } from "./StageChip";

type FrameProps = Omit<React.HTMLAttributes<HTMLElement>, "children" | "className" | "title">;

export interface BoardColumnProps extends FrameProps {
  /** The chip of the lane. `null` draws a lane with no header (a swimlane cell). */
  header: StageHeader | null;
  /** A line under the chip, for the CRM money totals. */
  totals?: React.ReactNode;
  /** The text of an empty lane. The caller sets it only while the lane is empty. */
  empty?: React.ReactNode;
  /** A card is over this lane, and the lane accepts it. */
  dropTarget?: boolean;
  /** Draws "+ Add" at the foot. The shared `QuickAdd` collects the title. */
  onAdd?: (title: string) => Promise<void>;
  /** A line at the foot of the lane, under the cards ("Show more"). */
  footer?: React.ReactNode;
  /** The name of the add control, for example `Add to “In progress”`. */
  addLabel?: string;
  /** Controls at the right end of the header. */
  headerActions?: React.ReactNode;
  /**
   * The lane is hidden from the board for most members (WS-53 CRM-C3). It
   * draws a quiet "Hidden" word beside the chip. CRM-C3 wires it.
   */
  hidden?: boolean;
  /** An absolute layer over the whole lane, for a refused drop. */
  overlay?: React.ReactNode;
  /**
   * The lane is folded to a narrow strip (CRM-X8b). The strip draws the
   * header actions, which hold the way to open it, and the chip with its name
   * and its count, turned. It draws no card, no total and no add. The drag
   * handlers stay on the frame, so a folded lane still takes a drop.
   */
  folded?: boolean;
  /**
   * The lane fills the width of the board, for a phone that shows one lane
   * (CRM-X10b). Off, the lane is the standard `w-72`.
   */
  fullWidth?: boolean;
  /**
   * A narrow, quiet lane: the CRM won and lost lane (tidy 3a). A dashed edge
   * and no fill, so it reads as a place to drop and not as a work lane.
   */
  quiet?: boolean;
  /** The body element. A board that draws `<li>` cards asks for `ul`. */
  as?: "div" | "ul";
  /**
   * The CRM names its first stage column as a guide anchor (`crm.stage-column`,
   * WS-OB GD-10b). Only that call site sets it. Every other board draws the
   * same DOM as before. The attribute is a literal because fence F1 refuses an
   * expression.
   */
  guideAnchor?: boolean;
  children?: React.ReactNode;
}

export function BoardColumn({
  header,
  totals,
  empty,
  dropTarget = false,
  onAdd,
  addLabel = "Add",
  footer,
  headerActions,
  hidden = false,
  overlay,
  as = "div",
  guideAnchor = false,
  folded = false,
  fullWidth = false,
  quiet = false,
  children,
  ...frame
}: BoardColumnProps) {
  const Body = as;
  const EmptyBox = as === "ul" ? "li" : "div";
  const [addAtTop, setAddAtTop] = useState(false);
  const headAdd =
    onAdd && header ? (
      <button
        type="button"
        aria-label={addLabel}
        title={addLabel}
        data-lane-add=""
        onClick={() => setAddAtTop(true)}
        className="cc-link flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
      >
        <Icon name="Plus" size={14} />
      </button>
    ) : null;
  // A swimlane cell has no header, so it has nothing to name when folded.
  const strip = folded && header !== null;
  const frameProps = {
    role: "group",
    "aria-label": strip ? `${header.title}, folded` : header?.title,
    ...frame,
    className: [
      quiet && !strip
        ? "tech-transition relative flex shrink-0 flex-col rounded-lg border border-dashed border-border bg-transparent"
        : "tech-transition relative flex shrink-0 flex-col rounded-lg border border-border bg-muted/30",
      strip ? "w-12 items-center gap-2 px-1 py-2" : `${fullWidth ? "w-full" : quiet ? "w-56" : "w-72"} p-2`,
      dropTarget ? "ring-2 ring-primary/40" : "",
    ].join(" "),
  };
  // A group, not a `<section>` landmark: twelve CRM lanes made twelve
  // landmarks, and a landmark list of lanes helps nobody find the page.
  const lane = strip ? (
    <>
      {overlay}
      {headerActions}
      <div
        className="flex min-h-0 flex-1 flex-col items-center gap-2"
        data-lane-folded=""
      >
        {/* The words turn, so a long name fits a narrow lane. */}
        <div className="flex min-h-0" style={{ writingMode: "vertical-rl" }}>
          <StageChip {...header} className="max-h-full" />
        </div>
        {hidden ? (
          <span className="text-[10px] text-muted-foreground" style={{ writingMode: "vertical-rl" }}>
            Hidden
          </span>
        ) : null}
      </div>
    </>
  ) : (
    <>
      {overlay}
      {header ? (
        <BoardColumnHead
          header={header}
          actions={
            headAdd || headerActions ? (
              <>
                {headerActions}
                {headAdd}
              </>
            ) : null
          }
          hidden={hidden}
        />
      ) : null}
      {onAdd && addAtTop ? (
        <div className="pb-1">
          <QuickAdd label={addLabel} onAdd={onAdd} startOpen onClose={() => setAddAtTop(false)} />
        </div>
      ) : null}
      {totals ? <div className="px-1 pb-2 text-[10px] text-muted-foreground">{totals}</div> : null}
      {/* The negative margin takes the body to the frame's inner edge, and
          its own padding gives the card's cursor ring and hover shadow room.
          A scroller clips what leaves it, and `px-2` is that room. */}
      <Body className="-mx-2 flex min-h-0 flex-1 flex-col space-y-1 overflow-y-auto px-2 py-1">
        {children}
        {empty ? (
          <EmptyBox className="rounded-md border border-dashed border-border p-3 text-center text-xs text-muted-foreground">
            {empty}
          </EmptyBox>
        ) : null}
      </Body>
      {footer ? <div className="flex justify-center pt-1">{footer}</div> : null}
      {onAdd ? (
        <div className="pt-1">
          <QuickAdd label={addLabel} onAdd={onAdd} />
        </div>
      ) : null}
    </>
  );
  return guideAnchor ? (
    <div data-guide="crm.stage-column" {...frameProps}>
      {lane}
    </div>
  ) : (
    <div {...frameProps}>{lane}</div>
  );
}

/** The header row of a lane: the chip, and the actions at the right. */
function BoardColumnHead({
  header,
  actions,
  hidden,
}: {
  header: StageHeader;
  actions?: React.ReactNode;
  hidden: boolean;
}) {
  return (
    <header className="flex min-w-0 items-center gap-2 pb-2">
      <StageChip {...header} />
      {hidden ? <span className="shrink-0 text-[10px] text-muted-foreground">Hidden</span> : null}
      {actions ? <div className="ml-auto flex shrink-0 items-center gap-1">{actions}</div> : null}
    </header>
  );
}

/**
 * One column head outside a lane — the Projects swimlane header row.
 *
 * That row draws the column heads once, above every swimlane. Each head is the
 * width of a lane, with the same 1 px edge and the same padding, so its chip
 * stands over the lane's cards exactly where a lane's own chip would.
 */
export function BoardHeaderCell({ header }: { header: StageHeader }) {
  return (
    <div className="w-72 shrink-0 border border-transparent px-2">
      <StageChip {...header} />
    </div>
  );
}
