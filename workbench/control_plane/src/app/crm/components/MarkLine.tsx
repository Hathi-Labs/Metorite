"use client";

/**
 * The result of a save, on its own line under its control (CRM-U17b-2b and
 * U17b-2c, `crm_platform.md` §20.21). Idle, the line takes no room
 * (`markLineClass`). The `SaveMark` stays mounted, so a screen reader hears
 * each change of its live region. A failure scrolls the line into view, once
 * (`revealFailedMark`).
 */

import { useEffect, useRef } from "react";

import SaveMark, { type SaveMarkProps } from "@/components/ui/SaveMark";

import { markLineClass, revealFailedMark, type MarkAt } from "../lib/pipelineSaves";

export default function MarkLine({
  action,
  at,
  className = "",
}: {
  action: SaveMarkProps["action"];
  at: MarkAt;
  /** Layout only, such as the side of the mark. */
  className?: string;
}) {
  const line = useRef<HTMLDivElement>(null);
  useEffect(() => revealFailedMark(action.phase, line.current), [action.phase]);
  return (
    <div ref={line} data-mark-line={at} className={`${markLineClass(action.phase, at)}${className ? ` ${className}` : ""}`}>
      <SaveMark action={action} className={at === "bare" ? undefined : "w-full"} />
    </div>
  );
}
