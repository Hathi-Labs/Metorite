"use client";

/**
 * A popover panel that hangs off a trigger and is clipped by nothing.
 *
 * ## Why this exists
 *
 * An absolutely positioned panel is clipped by the nearest ancestor that is
 * not `overflow: visible`. Three surfaces in this app put a picker inside
 * exactly such a box:
 *
 * * `Modal.tsx`'s body is `overflow-hidden` — the Move dialog's project
 *   picker drew SIX options in the DOM and showed two.
 * * The task panel's body scrolls — the tag picker's list spanned y486–615
 *   inside a container ending at y552, so 63px of it, including the
 *   "Create" row, was simply not there.
 * * The board's columns scroll, and a table's body scrolls.
 *
 * Every one of those reads as "the dropdown does not work", and every one is
 * invisible to a test that asks whether the options are in the DOM — they
 * all are. Both were reported by the owner rather than caught, on
 * 2026-09-20.
 *
 * A native `<select>` never had this problem, because the browser draws its
 * list outside the page entirely. That is the one thing the platform widget
 * was better at, and this is the price of replacing it.
 *
 * ## What it does
 *
 * Renders `children` into `document.body` at `position: fixed`, measured
 * from `anchor`, flipping above when there is no room below, and
 * re-measuring on scroll and resize. Scroll is watched in the CAPTURE phase
 * because the element that scrolls — a dialog body, a panel, a column — is
 * not an ancestor of the portalled node and its events never bubble to
 * `window`.
 *
 * ⚠️ **It carries `PREVENT_OUTSIDE_CLICK`, and that is not optional.** A
 * portalled child is, by containment, OUTSIDE the popover that raised it, so
 * a dismiss-on-outside-click handler walking up from a clicked option would
 * never meet the trigger and would close the panel before the click landed.
 * `lib/outsideClick.ts` defines the marker for exactly this case and said so
 * for a month before anything used it.
 *
 * ⚠️ **Re-measuring, not closing, on scroll.** These live inside dialogs and
 * panels whose bodies scroll. A list that vanishes when the member nudges
 * the wheel reads as a crash.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { PREVENT_OUTSIDE_CLICK } from "@/lib/outsideClick";
import { closeFocus, openFocus, trapTab } from "@/lib/panelFocus";

/**
 * What a panel can hang from: an element, or anything that can say where it
 * is. A point (a right-click) is a zero-size box, so a context menu can raise
 * a panel where the pointer was.
 */
export interface PanelAnchor {
  getBoundingClientRect(): {
    left: number;
    right: number;
    top: number;
    bottom: number;
    width: number;
  };
}

/** A zero-size anchor at a point on screen, such as where a right-click was. */
export function pointAnchor(x: number, y: number): PanelAnchor {
  return {
    getBoundingClientRect: () => ({ left: x, right: x, top: y, bottom: y, width: 0 }),
  };
}

/**
 * The paint layer.
 *
 * - `popover` (the default) is `z-[60]`, above a `Modal` at `z-50`.
 * - `top` is `z-[90]`, for a panel raised from inside a hand-rolled overlay
 *   that paints above `z-50`. My Tasks' `TaskFocusModal` is `z-[15]`, so a
 *   `popover` panel opened from a focused task drew BEHIND it. `top` stays
 *   under `Modal`'s `alert` (`z-[100]`), so a confirmation still wins.
 * - `guide` is `z-[98]`, for the guided tour only (MOB-9). It paints over the
 *   phone's bottom bar (`z-[96]`), because the tour dims the bar and rings
 *   its Ask tab. Still under `alert`.
 */
export type PanelLayer = "popover" | "top" | "guide";

export const PANEL_LAYERS: Record<PanelLayer, string> = {
  popover: "z-[60]",
  top: "z-[90]",
  guide: "z-[98]",
};

