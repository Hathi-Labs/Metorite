/**
 * The pure rules of the refreshed My Day (AROH-8 stage 8b, Metorite task
 * 4947). They apply only when `MY_DAY_REFRESH` is true (`designRefresh.ts`,
 * task 7137). With the flags off, no caller uses them.
 *
 * Three rules, so each one is a test (`refreshHome.test.ts`):
 *
 * 1. `withOverdueGroup` takes each overdue card out of its group and puts it
 *    in ONE "Overdue" group first. The group header says "Overdue" and its
 *    count once, and the rows stop saying it each time.
 * 2. `topGroups` keeps the first `limit` cards across the groups, in order,
 *    and counts the rest. The list shows five rows and a "See all" control.
 * 3. `summaryTiles` makes the three tiles under the greeting from counts the
 *    page already holds. It adds no read.
 */

/** The rows the refreshed list shows before "See all". */
export const REFRESH_TOP = 5;

/** The id of the group that `withOverdueGroup` adds. */
export const OVERDUE_GROUP = "overdue";

/** A group of the feed column, as `FeedColumn` draws it. */
export interface RefreshGroup<C> {
  id: string;
  label: string;
  cards: C[];
  /** The full card count when `topGroups` cut the group. */
  total?: number;
}

/**
 * Move every overdue card into one "Overdue" group, first. The other groups
 * keep their order and lose only their overdue cards, and an empty group
 * leaves. "Later" keeps its cards: it is folded, and it is not the list.
 */
export function withOverdueGroup<C extends { kind: string }>(
  groups: readonly RefreshGroup<C>[],
): RefreshGroup<C>[] {
  const overdue: C[] = [];
  const rest: RefreshGroup<C>[] = [];
  for (const g of groups) {
    if (g.id === "later") {
      rest.push(g);
      continue;
    }
    const kept: C[] = [];
    for (const c of g.cards) (c.kind === "overdue" ? overdue : kept).push(c);
    if (kept.length > 0) rest.push(kept.length === g.cards.length ? g : { ...g, cards: kept });
  }
  return overdue.length > 0 ? [{ id: OVERDUE_GROUP, label: "Overdue", cards: overdue }, ...rest] : rest;
}

/**
 * The first `limit` cards across the groups, in their order, and the count of
 * the cards cut. A group with no card left leaves.
 */
export function topGroups<C>(
  groups: readonly RefreshGroup<C>[],
  limit: number = REFRESH_TOP,
): { groups: RefreshGroup<C>[]; hidden: number } {
  let left = Math.max(0, limit);
  let hidden = 0;
  const out: RefreshGroup<C>[] = [];
  for (const g of groups) {
    const take = g.cards.slice(0, left);
    hidden += g.cards.length - take.length;
    left -= take.length;
    // A cut group keeps its full count, so its header says the truth.
    if (take.length > 0) out.push(take.length === g.cards.length ? g : { ...g, cards: take, total: g.total ?? g.cards.length });
  }
  return { groups: out, hidden };
}

/** One summary tile: an icon, one number, a label and one act. */
export interface SummaryTile {
  id: "needs" | "today" | "approvals" | "overdue";
  icon: string;
  label: string;
  /** `null` while the read is out: the tile then shows a skeleton. */
  count: number | null;
  act: { label: string; href: string };
  /** At zero: what the card is for, and the one next act. */
  empty: { line: string; act: { label: string; href: string } };
}

/** The anchor of the refreshed list, the target of "Review". */
export const LIST_ANCHOR = "my-day-list";

/**
 * The tiles under the greeting. Needs you, then Today, then Approvals for a
 * member who sees approvals, or Overdue for one who does not. A member with
 * no needs card gets no Needs or Overdue tile, and one with no Today card
 * gets no Today tile.
 */
export function summaryTiles(input: {
  needs: number | null;
  overdue: number | null;
  today: number | null;
  approvals: number | null;
  hasNeeds: boolean;
  hasToday: boolean;
  seesApprovals: boolean;
}): SummaryTile[] {
  const review = { label: "Review", href: `#${LIST_ANCHOR}` };
  const tiles: SummaryTile[] = [];
  if (input.hasNeeds) tiles.push({
      id: "needs",
      icon: "Bell",
      label: "Needs you",
      count: input.needs,
      act: review,
      empty: { line: "Work that waits on you shows here. Nothing waits now.", act: { label: "Open Tasks", href: "/tasks" } },
    });
  if (input.hasToday) {
    tiles.push({
      id: "today",
      icon: "CalendarDays",
      label: "Today",
      count: input.today,
      act: { label: "Open Calendar", href: "/calendar" },
      empty: { line: "Your meetings and focus time show here. Today is open.", act: { label: "Plan your day", href: "/calendar" } },
    });
  }
  if (input.hasNeeds && input.seesApprovals) {
    tiles.push({
      id: "approvals",
      icon: "ShieldCheck",
      label: "Approvals",
      count: input.approvals,
      act: { label: "Open Approvals", href: "/approvals" },
      empty: { line: "Requests for your sign-off show here. None wait now.", act: { label: "Open Approvals", href: "/approvals" } },
    });
  } else if (input.hasNeeds) {
    tiles.push({
      id: "overdue",
      icon: "AlarmClock",
      label: "Overdue",
      count: input.overdue,
      act: review,
      empty: { line: "Late work shows here. Nothing is late.", act: { label: "Open Tasks", href: "/tasks" } },
    });
  }
  return tiles;
}

/** How many of `items` have the kind `kind`, or `null` while they are out. */
export function countKind(items: readonly { kind: string }[] | undefined, kind: string): number | null {
  return items === undefined ? null : items.filter((i) => i.kind === kind).length;
}
