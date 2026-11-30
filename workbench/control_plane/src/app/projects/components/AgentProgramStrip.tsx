"use client";

/**
 * Projects · the program strip of the Agents view (WS-MCP AMR-10, task 4228,
 * `agent_coordination.md` §5.12, dark behind `AGENT_LENSES_ORGS`).
 *
 * Reading this as: one strip above the map, in four groups (Now, Health,
 * Flow today, Plan). A number that a filter exists for is a text button. A
 * click on "On CI" sets the AMR-9 station filter, and a second click clears it.
 * A click on "Waits on people" goes to the People row of the oldest wait.
 *
 * Now comes first, because the first question of a PM is what moves now. The
 * map line and the phone list draw every group and every fact, in the same
 * order. A fact with no data reads a dim "—" in its place.
 *
 * At `md` and wider the map line is a row that wraps to a second line, so no
 * fact hides behind a scroll arrow. Under `md` it is a `ScrollStrip`, so an
 * edge with facts behind it fades and gets an arrow. Each dot ends the span of
 * its fact, so a wrapped line never starts with a dot.
 *
 * AMR-7 (task 4208): on the whole map, both forms of the line start with one more group,
 * the scale of the map: "3 people · 4 machines · … · 14 working now". A level
 * opens the map down to it, and "working now" narrows the map to the working
 * agents. The phone has no whole map, so it has no scale group.
 *
 * ⚠️ It reads nothing. `lib/agentProgram.ts` builds each fact.
 */
import ScrollStrip from "@/components/ScrollStrip";
import Button from "@/components/ui/Button";

import { type StationKey } from "../lib/agentBaton";
import { NO_DATA, type Topology } from "../lib/agentMap";
import {
  PROGRAM_LABEL,
  SCALE_LABEL,
  type ScaleFact,
  type ScaleFilter,
  type ProgramFact,
  type ProgramFilter,
  type ProgramGroup,
  factText,
  filterOn,
  groupEmpty,
} from "../lib/agentProgram";

/** What a screen reader says for "—". */
export const NO_DATA_WORDS = "no data yet";

export interface AgentProgramStripProps {
  groups: readonly ProgramGroup[];
  /** The station of the AMR-9 filter now, so its number reads as on. */
  station?: StationKey | null;
  /** Absent: every number is plain text (the phone). */
  onFilter?: (filter: ProgramFilter) => void;
  /** The phone: a compact list, one row for each group. */
  compact?: boolean;
  /** AMR-7: the scale group of the whole map, first in the line. Absent: no such group. */
  scale?: readonly ScaleFact[] | null;
  /** AMR-7: a click on a number of the scale group. */
  onScale?: (filter: ScaleFilter) => void;
  /** AMR-7: "working now" narrows the map now, so its number reads as on. */
  workingOn?: boolean;
  /** AMR-8: the topology whose count narrows the map now, so its number reads as on. */
  topologyOn?: Topology | null;
}

/** AMR-7. The scale group: each count is a text button, and the note of the done fold is text. */
function ScaleGroup({
  facts,
  onScale,
  workingOn,
  topologyOn,
  wrap,
}: {
  facts: readonly ScaleFact[];
  onScale?: (f: ScaleFilter) => void;
  workingOn: boolean;
  topologyOn: Topology | null;
  /** At md and wider the group wraps with the line. Under md it stays one row in the ScrollStrip. */
  wrap: boolean;
}) {
  return (
    <div
      role="group"
      aria-label={SCALE_LABEL}
      data-agent-program-scale=""
      className={`flex items-center gap-x-1.5 ${wrap ? "flex-wrap gap-y-1" : "shrink-0 flex-nowrap"}`}
    >
      {facts.map((fact, i) => {
        const filter = fact.filter;
        return (
          <span key={fact.key} className="inline-flex items-center gap-x-1.5">
            {filter && onScale ? (
              <Button
                variant="text"
                size="none"
                layout="inline-flex items-center gap-1 whitespace-nowrap rounded px-1 text-xs"
                selected={(filter.kind === "working" && workingOn) || (filter.kind === "topology" && filter.topology === topologyOn)}
                data-agent-scale-fact={fact.key}
                title={fact.title}
                onClick={() => onScale(filter)}
              >
                {fact.text}
              </Button>
            ) : (
              <span data-agent-scale-fact={fact.key} className="whitespace-nowrap text-muted-foreground">
                {fact.text}
              </span>
            )}
            {i < facts.length - 1 ? (
              <span aria-hidden className="text-muted-foreground">
                ·
              </span>
            ) : null}
          </span>
        );
      })}
    </div>
  );
}