/**
 * What the panel IS, which decides its surface.
 *
 * - `panel` (the default) is a popover a member works in: the card surface,
 *   a scroll, and the `PREVENT_OUTSIDE_CLICK` marker.
 * - `tip` is a hint that only shows text (`OverflowTip`). It draws the dark
 *   `--tooltip` surface, it takes no pointer, and it carries NO marker. A
 *   tip is not a popup a click can land in, and the marker would tell
 *   `InfoTip`'s Escape rule that another popup is open.
 */
export type PanelVariant = "panel" | "tip";

/** The surface classes of each variant. Exported for the markup test. */
export const PANEL_SURFACES: Record<PanelVariant, string> = {
  panel:
    "overflow-y-auto rounded-md border border-border bg-card shadow-md glass:rounded-2xl glass:border-transparent glass:glass-menu",
  tip: "pointer-events-none rounded-md bg-tooltip text-tooltip-foreground shadow-md",
};

export interface AnchoredPanelProps {
  /** The element (or box) the panel hangs from. */
  anchor: PanelAnchor | null;
  open: boolean;
  children: React.ReactNode;
  /**
   * How tall the panel may get, in px. Used to decide whether it flips above
   * the anchor, so it should match the panel's own `max-height`.
   */
  maxHeight?: number;
  className?: string;
  /** Forwarded to the portalled element — a `role`, an `id`, a label. */
  panelProps?: React.HTMLAttributes<HTMLDivElement> & Record<string, unknown>;
  /**
   * Which edge of the anchor the panel lines up with. `start` (the default)
   * hangs it from the anchor's left edge. `end` hangs it from the right edge,
   * for a trigger near the right of the screen, where a wider panel hung from
   * the left edge runs off the window (the S6g capture chip at 768px).
   */
  align?: "start" | "end";
  /** Which layer it paints on. See {@link PanelLayer}. */
  layer?: PanelLayer;
  /** What the panel is. See {@link PanelVariant}. */
  variant?: PanelVariant;
  /**
   * Hold the keyboard focus in the panel while it is open (task 4909). On
   * open the focus moves in, Tab wraps inside, and on close the focus goes
   * back to the trigger. `lib/panelFocus.ts` holds the rules.
   *
   * Off by default, on purpose. Most callers move the focus themselves: a
   * combobox keeps it in its field, a menu runs its own arrow keys. Set it
   * for a panel of plain buttons that does no focus work of its own, such as
   * the CRM's Board options.
   */
  containFocus?: boolean;
  /**
   * The lowest edge the panel may reach, in px from the window top, read at
   * each measure. A panel inside a dialog sets it to the top of the dialog's
   * footer, so the list opens upward or scrolls and never covers a button.
   */
  limit?: () => number | null;
}

/** Where the panel sits, measured from the anchor's box. Pure, so it is testable. */
export interface PanelBox {
  left: number;
  right: number;
  /**
   * Below the anchor: the panel's top edge. Above it: the HIGHEST the panel's
   * top may reach, which a full-height panel uses. The style pins a flipped
   * panel by `bottom`, so a short one does not sit at this line.
   */
  top: number;
  /**
   * Set when the panel opens ABOVE the anchor: its bottom edge, measured from
   * the window's bottom, 2px clear of the anchor. `null` when it opens below.
   */
  bottom: number | null;
  width: number;
  /**
   * The tallest the panel may be on the side it opens to, 8px clear of the
   * window edge. On a short window this is less than `maxHeight`, and the
   * panel scrolls inside instead of running off the window.
   */
  height: number;
}

/**
 * The top edge of the phone's bottom bar, or null when no bar shows. The bar
 * paints above every panel (`LAYER_CLASS.bottomNav`), so a panel that opens
 * downward must end above it (MOB-9). The phone layout sets `data-phone-nav`
 * on <html>, and the bar wears `data-phone-nav-bar`.
 */
