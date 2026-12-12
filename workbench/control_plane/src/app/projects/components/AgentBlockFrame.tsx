"use client";

/**
 * The frame of the agent block (FORGE-W5, `metorite_forge.md` §11.6): ONE
 * bordered card with a body and a foot. The tone says what the block needs:
 * `warn` when the agent asks the member, `ok` when it finished.
 */

import type { ReactNode } from "react";

export type BlockTone = "plain" | "warn" | "ok";

const BORDER: Record<BlockTone, string> = {
  plain: "border-border",
  warn: "border-warning/50",
  ok: "border-success/40",
};

export function AgentBlockFrame({
  tone = "plain",
  state,
  status,
  label,
  children,
  foot,
}: {
  /** The status of the session, kept on `data-agent-run-panel` for the fences. */
  status?: string;
  tone?: BlockTone;
  /** The state name, for tests and for the look check. */
  state: string;
  label: string;
  children: ReactNode;
  foot?: ReactNode;
}) {
  return (
    <section
      aria-label={label}
      data-agent-block={state}
      data-agent-run-panel={status}
      className={`@container mb-3 rounded-lg border bg-card ${BORDER[tone]}`}
    >
      <div className="space-y-2 p-3">{children}</div>
      {foot ? (
        <div className="flex min-h-11 flex-wrap items-center gap-2 border-t border-border px-3 py-2 text-xs text-muted-foreground">
          {foot}
        </div>
      ) : null}
    </section>
  );
}
