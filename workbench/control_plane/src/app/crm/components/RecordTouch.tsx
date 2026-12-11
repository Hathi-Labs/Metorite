"use client";

/**
 * Where a lead or a deal came from, at the top of its card (CRX 2a,
 * `crm_complete.md` section 5). Outside text: drawn as text, never as a link.
 *
 * A long line stops after two rows on a narrow card. "Show all" opens it, for
 * a finger and for a keyboard. A wide card has the room, so it cuts nothing.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";

import { isLongTouch, touchLines } from "../lib/touch";

export default function RecordTouch({
  record,
  startOpen = false,
}: {
  record: Record<string, unknown>;
  startOpen?: boolean;
}) {
  const [open, setOpen] = useState(startOpen);
  const id = useId();
  const lines = touchLines(record);
  if (lines.length === 0) return null;
  return (
    <div data-record-touch="" className="@container shrink-0 border-b border-border px-4 py-2">
      <div id={id} className="space-y-0.5">
        {lines.map((line) => (
          <p
            key={line.label}
            className={`break-words text-xs text-foreground ${
              isLongTouch(line) && !open ? "line-clamp-2 @3xl:line-clamp-none" : ""
            }`}
          >
            <span className="text-muted-foreground">{line.label}: </span>
            {line.text}
          </p>
        ))}
      </div>
      {lines.some(isLongTouch) && (
        <div className="@3xl:hidden">
          <Button
            variant="text"
            size="none"
            className="py-1 text-xs"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setOpen((was) => !was)}
          >
            {open ? "Show less" : "Show all"}
          </Button>
        </div>
      )}
    </div>
  );
}
