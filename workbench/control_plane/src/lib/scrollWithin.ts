/**
 * Scroll ONE container, and never an ancestor of it.
 *
 * `Element.scrollIntoView` scrolls every scrollable ancestor of the element.
 * That includes a box with `overflow: hidden`, which a person cannot scroll but
 * a script can. So a call meant for a thread can move the app shell, and leave
 * a blank band at the bottom of the window (owner report, 2026-10-10). Use
 * these two functions instead, with the scroller you mean.
 *
 * The arithmetic is pure, and the DOM half takes a structural type, because
 * vitest here runs in node and has no DOM. Fence: `scrollWithin.test.ts`.
 */

/** The vertical extent of a box, in viewport pixels. */
export interface Span {
  top: number;
  bottom: number;
}

/**
 * The `scrollTop` that shows `target` inside `port`, with the least movement.
 * It is the CSSOM `block: "nearest"` rule of `scrollIntoView`, for one box:
 *
 * - The target shows, or it is taller than the port and covers both edges:
 *   no change.
 * - Top above the port and the target fits, or bottom below the port and the
 *   target is taller: align the top edges.
 * - Top above the port and the target is taller, or bottom below the port
 *   and the target fits: align the bottom edges.
 *
 * A target of the same height as the port counts as one that fits.
 */
export function nearestScrollTop(scrollTop: number, port: Span, target: Span): number {
  const taller = target.bottom - target.top > port.bottom - port.top;
  const above = target.top < port.top;
  const below = target.bottom > port.bottom;
  const alignTop = scrollTop + (target.top - port.top);
  const alignBottom = scrollTop + (target.bottom - port.bottom);
  if (above && below) return scrollTop;
  if (above) return taller ? alignBottom : alignTop;
  if (below) return taller ? alignTop : alignBottom;
  return scrollTop;
}

/** The part of an element that these functions read and write. */
export interface ScrollBox {
  scrollTop: number;
  scrollHeight: number;
  clientTop: number;
  clientHeight: number;
  getBoundingClientRect(): { top: number };
  scrollTo(options: { top: number; behavior?: ScrollBehavior }): void;
}

/** The visible part of a scroller, inside its border. */
function portOf(scroller: ScrollBox): Span {
  const top = scroller.getBoundingClientRect().top + scroller.clientTop;
  return { top, bottom: top + scroller.clientHeight };
}

/**
 * Scroll `scroller` so that `target` shows, with the least movement. No other
 * box moves. Nothing happens when either one is missing. `foot` is the height
 * at the bottom of the scroller that something floats over, so it does not show.
 */
export function revealWithin(
  scroller: ScrollBox | null | undefined,
  target: { getBoundingClientRect(): Span } | null | undefined,
  behavior: ScrollBehavior = "auto",
  foot = 0,
): void {
  if (!scroller || !target) return;
  const port = portOf(scroller);
  const seen = { top: port.top, bottom: port.bottom - foot };
  const top = nearestScrollTop(scroller.scrollTop, seen, target.getBoundingClientRect());
  if (top !== scroller.scrollTop) scroller.scrollTo({ top, behavior });
}

/**
 * Scroll `scroller` so that the top of `target` is at its top, as a link to an
 * anchor does. No other box moves. Nothing happens when either one is missing.
 * `head` is the space to leave above it, the `scroll-margin-top` of an anchor.
 */
export function scrollToStart(
  scroller: ScrollBox | null | undefined,
  target: { getBoundingClientRect(): Span } | null | undefined,
  behavior: ScrollBehavior = "auto",
  head = 0,
): void {
  if (!scroller || !target) return;
  const top = scroller.scrollTop + (target.getBoundingClientRect().top - portOf(scroller).top - head);
  if (top !== scroller.scrollTop) scroller.scrollTo({ top, behavior });
}

/** Scroll `scroller` to its end. No other box moves. */
export function scrollToEnd(
  scroller: ScrollBox | null | undefined,
  behavior: ScrollBehavior = "auto",
): void {
  if (!scroller) return;
  scroller.scrollTo({ top: scroller.scrollHeight, behavior });
}
