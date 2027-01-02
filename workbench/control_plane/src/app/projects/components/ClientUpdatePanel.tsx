"use client";

/**
 * The client update (WS-39 EM-13e, `projects_reports.md` §6.13).
 *
 * ⚠️ **What you see is what goes out.** The page draws `reportLayout`, the one
 * layout that the copy, the Markdown file and the PDF print. The Reports app makes
 * each of them from the body on the screen (`ReportFileButtons` `shown`). So nothing
 * leaves the company that its author did not see here.
 *
 * The lines "For you only" stand outside the page. The layout cannot hold them,
 * because its type does not name them (`ClientUpdateWords`).
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { type RenderedReport, reportLayout, reportText } from "@/lib/reportEmail";

import type { ClientUpdateReport } from "../lib/api";

const COPY = { idle: "Copy text", done: "Copied", failed: "Copy failed" } as const;

export function ClientUpdatePanel({
  data,
  body,
  updating = false,
}: {
  data: ClientUpdateReport;
  body: RenderedReport;
  /** The page waits for the last words of the author, so a copy has to wait too. */
  updating?: boolean;
}) {
  const [copied, setCopied] = useState<{ text: string; ok: boolean } | null>(null);
  const layout = reportLayout(body, Infinity);
  const text = reportText(body);
  // A change of the text makes the old "Copied" false.
  const state = copied?.text === text ? (copied.ok ? "done" : "failed") : "idle";

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied({ text, ok: true });
    } catch {
      setCopied({ text, ok: false });
    }
  }

  return (
    <div className="space-y-3">
      <article
        aria-label="What the client reads"
        className="min-w-0 space-y-3 rounded-xl border border-border bg-card p-4"
      >
        <header className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="text-base font-semibold break-words text-foreground">{layout.title}</h3>
            <p className="text-xs break-words text-muted-foreground">
              {[layout.period, layout.scope].filter(Boolean).join(" · ")}
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            icon={state === "done" ? "Check" : "Copy"}
            disabled={updating}
            onClick={copy}
          >
            {COPY[state]}
          </Button>
          <span role="status" className="sr-only">
            {state === "idle" ? "" : COPY[state]}
          </span>
        </header>
        {layout.parts.map((part, i) => (
          <section key={`${i}-${part.head.lead}`} className="space-y-1 text-sm text-foreground">
            <p className="font-medium break-words">{part.head.lead}</p>
            {part.items.length > 0 && (
              <ul className="list-disc space-y-0.5 pl-5">
                {part.items.map((item, n) => (
                  <li key={n} className="break-words">{item}</li>
                ))}
              </ul>
            )}
            {part.notes.map((note, n) => (
              <p key={n} className="break-words">{note}</p>
            ))}
          </section>
        ))}
      </article>
      <aside aria-label="For you only" className="space-y-1 px-1 text-xs text-muted-foreground">
        <p className="flex items-center gap-1.5 font-medium text-foreground">
          <Icon name="EyeOff" className="h-3.5 w-3.5 shrink-0" />
          For you only. The client does not get this.
        </p>
        <ul className="list-disc space-y-0.5 pl-5">
          {data.for_you.map((line, n) => (
            <li key={n} className="break-words">{line}</li>
          ))}
          <li>Read the names of the report, the project and the milestones before you send it. They go out as written.</li>
        </ul>
      </aside>
    </div>
  );
}

export default ClientUpdatePanel;
