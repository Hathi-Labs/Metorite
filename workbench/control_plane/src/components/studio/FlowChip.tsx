/**
 * The pill of a flow state (STU-D8): the glyph, the word and, for a count, the number. The Process
 * flow block and the run lines of the Activity tab (STU-D22c-2) draw it. The hue comes from
 * `flowStateChip` of `lib/statusAccent.ts`, so this file names no colour.
 */
import Icon from "@/components/Icon";
import { FLOW_STATES, type FlowState, flowStateChip } from "@/lib/statusAccent";

export default function FlowChip({ state, count }: { state: FlowState; count?: number }) {
  const v = FLOW_STATES[state];
  return (
    <span
      data-flow-chip={state}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${flowStateChip(state)}`}
    >
      <Icon name={v.icon} className={`h-3 w-3 ${state === "running" ? "animate-spin" : ""}`} />
      {v.word}
      {count !== undefined && <span className="tabular-nums">{count}</span>}
    </span>
  );
}
