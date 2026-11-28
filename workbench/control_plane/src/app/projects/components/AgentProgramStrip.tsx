"use client";

/**
 * Projects · the program strip of the Agents view (WS-MCP AMR-10, task 4228,
 * `agent_coordination.md` §5.12, dark behind `AGENT_LENSES_ORGS`).
 *
 * Reading this as: one line above the map, in four groups (Flow today, Now,
 * Health, Plan). A number that a filter exists for is a text button. A click
 * on "On CI" sets the AMR-9 station filter, and a second click clears it. A
 * click on "Waits on people" goes to the People row of the oldest wait. A group
 * with no data today reads its label and a muted "—". The map line drops the
 * other "—" facts and never wraps, so it stays one row. On a phone the same
 * groups draw as a compact list with every fact, like the AMR-9 "Who holds the
 * work" list.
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
  lineFacts,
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
    <span
      data-agent-program-fact={fact.key}
      data-agent-program-tone={fact.tone}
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
  line = false,
}: {
  group: ProgramGroup;
  station: StationKey | null;
  onFilter?: (f: ProgramFilter) => void;
  /** The map line: only the facts with data, so the line fits one row. */
  line?: boolean;
}) {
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
      {(line ? lineFacts(group) : group.facts).map((fact, i) => (
        <span key={fact.key} className="inline-flex items-center gap-x-1.5">
          {i > 0 ? (
            <span aria-hidden className="text-muted-foreground">
              ·
            </span>
          ) : null}
          <Fact fact={fact} station={station} onFilter={onFilter} />
        </span>
      ))}
    </>
  );
}

export function AgentProgramStrip({ groups, station = null, onFilter, compact = false }: AgentProgramStripProps) {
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
  return (
    <div
      role="group"
      aria-label={PROGRAM_LABEL}
      data-agent-program="map"
      // One row at every width: a narrow pane scrolls the line, it never wraps.
      className="flex shrink-0 flex-nowrap items-center gap-x-5 overflow-x-auto whitespace-nowrap border-b border-border px-3 py-1.5 text-xs"
    >
      {groups.map((group) => (
        <div key={group.key} data-agent-program-group={group.key} className="flex shrink-0 flex-nowrap items-center gap-x-1.5">
          <span className="font-medium text-muted-foreground">{group.label}</span>
          <GroupBody group={group} station={station} onFilter={onFilter} line />
        </div>
      ))}
    </div>
  );
}

export default AgentProgramStrip;
