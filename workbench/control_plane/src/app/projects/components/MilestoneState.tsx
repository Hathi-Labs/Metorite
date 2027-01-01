/**
 * The state of a milestone, as the gateway words it (WS-39, §13.10.4).
 *
 * One drawing of the chip and of its line, for the task card and for the Plan
 * tab. The icon and the hue come from `MILESTONE_STATES` in
 * `lib/statusAccent.ts`, so the colour is never the only sign.
 */
import Icon from "@/components/Icon";
import { BADGE_SHAPE } from "@/components/ui/Badge";
import { MILESTONE_STATES, milestoneStateAccent } from "@/lib/statusAccent";

import type { MilestoneState } from "../lib/api";

export function MilestoneStateChip({
  state,
}: {
  state: { code: string; word: string } | null;
}) {
  if (!state) return null;
  const accent = milestoneStateAccent(state.code);
  const icon = Object.hasOwn(MILESTONE_STATES, state.code)
    ? MILESTONE_STATES[state.code].icon
    : "CircleDashed";
  return (
    // A span, not a `Badge`: a state takes its hue from `statusAccent`, and a
    // Badge tone has no violet. A class on a Badge loses to the tone.
    <span
      className={`${BADGE_SHAPE} px-1.5 py-0.5 text-[10px] font-medium glass:rounded-full glass:px-2.5 glass:text-footnote ${accent.chip}`}
      data-state={state.code}
    >
      <Icon name={icon} size={11} aria-hidden />
      {state.word}
    </span>
  );
}

export function MilestoneStateLine({
  state,
  className = "",
}: {
  state: MilestoneState | null;
  className?: string;
}) {
  if (!state?.line) return null;
  return (
    <p
      className={`text-xs [overflow-wrap:anywhere] ${milestoneStateAccent(state.code).text} ${className}`}
    >
      {state.line}
    </p>
  );
}
