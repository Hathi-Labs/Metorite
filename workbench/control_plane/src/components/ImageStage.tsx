"use client";

/**
 * ImageStage — the ONE picture viewer body (task 6230).
 *
 * The task pictures (`app/projects/components/AttachmentViewer.tsx`) and the
 * chat pictures (`ArtifactViewerModal.tsx`) both draw their picture here. A
 * second viewer would be a second seam, so there is none.
 *
 * ## What a member can do
 *
 * - The picture opens at "fit": the whole picture, never cropped.
 * - `+` and `−` zoom by 25%. Ctrl plus the wheel zooms too, and so does a
 *   pinch (a trackpad pinch arrives as Ctrl plus the wheel).
 * - A double-click or a double-tap goes between fit and 100%.
 * - A drag pans a zoomed picture. A swipe, the arrow keys and Back and Next
 *   move between the pictures of one set when it has two or more.
 * - The zoom shows as a percent of the picture's own size.
 *
 * ## How the zoom is drawn
 *
 * At fit the picture is plain CSS (`object-contain` in the box), so it needs
 * no measure and the first paint is right. When a member zooms, the picture
 * takes an explicit width from its own pixel size, and the box scrolls. A
 * drag moves that scroll. The scale of fit is READ from the drawn picture, so
 * `+` from fit starts at what the member sees.
 */

import { useEffect, useLayoutEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";

/** What the stage needs of a picture. A task attachment and a chat file both fit. */
export interface StageImage {
  attachment_id: string;
  name: string;
  url: string;
}

/** The picture before and after `file` in `siblings`, or `null` at an end. */
export function neighbours<T extends { attachment_id: string }>(
  file: T,
  siblings: readonly T[] | undefined,
): { index: number; total: number; prev: T | null; next: T | null } {
  const list = siblings ?? [];
  const index = list.findIndex((f) => f.attachment_id === file.attachment_id);
  if (index < 0 || list.length < 2) return { index: 0, total: 1, prev: null, next: null };
  return {
    index,
    total: list.length,
    prev: index > 0 ? list[index - 1] : null,
    next: index < list.length - 1 ? list[index + 1] : null,
  };
}

/** A swipe must go this far sideways, and more sideways than down. */
export const SWIPE_MIN_PX = 50;
/** One press of + or −, and one notch of Ctrl plus the wheel. */
export const ZOOM_STEP = 1.25;
export const ZOOM_MIN = 0.1;
export const ZOOM_MAX = 8;

/** The next zoom level, kept inside the range. */
export function clampZoom(scale: number): number {
  return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, scale));
}

/** The percent text of a scale: `1.25` reads `125%`. */
export function percentText(scale: number): string {
  return `${Math.round(scale * 100)}%`;
}

/**
 * The scale that `object-contain` draws a picture at: the box is wider or taller
 * than the picture, so the smaller of the two ratios is the real one. `0` when
 * the picture or its box has no size yet.
 */
export function containScale(el: HTMLImageElement): number {
  if (el.naturalWidth <= 0 || el.naturalHeight <= 0 || el.clientWidth <= 0 || el.clientHeight <= 0) return 0;
  return Math.min(el.clientWidth / el.naturalWidth, el.clientHeight / el.naturalHeight);
}