export function phoneBarTop(doc: Document = document): number | null {
  if (!doc.documentElement.hasAttribute("data-phone-nav")) return null;
  const bar = doc.querySelector("[data-phone-nav-bar]");
  return bar ? bar.getBoundingClientRect().top : null;
}

export function panelBox(
  rect: { left: number; right: number; top: number; bottom: number; width: number },
  /**
   * `floor` is the lowest edge a panel may reach, when that is above the
   * window's foot: on a phone, the top edge of the bottom bar (MOB-9). The
   * room below the anchor ends there. A flipped panel still hangs from the
   * window's real bottom, so `height` stays the window's.
   */
  viewport: { width: number; height: number; floor?: number },
  maxHeight: number,
): PanelBox {
  const below = Math.min(viewport.height, viewport.floor ?? viewport.height) - rect.bottom;
  const up = below < maxHeight && rect.top > below;
  const room = (up ? rect.top : below) - 2 - 8;
  const height = Math.max(0, Math.min(maxHeight, room));
  return {
    left: rect.left,
    right: viewport.width - rect.right,
    // Never off the top either: a flipped panel taller than the space above
    // it is the same defect upside down.
    top: up ? Math.max(8, rect.top - height - 2) : rect.bottom + 2,
    // ⚠️ A flipped panel hangs from its BOTTOM edge (2026-10-25, Metorite
    // #412). `top` above assumes the panel is `height` tall, which is the
    // most it MAY take. A 120px tip with a 480px limit then opened 360px
    // above its icon, at the top of the Statuses dialog. Pinning the bottom
    // puts any height right on the anchor, with no measure after render.
    bottom: up ? viewport.height - rect.top + 2 : null,
    width: rect.width,
    height,
  };
}

/**
 * How a panel that runs off the window gets back inside (task 4735).
 *
 * `pin` names the window edge the panel then hangs from, 8px clear.
 * `maxWidth` is the panel's measured width, and never more than the window
 * less 16px. So a caller's own max width still holds, and a long label in a
 * `truncate` span gets cut while a `shrink-0` hint beside it stays.
 */
export interface PanelFit {
  pin: "left" | "right";
  maxWidth: number;
}

/** The gap between a pinned panel and the window edge, in px. */
const EDGE = 8;

/**
 * Does the panel, as drawn, run off the window? Null when it is inside, so a
 * panel that fits keeps the style it always had. Pure, so it is testable.
 */
export function panelFit(
  measured: { left: number; right: number; width: number },
  viewportWidth: number,
): PanelFit | null {
  if (measured.left >= 0 && measured.right <= viewportWidth) return null;
  return {
    pin: measured.right > viewportWidth ? "right" : "left",
    maxWidth: Math.max(0, Math.min(measured.width, viewportWidth - 2 * EDGE)),
  };
}

/** The portalled element's style. `start` hangs from the left edge. */
export function panelStyle(
  box: PanelBox,
  align: "start" | "end",
  maxHeight: number,
  fit: PanelFit | null = null,
): React.CSSProperties {
  const vertical = {
    ...(box.bottom === null ? { top: box.top } : { bottom: box.bottom }),
    maxHeight: Math.min(maxHeight, box.height),
  };
  if (fit) {
    return {
      ...(fit.pin === "right" ? { right: EDGE } : { left: EDGE }),
      ...vertical,
      // ⚠️ CSS lets `min-width` beat `max-width`. A trigger wider than the
      // room would push the panel off the window again.
      minWidth: Math.min(box.width, fit.maxWidth),
      maxWidth: fit.maxWidth,
    };
  }
  return {
    ...(align === "end" ? { right: box.right } : { left: box.left }),
    ...vertical,
    minWidth: box.width,
  };
}

/**
 * What a fit was measured against. A new key means a new measure. The
 * window's width is in it too, because `right` is measured from that edge.
 */
function fitKey(box: PanelBox): string {
  return `${box.left}:${box.right}:${box.width}`;
}

