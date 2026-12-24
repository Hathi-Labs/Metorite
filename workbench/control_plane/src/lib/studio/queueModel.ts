/**
 * The queue of a Studio page (STU-LY-6, `project-docs/specs/studio_layouts.md` §5 L7 and L8). Pure: no React, no I/O.
 *
 * A `work_queue` or `approval_queue` page draws the `list` beside the open item. These rules hold:
 *
 * 1. **A row chooses the item.** The link of a list row sets `sel`, and never `ro` and `rec`. So a choice
 *    shows that record in the pane beside the list, and does not open the record panel (AF-5) as well.
 *    A row links when the app declares no `get` too, because the pane reads the list, not the record.
 * 2. **The pane reads the list.** It reads the same source as the list: the view's own filter, the bar
 *    filter, the search and the sort. So the pane never shows a record that the list does not show.
 * 3. **The pane agrees with the list.** It loads while the list loads. It shows nothing while the list
 *    shows an error, a refusal, "All clear" or "No ... match". A read that failed is never "All clear".
 *    A choice that the list does not hold shows no other record, and the pane says so.
 * 4. **No Table and Board switch.** A queue is a list of items, so its bar offers no layout.
 * 5. **One click, one act.** `takeFrameLink` is the link handler of the whole frame, for a queue, a table
 *    and a board. A link click chooses or opens, and it never starts the inline edit of its cell as well.
 * 6. **Previous and Next follow the list** (STU-LY-6b). They step through the rows that the list shows, in
 *    its order, and stop at the ends. They choose the way a row click chooses. The list of a queue has no
 *    sort by a column header, because the pane cannot see that order. The bar sort is the one sort.
 *
 * Fence: `queueModel.test.ts`.
 */
import type { Row } from "./dataDoor";
import type { LayoutName } from "./manifest";
import { parseRecordLink } from "./recordPageModel";

/** The presets that draw a list beside the open item. */
export const QUEUE_LAYOUTS: readonly LayoutName[] = ["work_queue", "approval_queue"];

export function isQueue(layout: LayoutName | null | undefined): boolean {
  return !!layout && QUEUE_LAYOUTS.includes(layout);
}

/** The query keys that a queue link drops: the open record of AF-5, and the old choice. */
const DROPPED = ["sel", "rec", "ro", "rtab", "full"];

/**
 * The start of the link that a row of the queue list carries: the current query with no open record,
 * and `sel=` last. The grid appends the encoded id.
 */
export function queueLinkBase(current: string): string {
  const p = new URLSearchParams(current);
  for (const k of DROPPED) p.delete(k);
  const rest = p.toString();
  return rest ? `?${rest}&sel=` : "?sel=";
}

/** The id that a queue link chooses, or `null` when `href` is not a queue link. */
export function parseQueueLink(href: string | null | undefined): string | null {
  if (typeof href !== "string" || !href.startsWith("?")) return null;
  const p = new URLSearchParams(href.slice(1));
  if (p.has("rec") || p.has("ro")) return null;
  const id = p.get("sel");
  return id ? id : null;
}

/** What the read of the list holds now: the shape of `useCachedResource`. */
export interface QueueRead {
  data: readonly Row[] | undefined;
  error: string | null;
}

/**
 * True when the list draws the error state. A read that failed and left no row is an error, also when
 * an old empty answer is still in the cache. So "All clear" never shows over a failed read.
 */
export function queueReadFailed(read: QueueRead): boolean {
  return Boolean(read.error) && (read.data === undefined || read.data.length === 0);
}

export type QueuePane =
  | { kind: "loading" }
  | { kind: "none" }
  | { kind: "missing" }
  | { kind: "item"; row: Row; chosen: boolean };

/** What the pane says when the chosen item is not in the list, such as after a search. */
export const NOT_IN_LIST_SENTENCE = "That item is not in this list.";

/**
 * Which record the pane beside the list shows. The chosen record when the list holds it. With no choice,
 * the first row of the list, which is the oldest or most urgent item when the view sorts so. A choice that
 * the list does not hold shows no other record: the pane says so until the member chooses again. Nothing
 * when the list draws a state.
 */
