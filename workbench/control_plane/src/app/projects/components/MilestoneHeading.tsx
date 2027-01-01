"use client";

/**
 * How a milestone reads on Board, List, Table and Timeline (WS-39 EM-7,
 * §13.10.6): the diamond, the name, the date and the state chip. The state and
 * its word come from the server. `PlanCanvas` draws the same facts.
 */
import Icon from "@/components/Icon";
import { BADGE_SHAPE } from "@/components/ui/Badge";
import { ControlLink } from "@/components/ControlLink";
import { MILESTONE_STATES, milestoneStateAccent } from "@/lib/statusAccent";

import { taskDeepLink } from "../lib/card";
import type { MilestoneHead } from "../lib/milestoneGroups";
import { useMilestoneView } from "./milestoneView";
import { milestoneDay } from "../lib/planView";

/** "3 Feb", or "No date". */
export function milestoneDate(head: Pick<MilestoneHead, "due_at" | "stray">): string | null {
  // A head from a row alone: nobody read its date, so "No date" would be false.
  if (head.stray) return null;
  return head.due_at ? milestoneDay(head.due_at) : "No date";
}

/** The state chip with its word. Nothing for a milestone with no state. */
export function MilestoneStateChip({ head }: { head: Pick<MilestoneHead, "state"> }) {
  const state = head.state;
  if (!state) return null;
  const accent = milestoneStateAccent(state.code);
  return (
    <span
      className={`${BADGE_SHAPE} shrink-0 px-1.5 py-0.5 text-[10px] font-medium ${accent.chip}`}
      data-state={state.code}
      title={state.line ?? undefined}
    >
      <Icon name={MILESTONE_STATES[state.code]?.icon ?? "CircleDashed"} size={11} aria-hidden />
      {state.word}
    </span>
  );
}

/** The diamond, tinted by the state. The word of the state stays beside it. */
export function MilestoneDiamond({ head }: { head: Pick<MilestoneHead, "state"> }) {
  const tone = head.state ? milestoneStateAccent(head.state.code).text : "text-muted-foreground";
  return <Icon name="Diamond" size={14} className={`shrink-0 ${tone}`} aria-hidden />;
}

/** The name as a link that opens the milestone. */
export function MilestoneName({
  head,
  onOpen,
  className = "",
}: {
  head: Pick<MilestoneHead, "id" | "title">;
  onOpen: (id: string) => void;
  className?: string;
}) {
  return (
    <ControlLink
      href={taskDeepLink({ id: head.id })}
      onActivate={() => onOpen(head.id)}
      className={`min-w-0 truncate hover:underline ${className}`}
      title={head.title}
    >
      {head.title}
    </ControlLink>
  );
}

/**
 * The header of one milestone group in a list, a table or the timeline: the
 * fold control, then the diamond, the name, the date, the state and the count.
 * The fold control and the link to the milestone are two controls, side by
 * side, because a link cannot sit inside a button.
 */
export function MilestoneGroupTitle({
  head,
  count,
  folded,
  onToggle,
  onOpen,
  withDate = true,
  more,
  nameOnly = false,
}: {
  /** No date, state or count: for a column with room for the name only. */
  nameOnly?: boolean;
  head: MilestoneHead;
  count: number;
  /** Omit `onToggle` for a group that cannot fold, as in the table. */
  folded?: boolean;
  onToggle?: () => void;
  onOpen: (id: string) => void;
  withDate?: boolean;
  /** A canvas with its own read says here whether its rows are short. */
  more?: boolean;
}) {
  // More can load: the count is of the loaded rows, and says so with "+".
  const view = useMilestoneView();
  const short = Boolean(more ?? view.more);
  // No "0+": the state chip can say "No tasks yet". With no row loaded, only
  // the server's state may say that there are none.
  const unsure = short && (count > 0 || head.state?.code !== "no_tasks");
  return (
    <span className="flex min-w-0 items-center gap-2" data-milestone-group={head.title}>
      {onToggle ? (
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={!folded}
          aria-label={`${folded ? "Expand" : "Collapse"} ${head.title}`}
          className="cc-link flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-muted-foreground"
        >
          <Icon
            name="ChevronRight"
            size={14}
            className={`transition-transform ${folded ? "" : "rotate-90"}`}
          />
        </button>
      ) : null}
      <MilestoneDiamond head={head} />
      <MilestoneName head={head} onOpen={onOpen} className="font-semibold text-foreground" />
      {nameOnly ? (
        // The tint of the diamond is not enough for a screen reader.
        head.state ? <span className="sr-only">{head.state.word}</span> : null
      ) : (
      <>
      {withDate && milestoneDate(head) ? (
        <span className="shrink-0 font-normal text-muted-foreground">{milestoneDate(head)}</span>
      ) : null}
      <MilestoneStateChip head={head} />
      <span
        className="shrink-0 font-normal tabular-nums text-muted-foreground"
        title={
          unsure
            ? `${count} loaded in ${head.title}. More tasks can load.`
            : `${count} task${count === 1 ? "" : "s"} in ${head.title}`
        }
      >
        {count}
        {short && count > 0 ? "+" : ""}
      </span>
      </>
      )}
    </span>
  );
}

/** The line under a board column or lane head: date, state and the way in. */
export function MilestoneColumnLine({
  head,
  onOpen,
}: {
  head: MilestoneHead;
  onOpen: (id: string) => void;
}) {
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1" data-milestone-group={head.title}>
      {milestoneDate(head) ? (
        <span className="shrink-0 text-xs text-muted-foreground">{milestoneDate(head)}</span>
      ) : null}
      <MilestoneStateChip head={head} />
      <ControlLink
        href={taskDeepLink({ id: head.id })}
        onActivate={() => onOpen(head.id)}
        className="ml-auto shrink-0 text-xs text-muted-foreground hover:text-foreground hover:underline"
        aria-label={`Open ${head.title}`}
      >
        Open
      </ControlLink>
    </span>
  );
}

/** The chip on a board card. It names the milestone and opens it. */
export function MilestoneCardChip({
  id,
  title,
  onOpen,
}: {
  id: string;
  title: string;
  onOpen: (id: string) => void;
}) {
  return (
    <ControlLink
      href={taskDeepLink({ id })}
      onActivate={() => onOpen(id)}
      className="flex w-fit min-w-0 max-w-full items-center gap-1 rounded-md border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-muted hover:text-foreground"
      title={`Milestone: ${title}`}
      data-milestone-chip={title}
    >
      <Icon name="Diamond" size={10} className="shrink-0" aria-hidden />
      <span className="truncate">{title}</span>
    </ControlLink>
  );
}