export function ImageStage<T extends StageImage>({
  file,
  prev,
  next,
  onNavigate,
}: {
  file: T;
  prev: T | null;
  next: T | null;
  onNavigate?: (file: T) => void;
}) {
  /** `null` is fit. A number is the scale against the picture's own size. */
  const [zoom, setZoom] = useState<number | null>(null);
  const [shownId, setShownId] = useState(file.attachment_id);
  // The scale that fit draws at, for the percent text before any zoom.
  const [fitScale, setFitScale] = useState(1);
  const [natural, setNatural] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  // A new picture opens fitted. Set during render, as `Modal` does.
  if (shownId !== file.attachment_id) {
    setShownId(file.attachment_id);
    setZoom(null);
    setNatural({ w: 0, h: 0 });
  }
  const go = (to: T | null) => {
    if (to && onNavigate) onNavigate(to);
  };
  const box = useRef<HTMLDivElement | null>(null);
  const img = useRef<HTMLImageElement | null>(null);
  const zoomed = zoom !== null;
  const live = useRef({ prev, next, onNavigate, zoomed, zoom, fitScale });
  // Keep the centre of the view fixed while the scale changes.
  const anchor = useRef<{ fx: number; fy: number } | null>(null);

  /** The scale on screen now: the zoom, or what fit draws. */
  const currentScale = () => {
    const { zoom: z } = live.current;
    if (z !== null) return z;
    const el = img.current;
    const drawn = el ? containScale(el) : 0;
    return drawn > 0 ? drawn : live.current.fitScale || 1;
  };

  const rememberCentre = () => {
    const el = box.current;
    if (!el || el.scrollWidth <= 0 || el.scrollHeight <= 0) {
      anchor.current = null;
      return;
    }
    anchor.current = {
      fx: (el.scrollLeft + el.clientWidth / 2) / el.scrollWidth,
      fy: (el.scrollTop + el.clientHeight / 2) / el.scrollHeight,
    };
  };

  const zoomTo = (scale: number) => {
    rememberCentre();
    setZoom(clampZoom(scale));
  };
  const zoomBy = (factor: number) => zoomTo(currentScale() * factor);
  const toggle = () => {
    if (live.current.zoom === null) {
      anchor.current = null;
      setZoom(1);
    } else {
      anchor.current = null;
      setZoom(null);
    }
  };
  const liveActions = useRef({ zoomBy, toggle });
  // Refresh both after each render, so the key, wheel and pointer handlers read the latest.
  useEffect(() => {
    live.current = { prev, next, onNavigate, zoomed, zoom, fitScale };
    liveActions.current = { zoomBy, toggle };
  });

  useLayoutEffect(() => {
    const el = box.current;
    const a = anchor.current;
    if (!el || !a) return;
    el.scrollLeft = a.fx * el.scrollWidth - el.clientWidth / 2;
    el.scrollTop = a.fy * el.scrollHeight - el.clientHeight / 2;
    anchor.current = null;
  }, [zoom]);

  // Keys: arrows move between pictures at fit, and + and − zoom.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target;
      if (t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "+" || e.key === "=") {
        e.preventDefault();
        liveActions.current.zoomBy(ZOOM_STEP);
        return;
      }
      if (e.key === "-" || e.key === "_") {
        e.preventDefault();
        liveActions.current.zoomBy(1 / ZOOM_STEP);
        return;
      }
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const { prev: p, next: n, onNavigate: nav, zoomed: isZoomed } = live.current;
      // Zoomed, the arrow keys scroll the picture.
      if (isZoomed) return;
      const to = e.key === "ArrowLeft" ? p : n;
      if (to && nav) {
        e.preventDefault();
        nav(to);
      }
    };
    // Capture phase: the dialog may stop a key before it reaches the window.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  // Ctrl plus the wheel zooms. The listener is not passive, so the page does not zoom too.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      liveActions.current.zoomBy(e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  // Pointers: one finger or the mouse drags, two fingers pinch.
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{ dist: number; scale: number } | null>(null);
  const moved = useRef(false);
  const dist = () => {
    const [a, b] = [...pointers.current.values()];
    return a && b ? Math.hypot(a.x - b.x, a.y - b.y) : 0;
  };
  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    moved.current = false;
    if (pointers.current.size === 2) gesture.current = { dist: dist(), scale: currentScale() };
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const was = pointers.current.get(e.pointerId);
    if (!was) return;
    // The button came up outside the box, so the drag is over.
    if (e.pointerType === "mouse" && e.buttons === 0) {
      pointers.current.delete(e.pointerId);
      return;
    }
    const now = { x: e.clientX, y: e.clientY };
    pointers.current.set(e.pointerId, now);
    const el = box.current;
    if (pointers.current.size === 2 && gesture.current && gesture.current.dist > 0) {
      moved.current = true;
      zoomTo(gesture.current.scale * (dist() / gesture.current.dist));
      return;
    }
    if (pointers.current.size === 1 && live.current.zoomed && el) {
      const dx = now.x - was.x;
      const dy = now.y - was.y;
      if (Math.abs(dx) + Math.abs(dy) > 0) moved.current = true;
      el.scrollLeft -= dx;
      el.scrollTop -= dy;
    }
  };
  const onPointerEnd = (e: React.PointerEvent<HTMLDivElement>) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) gesture.current = null;
  };
  const start = useRef<{ x: number; y: number } | null>(null);
  const percent = percentText(zoom ?? fitScale);

  const style: React.CSSProperties | undefined =
    zoom !== null && natural.w > 0 ? { width: natural.w * zoom, height: natural.h * zoom } : undefined;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col" data-image-stage={file.attachment_id}>
      <div
        ref={box}
        className={`flex min-h-0 flex-1 touch-none p-3 ${zoomed ? "overflow-auto cursor-grab active:cursor-grabbing" : "overflow-hidden"}`}
        data-image-box
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerEnd}
        onPointerCancel={onPointerEnd}
        onDoubleClick={toggle}
        onTouchStart={(e) => {
          const t = e.touches[0];
          start.current = t && e.touches.length === 1 ? { x: t.clientX, y: t.clientY } : null;
        }}
        onTouchEnd={(e) => {
          const from = start.current;
          const t = e.changedTouches[0];
          start.current = null;
          if (!from || !t || zoomed || moved.current) return;
          const dx = t.clientX - from.x;
          const dy = t.clientY - from.y;
          if (Math.abs(dx) < SWIPE_MIN_PX || Math.abs(dx) < Math.abs(dy)) return;
          go(dx < 0 ? next : prev);
        }}
      >
        {/* `object-contain` fits the whole picture and never crops it. Zoomed, the picture
            takes its own size times the zoom, and `m-auto` centres it until it overflows. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          ref={img}
          src={file.url}
          alt={file.name}
          draggable={false}
          data-image-zoom={zoomed ? "full" : "fit"}
          style={style}
          className={
            zoomed
              ? "m-auto max-w-none shrink-0 select-none rounded-md border border-border"
              : "mx-auto h-full w-full cursor-zoom-in select-none rounded-md border border-border object-contain"
          }
          onLoad={(e) => {
            const el = e.currentTarget;
            setNatural({ w: el.naturalWidth, h: el.naturalHeight });
            const drawn = containScale(el);
            if (drawn > 0) setFitScale(drawn);
          }}
        />
      </div>
      <div
        className="absolute right-3 top-3 flex items-center gap-1 rounded-lg border border-border bg-card/90 p-1 shadow-sm"
        role="group"
        aria-label="Zoom"
        data-image-toolbar
        // A press here must not start a drag or a double-click toggle in the box below.
        onPointerDown={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
      >
        <Button
          variant="ghost"
          size="icon-sm"
          icon="Minus"
          aria-label="Zoom out"
          title="Zoom out (−)"
          disabled={(zoom ?? fitScale) <= ZOOM_MIN}
          onClick={() => zoomBy(1 / ZOOM_STEP)}
          data-image-zoom-out
        />
        <span className="min-w-[3.25rem] text-center text-xs tabular-nums text-muted-foreground" data-image-percent aria-live="polite">
          {percent}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          icon="Plus"
          aria-label="Zoom in"
          title="Zoom in (+)"
          disabled={(zoom ?? fitScale) >= ZOOM_MAX}
          onClick={() => zoomBy(ZOOM_STEP)}
          data-image-zoom-in
        />
        <Button
          variant="ghost"
          size="sm"
          onClick={toggle}
          aria-label={zoomed ? "Fit the picture to the window" : "Show the picture at 100%"}
          title={zoomed ? "Fit to window" : "Show at 100%"}
          data-image-toggle
        >
          {zoomed ? "Fit" : "100%"}
        </Button>
      </div>
      {prev || next ? (
        <>
          <div className="pointer-events-none absolute inset-y-0 left-2 flex items-center">
            <Button
              variant="secondary"
              size="icon-sm"
              icon="ChevronLeft"
              className="pointer-events-auto"
              aria-label="Back to the previous picture"
              disabled={!prev}
              onClick={() => go(prev)}
              data-image-prev
            />
          </div>
          <div className="pointer-events-none absolute inset-y-0 right-2 flex items-center">
            <Button
              variant="secondary"
              size="icon-sm"
              icon="ChevronRight"
              className="pointer-events-auto"
              aria-label="Next picture"
              disabled={!next}
              onClick={() => go(next)}
              data-image-next
            />
          </div>
        </>
      ) : null}
    </div>
  );
}

export default ImageStage;
