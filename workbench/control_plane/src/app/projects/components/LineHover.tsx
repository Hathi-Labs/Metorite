"use client";

import { useReactFlow } from "@xyflow/react";
import { useEffect, useRef } from "react";
import { type HitLine, linesAt } from "../lib/agentLines";

/** AMR-25: how near the pointer stands to a line to be on it, in screen px. */
const REACH = 6;

/**
 * AMR-25. Tells which lines the pointer stands on, on both agent maps. It reads
 * the points of the routes, so no edge takes pointer events: React Flow marks
 * such an edge `nopan`, and a drag that starts on it then moves nothing.
 */
export function LineHover({
  box,
  lines,
  onLines,
}: {
  box: React.RefObject<HTMLDivElement | null>;
  lines: readonly HitLine[];
  onLines: (ids: readonly string[]) => void;
}) {
  const { screenToFlowPosition, getZoom } = useReactFlow();
  const last = useRef("");
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const tell = (ids: readonly string[]) => {
      const key = ids.join(" ");
      if (key === last.current) return;
      last.current = key;
      onLines(ids);
    };
    const move = (event: PointerEvent) => {
      const target = event.target as Element;
      // On the canvas only: not on a card, a control or the legend.
      if (!target.closest(".react-flow__renderer") || target.closest(".react-flow__node")) return tell([]);
      tell(linesAt(lines, screenToFlowPosition({ x: event.clientX, y: event.clientY }), REACH / getZoom()));
    };
    const leave = () => tell([]);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
    return () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerleave", leave);
    };
  }, [box, lines, onLines, screenToFlowPosition, getZoom]);
  return null;
}
