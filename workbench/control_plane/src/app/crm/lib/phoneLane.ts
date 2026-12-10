/**
 * CRM-X10b: the board on a phone shows one lane at a time (spec section 21.8).
 *
 * A lane picker chooses the lane, and a card has a "Move to…" list for a
 * stage move with no drag. These are the pure rules of both. The board draws
 * them only at phone width, so the desktop and the tablet board do not change.
 */

import { isRetired, type RetiredFlags } from "./emptyStages";
import type { StatusType } from "./types";

/** The id of the merged won and lost lane in the picker (CRM-X8b). */
export const CLOSED_CHOICE = "closed";

/** The label of the stage list on a card. */
export const MOVE_LABEL = "Move to…";

type PickLane = {
  count: number;
  status: RetiredFlags & { id: string; name: string; type: StatusType };
};

/** `type` is the kind of the stage. The merged won and lost lane has none. */
export type LaneChoice = { id: string; label: string; count: number; type?: StatusType };

/**
 * The choices of the picker, in board order: each open lane, then the merged
 * won and lost lane when the member turned it on. `closedName` is its title.
 */
export function laneChoices<T extends PickLane>(
  open: readonly T[],
  closed: readonly T[],
  closedName: string
): LaneChoice[] {
  const choices: LaneChoice[] = open.map((lane) => ({
    id: lane.status.id,
    label: lane.status.name,
    count: lane.count,
    type: lane.status.type,
  }));
  if (closed.length > 0) {
    choices.push({
      id: CLOSED_CHOICE,
      label: closedName,
      count: closed.reduce((n, lane) => n + lane.count, 0),
    });
  }
  return choices;
}

/**
 * The lane on screen. The member's last pick shows while it still exists.
 * Otherwise the first OPEN stage shows (CRM clean-up 1c): a pipeline that
 * starts with a lost stage must not open a phone on the lost pile. A board
 * with no open stage gives its first lane, and an empty board gives null.
 */
export function shownChoice(picked: string | null, choices: readonly LaneChoice[]): string | null {
  if (picked !== null && choices.some((c) => c.id === picked)) return picked;
  const open = choices.find((c) => c.type !== undefined && c.type !== "won" && c.type !== "lost");
  return (open ?? choices[0])?.id ?? null;
}

/**
 * The stages that a card can move to: every stage on the board except the
 * one the card is in, and no stage that is hidden or gone from Zoho. This is
 * the rule of the stage pill on the record page (`pickable`).
 */
export function moveTargets<T extends PickLane>(
  lanes: readonly T[],
  currentStatusId: string
): Array<T["status"]> {
  return lanes
    .filter((lane) => lane.status.id !== currentStatusId && !isRetired(lane.status))
    .map((lane) => lane.status);
}

/**
 * Whether a card shows "Move to…". Only at phone width, and only when the card
 * can move: Mirror mode and a record that Zoho owns show no control.
 */
export function showsMoveTo(phone: boolean, cardCanMove: boolean, targets: number): boolean {
  return phone && cardCanMove && targets > 0;
}