export function queuePane(read: QueueRead, selected: string | null): QueuePane {
  if (queueReadFailed(read)) return { kind: "none" };
  if (read.data === undefined) return { kind: "loading" };
  if (read.data.length === 0) return { kind: "none" };
  if (!selected) return { kind: "item", row: read.data[0], chosen: false };
  const hit = read.data.find((r) => String(r.id) === selected);
  return hit ? { kind: "item", row: hit, chosen: true } : { kind: "missing" };
}

/** Previous and Next of the open item (STU-LY-6b): the ids they choose, and the place of the item. */
export interface QueueSteps {
  prev: string | null;
  next: string | null;
  /** "3 of 12", or "3 of the first 50" when the list holds only the first rows of the store. */
  position: string;
}

/**
 * Previous and Next of the open item, in the order of the rows that the list shows (STU-LY-6b, L7). They
 * stop at the first and the last row, and never wrap. When the list holds only the first rows of the
 * store (`more`), the position says "of the first N", so it never gives a count that the store does not
 * hold. `null` when the pane shows no item, or when the list does not hold the shown id.
 */
export function queueSteps(rows: readonly Row[] | undefined, shownId: string | null, more = false): QueueSteps | null {
  if (!rows || rows.length === 0 || !shownId) return null;
  const at = rows.findIndex((r) => String(r.id) === shownId);
  if (at < 0) return null;
  const idAt = (i: number) => (i >= 0 && i < rows.length ? String(rows[i].id) : null);
  return {
    prev: idAt(at - 1),
    next: idAt(at + 1),
    position: `${at + 1} of ${more ? "the first " : ""}${rows.length}`,
  };
}

/** One choice in the list: the id that the member chose, and a count that grows with each choice. */
export interface QueueChoice {
  id: string;
  n: number;
}

/**
 * True when the pane moves the focus to the item now. Only for a choice that the pane has not handled,
 * and only when the pane already shows the chosen record, so the focus lands on its new title. A filter
 * edit or a return to the page makes no new choice, so it never moves the focus.
 */
export function focusDue(choice: QueueChoice | null, handled: number, shownId: string | null): boolean {
  return !!choice && choice.n > handled && shownId === choice.id;
}

/** A click on the frame: the parts that `takeFrameLink` reads. */
export interface FrameClick {
  defaultPrevented: boolean;
  button: number;
  metaKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
  preventDefault: () => void;
  stopPropagation: () => void;
}

export type FrameLinkAct = { kind: "choose"; id: string } | { kind: "open"; object: string; id: string };

/**
 * The one act of a click on a link of the frame: choose a queue item, or open a record (AF-5). The link of
 * a title sits inside the button that starts the inline edit of its cell (`inEditor`). So that click stops
 * here, and one click does one act: it never starts the editor as well. Any other link click goes on, so
 * a board keeps its own click handlers. A click on the cell outside the link is not a link click, so it
 * goes on to the editor. A click with a modifier key keeps the browser's own act (a new tab).
 */
export function takeFrameLink(
  e: FrameClick, href: string | null | undefined, queue: boolean, inEditor = false,
): FrameLinkAct | null {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return null;
  const pick = queue ? parseQueueLink(href) : null;
  const link = pick ? null : parseRecordLink(href);
  const act: FrameLinkAct | null = pick ? { kind: "choose", id: pick } : link ? { kind: "open", ...link } : null;
  if (!act) return null;
  e.preventDefault();
  if (inEditor) e.stopPropagation();
  return act;
}

/**
 * The layouts that the bar of a page offers. A queue offers the table only, so the bar draws no Table and
 * Board switch: a board would hide the list order and the pane beside it.
 */
export function barLayoutsFor<L extends string>(layout: LayoutName | null | undefined, layouts: readonly L[]): readonly L[] {
  return isQueue(layout) ? layouts.filter((l) => l === "table") : layouts;
}

/**
 * The list of a queue draws no box of its own that filters the rows in the browser, and no column header
 * that sorts them there. The pane cannot see that box or that order. So the bar search and the bar sort
 * are the one search and the one sort, and the pane and Previous and Next read the same rows.
 */
export function queueListNode<T extends { props: Record<string, unknown> }>(node: T): T {
  const data = node.props.data;
  if (!data || typeof data !== "object") return node;
  return {
    ...node,
    props: { ...node.props, data: { ...(data as Record<string, unknown>), filterable: false, sortable: false } },
  };
}