function Fact({ fact, station, onFilter }: { fact: ProgramFact; station: StationKey | null; onFilter?: (f: ProgramFilter) => void }) {
  if (fact.value === null) {
    return (
      <span data-agent-program-fact={fact.key} className="whitespace-nowrap text-muted-foreground">
        {fact.label} <span aria-hidden>{NO_DATA}</span>
        <span className="sr-only">{NO_DATA_WORDS}</span>
      </span>
    );
  }
  if (fact.filter && onFilter) {
    const filter = fact.filter;
    return (
      <Button
        variant="text"
        size="none"
        layout="inline-flex items-center gap-1 whitespace-nowrap rounded px-1 text-xs"
        selected={filterOn(filter, station)}
        data-agent-program-fact={fact.key}
        onClick={() => onFilter(filter)}
      >
        {factText(fact)}
      </Button>
    );
  }
  return (
    <span
      data-agent-program-fact={fact.key}
      data-agent-program-tone={fact.tone}
      title={fact.title}
      className={`whitespace-nowrap ${fact.tone === "warn" ? "text-warning" : "text-foreground"}`}
    >
      {factText(fact)}
    </span>
  );
}

function GroupBody({
  group,
  station,
  onFilter,
}: {
  group: ProgramGroup;
  station: StationKey | null;
  onFilter?: (f: ProgramFilter) => void;
}) {
  if (groupEmpty(group)) {
    return (
      <span className="text-muted-foreground">
        <span aria-hidden>{NO_DATA}</span>
        <span className="sr-only">{NO_DATA_WORDS}</span>
      </span>
    );
  }
  const facts = group.facts;
  return (
    <>
      {facts.map((fact, i) => (
        // The dot ends the span of its fact, so a wrapped line never starts with it.
        <span key={fact.key} className="inline-flex items-center gap-x-1.5">
          <Fact fact={fact} station={station} onFilter={onFilter} />
          {i < facts.length - 1 ? (
            <span aria-hidden className="text-muted-foreground">
              ·
            </span>
          ) : null}
        </span>
      ))}
    </>
  );
}

export function AgentProgramStrip({
  groups,
  station = null,
  onFilter,
  compact = false,
  scale = null,
  onScale,
  workingOn = false,
  topologyOn = null,
}: AgentProgramStripProps) {
  // No read, no strip: never an empty bordered line.
  if (groups.length === 0) return null;
  if (compact) {
    return (
      <section aria-label={PROGRAM_LABEL} data-agent-program="phone" className="flex flex-col gap-1.5">
        <h3 className="text-xs font-medium text-muted-foreground">{PROGRAM_LABEL}</h3>
        <ul className="flex flex-col divide-y divide-border rounded-lg border border-border bg-card">
          {groups.map((group) => (
            <li
              key={group.key}
              data-agent-program-group={group.key}
              className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 px-3 py-1.5 text-xs"
            >
              <span className="font-medium text-foreground">{group.label}</span>
              <GroupBody group={group} station={null} />
            </li>
          ))}
        </ul>
      </section>
    );
  }
  const groupOf = (group: ProgramGroup, wrap: boolean) => (
    <div
      key={group.key}
      data-agent-program-group={group.key}
      className={`flex items-center gap-x-1.5 ${wrap ? "flex-wrap gap-y-1" : "shrink-0 flex-nowrap"}`}
    >
      <span className="whitespace-nowrap font-medium text-muted-foreground">{group.label}</span>
      <GroupBody group={group} station={station} onFilter={onFilter} />
    </div>
  );
  // AMR-7: the scale group comes first in both forms, before Now: it says how big the map is.
  const scaleOf = (wrap: boolean) =>
    scale && scale.length > 0 ? <ScaleGroup facts={scale} onScale={onScale} workingOn={workingOn} topologyOn={topologyOn} wrap={wrap} /> : null;
  return (
    <div data-agent-program="map" className="shrink-0 border-b border-border px-3 py-1.5 text-xs">
      {/* At md and wider: a row that wraps, so no fact hides behind an arrow. */}
      <div
        role="group"
        aria-label={PROGRAM_LABEL}
        data-agent-program-line="wrap"
        className="hidden flex-wrap items-center gap-x-5 gap-y-1 md:flex"
      >
        {scaleOf(true)}
        {groups.map((group) => groupOf(group, true))}
      </div>
      {/* Under md: one ScrollStrip row, with a fade and an arrow at an edge with facts behind it. */}
      <div data-agent-program-line="scroll" className="flex md:hidden">
        <ScrollStrip label={PROGRAM_LABEL} className="flex-nowrap gap-x-5 whitespace-nowrap">
          {scaleOf(false)}
          {groups.map((group) => groupOf(group, false))}
        </ScrollStrip>
      </div>
    </div>
  );
}

export default AgentProgramStrip;
