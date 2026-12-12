"use client";

/**
 * The Ready chip on a task (FORGE-W8, task 6065, `metorite_forge.md` §11.6a).
 *
 * The newest agent run of the task ended, and the viewer did not open the task
 * since. The chip says "Ready", and the result counts when the run has some:
 * "Ready · 1 link, 2 files". The List, the Board and the Calendar draw it
 * beside `AgentPill`, with the same props of the row.
 *
 * The shape is the shared badge's (`BADGE_SHAPE`), as `AgentPill` does it. The
 * colour is the Done state of the agent vocabulary (`AGENT_DONE_KEY` in
 * `statusAccent.ts`). The words come from `agentReadyText`. Nothing here names
 * a colour.
 *
 * Renders nothing when the key is absent or null, when the row has an open-run
 * pill, or when this tab already marked that end seen (`readyShown`).
 */

import { useSyncExternalStore } from "react";

import Icon from "@/components/Icon";
import { BADGE_SHAPE } from "@/components/ui/Badge";
import { AGENT_DONE_KEY, agentStateChip, agentStateVisual } from "@/lib/statusAccent";

import { readyMarks, readyShown } from "../lib/agentReady";
import { agentReadyText } from "../lib/agentRuns";
import { AGENT_CHIP_SIZE } from "./AgentPill";

export interface AgentReadyProps {
  /** `agent_ready` of the row. */
  ready?: unknown;
  /** `agent_state` of the row. An open-run pill wins over Ready. */
  state?: string | null;
  size?: "xs" | "sm";
  className?: string;
}

export function AgentReady({ ready, state, size = "xs", className = "" }: AgentReadyProps) {
  // A mark that the server took hides the chip in every view at once.
  useSyncExternalStore(readyMarks.subscribe, readyMarks.version, () => 0);
  const facts = readyShown({ agent_state: state, agent_ready: ready });
  if (!facts) return null;
  const { text, title } = agentReadyText(facts);
  const visual = agentStateVisual(AGENT_DONE_KEY);
  const dims = AGENT_CHIP_SIZE[size];
  return (
    <span
      data-agent-ready={facts.run_id}
      title={title}
      className={`${BADGE_SHAPE} max-w-full shrink-0 whitespace-nowrap ${dims.chip} ${agentStateChip(AGENT_DONE_KEY)} ${className}`}
    >
      {visual ? <Icon name={visual.icon} size={dims.icon} className="shrink-0" aria-hidden /> : null}
      <span className="truncate">{text}</span>
    </span>
  );
}
