"use client";

/**
 * The "Details" fold of the agent block (FORGE-W5). The rare parts of the
 * session live here, so the block stays calm: who holds the task and Release,
 * a strand, the verify line, the machine and the model, the session link, and
 * the handoff note. The host passes them as children and decides which exist.
 * The fold opens by itself when `open` is true, for example on a strand.
 */

import { useId, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";

import { BLOCK_COPY } from "../lib/agentBlockCopy";

export function AgentBlockDetails({ children, open: startOpen = false }: { children: ReactNode; open?: boolean }) {
  const [open, setOpen] = useState(startOpen);
  const id = useId();
  return (
    <div data-agent-details="" className="border-t border-border pt-1.5">
      <Button
        variant="text"
        size="sm"
        icon={open ? "ChevronDown" : "ChevronRight"}
        aria-expanded={open}
        aria-controls={id}
        className="-ml-1 text-muted-foreground"
        onClick={() => setOpen((v) => !v)}
      >
        {BLOCK_COPY.details}
      </Button>
      {open ? (
        <div id={id} className="mt-1 space-y-2">
          {children}
        </div>
      ) : null}
    </div>
  );
}
