"use client";

/**
 * The head line of the agent block (FORGE-W5): a mark, who and what, a time,
 * and one control at the end. It never wraps, so the narrow panel clips
 * nothing: the words give way and the control keeps its place.
 */

import type { ReactNode } from "react";

import Icon from "@/components/Icon";

export function AgentBlockHead({
  icon,
  iconClass = "text-primary",
  title,
  time,
  sub,
  end,
  wrap = false,
}: {
  icon: string;
  iconClass?: string;
  title: string;
  time?: string | null;
  /** The second line, under the title. */
  sub?: ReactNode;
  end?: ReactNode;
  /** SW-121e3. Let the title wrap, so a longer line is not cut. Default: one line, cut. */
  wrap?: boolean;
}) {
  return (
    <div className="min-w-0" data-agent-head="">
      <div className="flex min-w-0 items-center gap-2">
        <Icon name={icon} size={14} className={`shrink-0 ${iconClass}`} aria-hidden />
        <span
          className={`min-w-0 text-sm font-medium text-foreground ${wrap ? "break-words" : "truncate"}`}
          title={title}
        >
          {title}
        </span>
        {time ? <span className="shrink-0 text-xs text-muted-foreground">{time}</span> : null}
        {end ? <span className="ml-auto flex shrink-0 items-center gap-1">{end}</span> : null}
      </div>
      {sub ? <div className="mt-0.5 min-w-0 pl-6 text-xs text-muted-foreground">{sub}</div> : null}
    </div>
  );
}
