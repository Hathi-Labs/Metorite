"use client";

/**
 * Projects · the program strip of the Agents view (WS-MCP AMR-10, task 4228,
 * `agent_coordination.md` §5.12, dark behind `AGENT_LENSES_ORGS`).
 *
 * Reading this as: one line above the map, in four groups (Flow today, Now,
 * Health, Plan). A number that a filter exists for is a text button. A click
 * on "On CI" sets the AMR-9 station filter, and a second click clears it. A
 * click on "Waits on people" goes to the People row of the oldest wait. A group
 * with no data today reads its label and a muted "—". On a phone the same
 * groups draw as a compact list, like the AMR-9 "Who holds the work" list.
 *
 * ⚠️ It reads nothing. `lib/agentProgram.ts` builds each fact.
 */
import Button from "@/components/ui/Button";

import { type StationKey } from "../lib/agentBaton";
import { NO_DATA } from "../lib/agentMap";
import {
  PROGRAM_LABEL,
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
    <span data-agent-program-fact={fact.key} className="whitespace-nowrap text-foreground">
      {factText(fact)}
    </span>
  );
}

function GroupBody({ group, station, onFilter }: { group: ProgramGroup; station: StationKey | null; onFilter?: (f: ProgramFilter) => void }) {
  if (groupEmpty(group)) {
    return (
      <span className="text-muted-foreground">
        <span aria-hidden>{NO_DATA}</span>
        <span className="sr-only">{NO_DATA_WORDS}</span>
      </span>
    );
  }
  return (
    <>
      {group.facts.map((fact) => (
        <Fact key={fact.key} fact={fact} station={station} onFilter={onFilter} />
      ))}
    </>
  );
}

export function AgentProgramStrip({ groups, station = null, onFilter, compact = false }: AgentProgramStripProps) {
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
  return (
    <div
      role="group"
      aria-label={PROGRAM_LABEL}
      data-agent-program="map"
      className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-border px-3 py-1.5 text-xs"
    >
      {groups.map((group) => (
        <div key={group.key} data-agent-program-group={group.key} className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className="font-medium text-muted-foreground">{group.label}</span>
          <GroupBody group={group} station={station} onFilter={onFilter} />
        </div>
      ))}
    </div>
  );
}

export default AgentProgramStrip;
