"use client";

/**
 * One action that left the queue, with the words that a person must read
 * (task 6736). It has no "Approve & run" button. It stays until the person
 * closes it. The rules are in `lib/approvalOutcome.ts`.
 */

import { useEffect, useRef } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import type { PendingAction } from "@/app/api/actions/pending/route";

import type { Kept } from "../lib/approvalOutcome";
import { rowTitle } from "../lib/approvalSummary";

export function KeptAction({ kept, onClose }: { kept: Kept<PendingAction>; onClose: () => void }) {
  const { row, words, final } = kept;
  const { title, mono } = rowTitle(row.action, row.payload);
  // The pressed button is gone, so the focus goes to the card in its place.
  const card = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (document.activeElement === document.body) card.current?.focus({ preventScroll: true });
  }, []);
  return (
    <div
      ref={card}
      tabIndex={-1}
      className="rounded-lg border border-warning/20 bg-warning/5 p-3 text-xs"
      data-approval-kept={row.id}
    >
      <div className="flex items-start gap-2">
        <Badge tone="warning" size="sm" ink="foreground">
          {final ? "Failed" : "Check this"}
        </Badge>
        <span className={`${mono ? "font-mono " : ""}text-foreground line-clamp-1 flex-1`}>{title}</span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-muted-foreground">
        <span className="font-mono">{row.actor}</span>
        <span>→</span>
        <span className="font-mono">{row.target}</span>
      </div>
      <p className="mt-1.5 text-foreground" role="alert">
        {words}
      </p>
      <div className="mt-2">
        <Button variant="secondary" size="sm" onClick={onClose} aria-label={`Close: ${title}`}>
          Close
        </Button>
      </div>
    </div>
  );
}
