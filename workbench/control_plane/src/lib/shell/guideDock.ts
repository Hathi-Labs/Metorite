"use client";

/**
 * What the guide host reads off the page (GD-10b-2, GD-5b). The hooks live
 * apart from `GuideHost.tsx`, whose fence (`guide.test.ts`, F4) allows no timer
 * in that file, so that Escape stays one synchronous call.
 */

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

import { findAnchor, type Rect } from "./GuideSpotlight";

/** The desktop width from which the assistant dock sits beside the page (Tailwind `lg`). */
export const DOCK_BESIDE_MIN = 1024;

/**
 * The box of the assistant dock, for a step that points at the page, so the
 * dim leaves the dock clear (GD-10b-2). Null on a phone, below the desktop
 * width, for a `chat.*` anchor, and while the dock is shut. A short poll
 * reads it again, because the dock opens and slides with no DOM event.
 */
export function useDockRect(enabled: boolean): Rect | null {
  const [rect, setRect] = useState<Rect | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const read = () => {
      const el = window.innerWidth >= DOCK_BESIDE_MIN ? findAnchor("chat.panel") : null;
      const r = el ? el.getBoundingClientRect() : null;
      setRect((v) =>
        v && r && v.left === r.left && v.top === r.top && v.width === r.width && v.height === r.height ? v : r,
      );
    };
    // The first read runs in a timer, so no state is set in the body of the effect.
    const first = window.setTimeout(read, 0);
    const t = window.setInterval(read, 250);
    window.addEventListener("resize", read);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(t);
      window.removeEventListener("resize", read);
    };
  }, [enabled]);
  return enabled ? rect : null;
}

/**
 * The box of the dialog that holds the anchor, or null. The tour card sits
 * beside or below the whole dialog, so it never covers a field that the member
 * is about to fill. The ring still sits on the anchor.
 */
export function useAnchorDialogRect(anchor: string | null, rect: Rect | null): Rect | null {
  const [box, setBox] = useState<Rect | null>(null);
  useEffect(() => {
    // A timer, so no state is set in the body of the effect.
    const t = window.setTimeout(() => {
      const el = anchor && rect ? findAnchor(anchor) : null;
      const d = el?.closest('[role="dialog"]') ?? null;
      setBox(d ? d.getBoundingClientRect() : null);
    }, 0);
    return () => window.clearTimeout(t);
  }, [anchor, rect]);
  return box;
}

/**
 * Whether a part is on the page now. A step names a second part this way
 * (`also`, GD-5b), because the Get started steps can be hidden, done or late.
 * The first read is in the render, so a screen reader hears one line and not
 * two. The same short poll as `useDockRect` sees the part come and go.
 */
export function useAnchorShown(anchor: string | null): boolean {
  const subscribe = useCallback(
    (changed: () => void) => {
      if (!anchor) return () => {};
      const t = window.setInterval(changed, 250);
      return () => window.clearInterval(t);
    },
    [anchor],
  );
  return useSyncExternalStore(
    subscribe,
    () => anchor !== null && findAnchor(anchor) !== null,
    () => false,
  );
}
