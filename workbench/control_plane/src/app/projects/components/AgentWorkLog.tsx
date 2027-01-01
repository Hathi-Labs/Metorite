"use client";

/**
 * The work log on the task card (SRV-5d, task 7396, `metorite_forge.md` §23.5).
 *
 * A reader of the task sees the newest lines of what the agent said and did.
 * "Show all" opens the whole log in place, so the task panel stays the one
 * thing that scrolls. With no line, it draws nothing, unless the coding tool
 * of the session sends no steps: then it says that.
 *
 * ⚠️ **Plain text only.** An agent wrote each `said` line. Never draw it with
 * `MarkdownBody` or as HTML (§23.5 E).
 */

import { useState } from "react";

import Button from "@/components/ui/Button";

import { foldedItems, WORK_LOG_COPY, type WorkLogItem, type WorkLogRow, workLogItems } from "../lib/workLog";

function Line({ item }: { item: WorkLogItem }) {
  if (item.kind === "gap") {
    return (
      <li className="italic text-muted-foreground" data-work-log-line="gap">
        {WORK_LOG_COPY.missing}
      </li>
    );
  }
  if (item.kind === "said") {
    return (
      <li className="min-w-0 break-words text-foreground" data-work-log-line="said">
        {item.text}
      </li>
    );
  }
  return (
    <li className="min-w-0 break-words pl-3 text-muted-foreground" data-work-log-line="step">
      {item.text}
      {item.failed ? <span className="text-warning">{item.failed}</span> : null}
    </li>
  );
}

export function AgentWorkLog({ rows, failed, noSteps = false, onRetry }: {
  rows: readonly WorkLogRow[];
  failed: boolean;
  /** The coding tool of the session sends no step and no text. */
  noSteps?: boolean;
  onRetry: () => void;
}) {
  const [all, setAll] = useState(false);
  const items = workLogItems(rows);
  if (items.length === 0 && failed) {
    return (
      <div className="flex items-center gap-2 text-xs text-muted-foreground" role="alert" data-work-log="failed">
        <span className="min-w-0 flex-1">{WORK_LOG_COPY.loadFailed}</span>
        <Button size="sm" variant="secondary" onClick={onRetry}>
          {WORK_LOG_COPY.tryAgain}
        </Button>
      </div>
    );
  }
  if (items.length === 0 && !noSteps) return null;
  const lines = items.filter((i) => i.kind !== "gap").length;
  const folded = foldedItems(items);
  const long = folded.length < items.length;
  return (
    <div className="space-y-1 border-t border-border pt-2 text-xs" data-work-log="">
      <p className="font-medium text-foreground">{WORK_LOG_COPY.title}</p>
      {items.length ? (
        <ul className="space-y-0.5">
          {(all ? items : folded).map((item) => (
            <Line key={item.key} item={item} />
          ))}
        </ul>
      ) : null}
      {noSteps ? (
        <p className="text-muted-foreground" data-work-log-no-steps="">
          {WORK_LOG_COPY.noSteps}
        </p>
      ) : null}
      {long ? (
        <Button
          variant="text"
          size="none"
          layout="inline-flex items-center gap-1"
          icon={all ? "ChevronUp" : "ChevronDown"}
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
          className="text-xs"
        >
          {all ? WORK_LOG_COPY.showLess : WORK_LOG_COPY.showAll(lines)}
        </Button>
      ) : null}
    </div>
  );
}
