"use client";

/**
 * What this module is for (task 6300, CRX-HELP).
 *
 * Two pieces, both drawn from `lib/moduleHelp.ts`:
 *
 * - `ModuleHelpLine`: one muted line under the view bar, with the link
 *   "What is a deal?". The line wraps on a phone and stays one line on a laptop.
 * - `HelpLink`: the link alone, and its popover. The empty state of a list
 *   draws it too.
 *
 * ⚠️ The popover is the shared `AnchoredPanel`, the same panel as "Board
 * options". "Ask the assistant" opens the SHELL assistant with the question as
 * a draft (`openAssistant`). The CRM builds no rail of its own (rule 10).
 */

import { useCallback, useId, useRef, useState } from "react";

import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { useDismiss } from "@/hooks/useDismiss";
import { openAssistant } from "@/lib/shell/assistant";

import type { ModuleHelp } from "../lib/moduleHelp";

export function HelpLink({ help }: { help: ModuleHelp }) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const root = useRef<HTMLSpanElement | null>(null);
  const panelId = useId();
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, root);
  return (
    <span ref={root} className="inline-flex">
      <Button
        variant="text"
        size="sm"
        className="text-primary"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        data-testid="module-help-link"
        onClick={(e) => {
          setAnchor(e.currentTarget);
          setOpen((was) => !was);
        }}
      >
        {help.question}
      </Button>
      <AnchoredPanel
        anchor={anchor}
        open={open}
        align="start"
        className="w-[22rem] max-w-[calc(100vw-1rem)]"
        maxHeight={480}
        containFocus
        panelProps={{ id: panelId, role: "dialog", "aria-label": help.question }}
      >
        <div className="space-y-3 p-3 text-xs text-foreground">
          <p className="text-sm font-semibold">{help.question}</p>
          <p className="text-muted-foreground">{help.what}</p>
          <Button
            variant="secondary"
            size="sm"
            icon="Sparkles"
            onClick={() => {
              setOpen(false);
              openAssistant({ draft: help.ask, fresh: true });
            }}
          >
            Ask the assistant
          </Button>
          <p className="border-t border-border pt-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Related terms</p>
          <dl className="space-y-2">
            {help.terms.map((term) => (
              <div key={term.id}>
                <dt className="font-semibold">{term.term}</dt>
                <dd className="text-muted-foreground">{term.text}</dd>
              </div>
            ))}
          </dl>
        </div>
      </AnchoredPanel>
    </span>
  );
}

export default function ModuleHelpLine({ help }: { help: ModuleHelp }) {
  return (
    <div
      data-testid="module-help-line"
      className="flex shrink-0 flex-wrap items-center gap-x-2 border-b border-border px-4 py-1 text-xs text-muted-foreground"
    >
      <span>{help.purpose}</span>
      <HelpLink help={help} />
    </div>
  );
}