export function AnchoredPanel({
  anchor,
  open,
  children,
  maxHeight = 256,
  className = "",
  panelProps,
  align = "start",
  layer = "popover",
  variant = "panel",
  containFocus = false,
  limit,
}: AnchoredPanelProps) {
  const [box, setBox] = useState<PanelBox | null>(null);
  const panel = useRef<HTMLDivElement | null>(null);
  // `containFocus` (task 4909): the element that had the focus when the panel
  // opened, and the panel node that took it. The node is kept apart from
  // `panel`, because React clears that ref before the close runs.
  const opener = useRef<HTMLElement | null>(null);
  const held = useRef<HTMLDivElement | null>(null);
  const shown = open && box !== null;
  const [fit, setFit] = useState<{ key: string; fit: PanelFit } | null>(null);
  // A fit holds only for the anchor box it was measured against.
  const applied = box && fit && fit.key === fitKey(box) ? fit.fit : null;

  const place = useCallback(() => {
    if (!anchor) return;
    const view = { width: window.innerWidth, height: window.innerHeight, floor: phoneBarTop() ?? undefined };
    const lowest = limit?.() ?? null;
    if (lowest !== null) view.floor = Math.min(view.floor ?? view.height, lowest);
    setBox(panelBox(anchor.getBoundingClientRect(), view, maxHeight));
  }, [anchor, maxHeight, limit]);

  useLayoutEffect(() => {
    if (!open) return;
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [open, place]);

  // `open && box` rather than `open`: rendering before the first measurement
  // would flash the panel at the top-left corner of the window.
  useEffect(() => {
    if (!open) setBox(null);
  }, [open]);

  useLayoutEffect(() => {
    // Task 4735: measure the panel as drawn, before paint. One that runs
    // off the window hangs from that window edge, and no wider than the
    // window. A fit stays while the anchor's left, right and width stay, so
    // a scroll does not drop it. A new box drops it, and this measures the
    // panel again as it hangs from the anchor.
    const node = panel.current;
    if (!box || !node || applied) return;
    const next = panelFit(node.getBoundingClientRect(), window.innerWidth);
    if (next) setFit({ key: fitKey(box), fit: next });
  }, [box, applied]);

  // `containFocus`, rule 3 (`lib/panelFocus.ts`). Note the opener as the panel
  // opens, before the panel draws, and give the focus back as it closes.
  useLayoutEffect(() => {
    if (!containFocus || !open) return;
    const active = document.activeElement;
    opener.current = active instanceof HTMLElement && active !== document.body ? active : null;
    return () => {
      const now = document.activeElement;
      const lost = !now || now === document.body || (held.current?.contains(now) ?? false);
      const back = closeFocus(opener.current, lost);
      opener.current = null;
      held.current = null;
      back?.focus({ preventScroll: true });
    };
  }, [containFocus, open]);

  // `containFocus`, rule 1. The panel draws only once it has a box.
  useEffect(() => {
    const node = panel.current;
    if (!containFocus || !shown || !node) return;
    held.current = node;
    openFocus(node, document.activeElement)?.focus({ preventScroll: true });
  }, [containFocus, shown]);

  if (!open || !box) return null;

  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    panelProps?.onKeyDown?.(event);
    // `containFocus`, rule 2: Tab wraps inside the panel.
    if (!containFocus || event.defaultPrevented) return;
    if (trapTab(event, event.currentTarget, document.activeElement)) event.preventDefault();
  };

  return createPortal(
    <div
      {...panelProps}
      {...(variant === "panel" ? { [PREVENT_OUTSIDE_CLICK]: "" } : {})}
      {...(containFocus ? { tabIndex: -1, onKeyDown } : {})}
      ref={panel}
      style={panelStyle(box, align, maxHeight, applied)}
      className={`fixed ${PANEL_LAYERS[layer]} ${PANEL_SURFACES[variant]} ${className}`}
    >
      {children}
    </div>,
    document.body,
  );
}

export default AnchoredPanel;
