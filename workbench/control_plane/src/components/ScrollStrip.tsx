"use client";

/**
 * ScrollStrip — one line of chips that never wraps, never shows a scrollbar,
 * and still lets every member reach every chip.
 *
 * The rules and the arithmetic are in `src/lib/scrollStrip.ts`. This file is
 * the DOM half:
 *
 *   • a fade on each edge that has chips behind it;
 *   • an arrow on that edge, which pages by whole chips (desktop only — a
 *     coarse pointer swipes, and an arrow there only takes width);
 *   • a vertical wheel over the row moves it sideways, until the end;
 *   • the chip named by `revealKey`, or the chip that takes focus, scrolls
 *     clear of the arrows. It stays clear when the row gets narrower.
 *
 * Children are the chips, one element each. The strip measures them with
 * `offsetLeft`, so the scroller is `relative` and is their offset parent.
 */

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import Button from "@/components/ui/Button";
import {
  EDGE_ALLOWANCE,
  edgeMask,
  hiddenEdges,
  onNarrower,
  pageTarget,
  wheelToRow,
  type Span,
} from "@/lib/scrollStrip";

const NONE = { start: false, end: false };

function motion(): ScrollBehavior {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth";
  } catch {
    return "auto";
  }
}

export default function ScrollStrip({
  children,
  label,
  revealKey,
  className = "",
}: {
  children: ReactNode;
  /** Names the row for a screen reader, such as "Quick filters". */
  label: string;
  /**
   * Change this to bring the selected chip (`aria-pressed="true"`) into view.
   * A chip turned on from somewhere else, such as a search pill, must not stay
   * hidden behind the edge.
   */
  revealKey?: string;
  /** Layout only: padding and gap of the row. */
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState(NONE);

  const measure = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const next = hiddenEdges(el.scrollLeft, el.clientWidth, el.scrollWidth);
    setEdges((prev) =>
      prev.start === next.start && prev.end === next.end ? prev : next,
    );
  }, []);

  // Scroll, a resize of the row, and a chip arriving, leaving or changing
  // width all move the edges.
  // ⚠️ The row is `flex-1 min-w-0`, so its own box does not follow its
  // content. A pill that goes bold when active, or a web font that swaps in,
  // widens the content and not the box. So each CHIP is observed too, and a
  // new chip is observed when it arrives.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    measure();
    el.addEventListener("scroll", measure, { passive: true });
    const ro = new ResizeObserver(measure);
    const watchChips = () => {
      ro.observe(el);
      for (const c of Array.from(el.children)) ro.observe(c);
    };
    watchChips();
    const mo = new MutationObserver(() => {
      watchChips();
      measure();
    });
    mo.observe(el, { childList: true, subtree: true, characterData: true });
    return () => {
      el.removeEventListener("scroll", measure);
      ro.disconnect();
      mo.disconnect();
    };
  }, [measure]);

  // ⚠️ Not React's onWheel. React registers wheel as passive, and a passive
  // listener cannot call preventDefault, so the page would scroll as well.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      // Ctrl+wheel and a trackpad pinch arrive as a wheel with ctrlKey. That
      // is the page zoom, and the row must not take it.
      if (e.ctrlKey) return;
      const now = hiddenEdges(el.scrollLeft, el.clientWidth, el.scrollWidth);
      const dx = wheelToRow(e.deltaX, e.deltaY, now);
      if (dx === 0) return;
      e.preventDefault();
      el.scrollLeft += dx;
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const spans = (): Span[] => {
    const el = ref.current;
    if (!el) return [];
    return Array.from(el.children).map((c) => {
      const h = c as HTMLElement;
      return { left: h.offsetLeft, right: h.offsetLeft + h.offsetWidth };
    });
  };

  const page = (dir: 1 | -1) => {
    const el = ref.current;
    if (!el) return;
    const left = pageTarget(
      dir,
      el.scrollLeft,
      el.clientWidth,
      el.scrollWidth,
      spans(),
    );
    el.scrollTo({ left, behavior: motion() });
  };

  /** Scroll `chip` clear of the arrows, if it is not already. */
  const reveal = useCallback((chip: HTMLElement) => {
    const el = ref.current;
    if (!el || chip.parentElement !== el) return;
    const left = chip.offsetLeft;
    const right = left + chip.offsetWidth;
    const view = el.scrollLeft;
    if (left < view + EDGE_ALLOWANCE) {
      el.scrollTo({
        left: Math.max(0, left - EDGE_ALLOWANCE),
        behavior: motion(),
      });
    } else if (right > view + el.clientWidth - EDGE_ALLOWANCE) {
      el.scrollTo({
        left: right - el.clientWidth + EDGE_ALLOWANCE,
        behavior: motion(),
      });
    }
  }, []);

  // ⚠️ Reveal the chip that TURNED ON, never the first chip that is on.
  // Filters combine, so two chips on is normal. Revealing the first one sent
  // the row back to the start, away from the chip the member had just
  // clicked. A chip turning off reveals nothing.
  const pressedRef = useRef<Set<Element>>(new Set());
  useEffect(() => {
    if (revealKey === undefined) return;
    const now = Array.from(
      ref.current?.querySelectorAll<HTMLElement>(
        ':scope > [aria-pressed="true"]',
      ) ?? [],
    );
    const added = now.find((c) => !pressedRef.current.has(c));
    pressedRef.current = new Set(now);
    if (added) reveal(added);
  }, [revealKey, reveal]);

  // A control that arrives beside the row makes it narrower, and the selected
  // chip must not go behind it. With two chips on, no one chip is the one.
  useEffect(() => {
    const el = ref.current;
    if (!el || revealKey === undefined) return;
    return onNarrower(el, () => {
      const on = el.querySelectorAll<HTMLElement>(':scope > [aria-pressed="true"]');
      if (on.length === 1) reveal(on[0]);
    });
  }, [revealKey, reveal]);

  const mask = edgeMask(edges);
  return (
    <div className="relative flex min-w-0 flex-1 items-center">
      <div
        ref={ref}
        role="group"
        aria-label={label}
        onFocus={(e) => reveal(e.target as HTMLElement)}
        style={mask ? { maskImage: mask, WebkitMaskImage: mask } : undefined}
        className={`scrollbar-hide relative flex min-w-0 flex-1 items-center overflow-x-auto overscroll-x-contain ${className}`}
      >
        {children}
      </div>
      {/* The arrows are a mouse aid. A keyboard member tabs along the chips,
          and each chip scrolls itself clear on focus, so the arrows stay out
          of the tab order. */}
      {/* ⚠️ The wrapper is positioned, not the Button. `.cc-control` sets
          `position: relative`, which beats Tailwind's `absolute`, and both
          arrows then sat side by side at the right end, in the flow. */}
      {edges.start && (
        <span className="absolute inset-y-0 left-0 flex items-center pointer-coarse:hidden">
          {/* An opaque disc, so the chips under the fade do not show through. */}
          <span className="rounded-full bg-card">
            <Button
              variant="secondary"
              size="icon-xs"
              radius="keep"
              icon="ChevronLeft"
              tabIndex={-1}
              aria-label={`${label}: show earlier`}
              title="Show earlier"
              data-strip-arrow="start"
              onClick={() => page(-1)}
              className="rounded-full shadow-sm"
            />
          </span>
        </span>
      )}
      {edges.end && (
        <span className="absolute inset-y-0 right-0 flex items-center pointer-coarse:hidden">
          {/* An opaque disc, so the chips under the fade do not show through. */}
          <span className="rounded-full bg-card">
            <Button
              variant="secondary"
              size="icon-xs"
              radius="keep"
              icon="ChevronRight"
              tabIndex={-1}
              aria-label={`${label}: show more`}
              title="Show more"
              data-strip-arrow="end"
              onClick={() => page(1)}
              className="rounded-full shadow-sm"
            />
          </span>
        </span>
      )}
    </div>
  );
}
