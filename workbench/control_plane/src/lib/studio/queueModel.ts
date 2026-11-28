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
 * 4. **No Table and Board switch.** A queue is a list of items, so its bar offers no layout.
 *
 * Fence: `queueModel.test.ts`.
 */
import type { Row } from "./dataDoor";
import type { LayoutName } from "./manifest";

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
  | { kind: "item"; row: Row; chosen: boolean };

/**
 * Which record the pane beside the list shows. The chosen record when the list holds it. Else the first
 * row of the list, which is the oldest or most urgent item when the view sorts so. Nothing when the list
 * draws a state.
 */
export function queuePane(read: QueueRead, selected: string | null): QueuePane {
  if (queueReadFailed(read)) return { kind: "none" };
  if (read.data === undefined) return { kind: "loading" };
  if (read.data.length === 0) return { kind: "none" };
  const hit = selected ? read.data.find((r) => String(r.id) === selected) : undefined;
  return hit ? { kind: "item", row: hit, chosen: true } : { kind: "item", row: read.data[0], chosen: false };
}

/**
 * The layouts that the bar of a page offers. A queue offers the table only, so the bar draws no Table and
 * Board switch: a board would hide the list order and the pane beside it.
 */
export function barLayoutsFor<L extends string>(layout: LayoutName | null | undefined, layouts: readonly L[]): readonly L[] {
  return isQueue(layout) ? layouts.filter((l) => l === "table") : layouts;
}

/**
 * The list of a queue draws no box of its own that filters the rows in the browser. The pane cannot
 * see that box, so the bar search is the one search, and the pane reads the same rows.
 */
export function queueListNode<T extends { props: Record<string, unknown> }>(node: T): T {
  const data = node.props.data;
  if (!data || typeof data !== "object") return node;
  return { ...node, props: { ...node.props, data: { ...(data as Record<string, unknown>), filterable: false } } };
}
