/**
 * Land on an anchor of a section that draws after a read (task 7135).
 *
 * A link such as `/people/me#notifications-on-this-device` arrives before the
 * section exists, so the browser finds nothing. The section calls this hook
 * with `ready` true once it draws. When the address holds its id, the hook puts
 * the section at the top of its own scroller and gives it the focus.
 *
 * Other sections of the page may draw later and push it away. So the hook
 * aligns it again on each change of the page, for a short time. A key, a press,
 * a wheel or a touch of the member ends that at once.
 *
 * The section needs `id` and `tabIndex={-1}`. Fence: `revealOnHash.test.ts`.
 */
import { useEffect } from "react";

import { prefersReducedMotion, scrollBehaviorFor, scrollerOf } from "@/lib/shell/GuideSpotlight";

import { scrollToStart } from "./scrollWithin";

/** How long a later draw of the page may move the anchor back. */
export const SETTLE_MS = 10_000;
const MEMBER_ACTS = ["keydown", "pointerdown", "wheel", "touchstart"] as const;

/** Show `id` if the address asks for it. Returns the remover. */
export function revealOnHash(id: string, win: Window, doc: Document): () => void {
  const el = win.location.hash === `#${id}` ? doc.getElementById(id) : null;
  if (!el) return () => {};
  // The space that the section asks for, so its focus ring shows below the header.
  const head = Number.parseFloat(win.getComputedStyle?.(el)?.scrollMarginTop ?? "") || 0;
  const align = (behavior: ScrollBehavior) => scrollToStart(scrollerOf(el), el, behavior, head);
  el.focus({ preventScroll: true });
  align(scrollBehaviorFor(prefersReducedMotion(win)));
  let watch: MutationObserver | null = null;
  const stop = () => {
    watch?.disconnect();
    watch = null;
    for (const act of MEMBER_ACTS) win.removeEventListener(act, stop, true);
  };
  if (typeof MutationObserver !== "undefined") {
    watch = new MutationObserver(() => align("auto"));
    watch.observe(doc.body, { childList: true, subtree: true });
  }
  for (const act of MEMBER_ACTS) win.addEventListener(act, stop, true);
  const timer = win.setTimeout(stop, SETTLE_MS);
  return () => {
    win.clearTimeout(timer);
    stop();
  };
}

/** `revealOnHash`, once the section draws. */
export function useRevealOnHash(id: string, ready: boolean): void {
  useEffect(() => (ready ? revealOnHash(id, window, document) : undefined), [id, ready]);
}
