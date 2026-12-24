/**
 * The rules of the KanbanBoard (STU-CF-R1, task 5547) as pure functions, so a test reads them
 * with no DOM. The index of a move is the place among the cards of the target column that
 * REMAIN once the moved card has left it.
 */

export interface KanbanHold {
  id: string;
  /** The column that the card left from. */
  from: string;
  /** The column that the card would land in. */
  col: string;
  /** The place in that column, among the other cards. */
  index: number;
}

export interface KanbanDrop {
  id: string;
  to: string;
  index: number;
}

export interface HoldStep {
  handled: boolean;
  hold: KanbanHold | null;
  drop?: KanbanDrop;
  cancelled?: boolean;
}

/** One keystroke on a card. Space or Enter lifts and drops. Arrows move. Escape cancels. */
export function holdKey(
  hold: KanbanHold | null,
  key: string,
  card: { id: string; col: string; index: number },
  columns: readonly string[],
  /** How many cards a column holds, the moved card not counted. */
  size: (col: string) => number,
): HoldStep {
  if (!hold) {
    if (key === " " || key === "Spacebar") return { handled: true, hold: { id: card.id, from: card.col, col: card.col, index: card.index } };
    return { handled: false, hold: null };
  }
  const at = columns.indexOf(hold.col);
  if (key === "Escape") return { handled: true, hold: null, cancelled: true };
  if (key === " " || key === "Spacebar" || key === "Enter") {
    const moved = hold.col !== hold.from || hold.index !== card.index;
    return { handled: true, hold: null, drop: moved ? { id: hold.id, to: hold.col, index: hold.index } : undefined };
  }
  if (key === "ArrowLeft" || key === "ArrowRight") {
    const next = columns[at + (key === "ArrowLeft" ? -1 : 1)];
    if (next === undefined) return { handled: true, hold };
    return { handled: true, hold: { ...hold, col: next, index: Math.min(hold.index, size(next)) } };
  }
  if (key === "ArrowUp" || key === "ArrowDown") {
    const index = Math.max(0, Math.min(size(hold.col), hold.index + (key === "ArrowUp" ? -1 : 1)));
    return { handled: true, hold: { ...hold, index } };
  }
  return { handled: false, hold };
}

/** The place for a pointer at `y`, from the middle of each remaining card of the column, top to bottom. */
export function indexAt(y: number, mids: readonly number[]): number {
  let i = 0;
  while (i < mids.length && y > mids[i]) i += 1;
  return i;
}

/** The ids of a column, in the order of `items`, with `skip` left out. */
export function columnIds(ids: readonly string[], cols: readonly string[], col: string, skip?: string): string[] {
  return ids.filter((id, i) => cols[i] === col && id !== skip);
}
