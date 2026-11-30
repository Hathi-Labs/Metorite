"use client";

/**
 * The Agents view on a phone, under All (WS-MCP AMR-7, task 4208,
 * `agent_coordination.md` §3.12.13 item 10).
 *
 * Reading this as: the whole map as an outline list, with the same levels as
 * the canvas (person, orchestrator, agent, sub-agent) and the same chevrons.
 * AMR-20 (task 4374): the machine row shows only with the switch "Group by
 * machine", which sits at the top, off by default. A tap on a chevron folds or opens that row in place. Shift and a
 * tap (a keyboard on a tablet) folds the whole branch. "Collapse all" and
 * "Expand all" sit at the top. A tap on an agent opens it in the bottom sheet.
 * Find opens the path to each match and dims the rest.
 *
 * AMR-6 (task 4205): an agent unfolds to its sub-agents and its jobs, one
 * line for each child, at most 8, then "+N more". A job line says its kind,
 * its name and its state. A tap opens the sheet, which lists every child and
 * the link of each job.
 *
 * AMR-21 (task 4379): the desktop draws it too, under List. The toolbar of the
 * map then holds Find, "Collapse all", "Expand all" and "Group by machine", so
 * the outline draws no row of its own tools (`tools`). The row of the open
 * session is selected, as its card is on the canvas (`selectedId`).
 *
 * AMR-8 (task 4209): a team is one level. Its orchestrator row, or the row of
 * a team of one, shows the chip of its topology.
 *
 * ⚠️ It reads nothing and keeps no fold of its own. The rows come from
 * `outlineRows`, and the folds are the one `TreeFolds` of the whole map, so a
 * fold made on the canvas holds here too. Every name is untrusted text.
 */
import { OverflowTip } from "@/components/ui/OverflowTip";
import Icon from "@/components/Icon";
import { PersonAvatar } from "@/components/room/Identity";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Switch } from "@/components/ui/Switch";

import { type DownRow, JOB_STATE_WORDS } from "../lib/agentDownstream";
import { type LensSession, lensWord } from "../lib/agentLenses";
import { GROUP_BY_MACHINE_LABEL } from "../lib/agentMap";
import { hostKindIcon } from "../lib/agentPlace";
import { type OutlineRow, type TreeFolds, type WholeTree, agentRollupParts, machinesTip, outlineRows, rollupText } from "../lib/agentTree";
import { type Team, teamRollupParts, topologyChip } from "../lib/agentTeams";
import { JobLine } from "./AgentJobs";
import { CHEVRON_TIP } from "./AgentGraphLens";
import { pressKeys } from "./AgentSessionCard";
import { Square } from "./AgentSquares";

export const OUTLINE_LABEL = "Outline of the whole map";
export const OUTLINE_FIND_LABEL = "Find a session, task or subagent";
export const OUTLINE_COLLAPSE = "Collapse all";
export const OUTLINE_EXPAND = "Expand all";
/** The words of a sub-agent row that the tree read did not load. The canvas note says the same. */
export const OUTLINE_SUBS_FAILED = "The subagents did not load. Open the session.";

/** The indent of each level, in the spacing scale. */
const INDENT = ["pl-0", "pl-4", "pl-8", "pl-12", "pl-16"] as const;

/**
 * AMR-7b (task 4341). The count of a row stays inside the row: it wraps in a
 * column that holds at most 60 % of the row and at least 5 rem, so a long name or
 * a team chip gives way first, and a long word breaks anywhere.
 * It never pushes the row past the edge of a 390 px screen.
 */
export const COUNT_CLASS = "ml-auto min-w-[5rem] max-w-[60%] text-right text-[11px] text-muted-foreground [overflow-wrap:anywhere]";
/**
 * The topology chip of a row is the part that gives way: it may shrink (no
 * `shrink-0`, so it is not `STATE_PILL`), it cuts with an ellipsis, and its
 * title holds the whole name.
 */
export const TEAM_CHIP_CLASS =
  "inline-block min-w-0 max-w-[40%] shrink truncate rounded-full bg-secondary px-1.5 py-px text-[11px] font-medium text-secondary-foreground";

/**
 * A cell that holds only a status ("Working", "Open") never wraps and never
 * shrinks. A topology chip, a name or a count gives way first (task 4341).
 */
export const STATUS_CLASS = "ml-auto shrink-0 whitespace-nowrap text-right text-[11px] text-muted-foreground";

export interface AgentsOutlineProps {
  tree: WholeTree;
  folds: TreeFolds;
  /** The sub-agent and job rows of the tree read (AMR-6). `null` while it loads. */
  subs: ReadonlyMap<string, readonly DownRow[]> | null;
  /** The answer is not a tree: each sub-agent row says it did not load. */
  failed?: boolean;
  find: string;
  onFind: (text: string) => void;
  /** A chevron: the fold id of its row, and `deep` for Shift and a tap. */
  onFold: (id: string, deep: boolean) => void;
  onCollapseAll: () => void;
  onExpandAll: () => void;
  onOpenSession: (session: LensSession) => void;
  nameOf: (email: string) => string;
  /**
   * AMR-21: false when the toolbar of the map holds Find, "Collapse all" and
   * "Expand all" (the desktop List). The outline then draws no row of tools. Default true.
   */
  tools?: boolean;
  /** AMR-21: the session that the details show. Its orchestrator or agent row is selected. */
  selectedId?: string | null;
  /** AMR-20: "Group by machine". Absent: the outline offers no switch. */
  byMachine?: boolean;
  onByMachine?: (next: boolean) => void;
}

function Chevron({ folded, name, onFold }: { folded: boolean; name: string; onFold: (deep: boolean) => void }) {
  return (
    <Button
      variant="ghost"
      size="icon-xs"
      icon={folded ? "ChevronRight" : "ChevronDown"}
      aria-label={`${folded ? "Unfold" : "Fold"} ${name}`}
      aria-expanded={!folded}
      title={CHEVRON_TIP}
      data-agent-outline-chevron=""
      onClick={(e) => onFold(e.shiftKey)}
    />
  );
}

/** AMR-8. The topology chip of the row of a team. */
function TeamChip({ team }: { team: Team }) {
  return (
    <span
      data-agent-outline-team={team.topology}
      title={topologyChip(team)}
      className={TEAM_CHIP_CLASS}
    >
      {topologyChip(team)}
    </span>
  );
}

/** The words and the icon of one row. */
function RowBody({ row, nameOf }: { row: OutlineRow; nameOf: (email: string) => string }) {
  if (row.kind === "person") {
    const name = nameOf(row.person);
    return (
      <>
        <PersonAvatar email={row.person} displayName={name} size={20} />
        <OverflowTip text={name} className="min-w-0 font-semibold text-foreground" />
        <span className={COUNT_CLASS} title={machinesTip(row)}>
          {rollupText(row.sessions, { machines: row.machines })}
        </span>
      </>
    );
  }
  if (row.kind === "machine") {
    return (
      <>
        <Icon name={hostKindIcon(row.place.kind)} size={14} className="shrink-0 text-muted-foreground" aria-hidden />
        <OverflowTip text={row.label} className="min-w-0 font-medium text-foreground" />
        <span className={COUNT_CLASS}>{rollupText(row.sessions)}</span>
      </>
    );
  }
  if (row.kind === "orch") {
    const s = row.session;
    return (
      <>
        <Icon name="Bot" size={13} className="shrink-0 text-muted-foreground" aria-hidden />
        <Square state={s.state} />
        <OverflowTip text={s.name} className="min-w-0 font-medium text-foreground" />
        {row.team ? <TeamChip team={row.team} /> : null}
        <span className={row.folded ? COUNT_CLASS : STATUS_CLASS}>
          {row.folded ? (row.team ? teamRollupParts(row.team).slice(1).join(" · ") : rollupText(row.lanes)) : lensWord(s.state)}
        </span>
      </>
    );
  }
  if (row.kind === "agent") {
    const s = row.session;
    return (
      <>
        <Square state={s.state} />
        <span className="min-w-0 truncate text-foreground">{s.name}</span>
        {row.team ? <TeamChip team={row.team} /> : null}
        <span className={row.folded ? COUNT_CLASS : STATUS_CLASS}>
          {row.folded ? [lensWord(s.state), ...agentRollupParts(s)].join(" · ") : lensWord(s.state)}
        </span>
      </>
    );
  }
  if (row.kind === "job") {
    return (
      <>
        <JobLine row={row.row} compact />
        <span className={STATUS_CLASS} data-agent-job-state={row.row.jobState}>
          {JOB_STATE_WORDS[row.row.jobState]}
        </span>
      </>
    );
  }
  if (row.kind === "sub") {
    return (
      <>
        <Square state={row.row.state} />
        <span className="min-w-0 truncate text-foreground">{row.row.name}</span>
        <span className={STATUS_CLASS}>{lensWord(row.row.state)}</span>
      </>
    );
  }
  return (
    <span className="truncate text-muted-foreground">
      {row.failed ? OUTLINE_SUBS_FAILED : row.count === null ? "Loading the subagents…" : `+${row.count} more · open the session`}
    </span>
  );
}

/** The name of a row, for its chevron. */
function rowName(row: OutlineRow, nameOf: (email: string) => string): string {
  if (row.kind === "person") return nameOf(row.person);
  if (row.kind === "machine") return `machine ${row.label}`;
  if (row.kind === "orch") return row.session.name;
  if (row.kind === "agent") return `subagents of ${row.session.name}`;
  return "";
}

export function AgentsOutline(props: AgentsOutlineProps) {
  const { tree, folds, subs, failed, find, onFind, onFold, onOpenSession, nameOf, tools = true, selectedId = null } = props;
  const rows = outlineRows(tree, folds, { find, nameOf, subs, failed });
  return (
    <section aria-label={OUTLINE_LABEL} data-agent-outline="" className="min-h-0 flex-1 overflow-y-auto px-3 pb-6 pt-2">
      {tools ? (
        <div className="flex items-center gap-1 pb-2">
          <div className="min-w-0 flex-1">
            <Input
              inputSize="sm"
              icon="Search"
              value={find}
              onChange={(e) => onFind(e.target.value)}
              placeholder="Find"
              aria-label={OUTLINE_FIND_LABEL}
            />
          </div>
          <Button variant="ghost" size="icon-sm" icon="ChevronsDownUp" aria-label={OUTLINE_COLLAPSE} onClick={props.onCollapseAll} />
          <Button variant="ghost" size="icon-sm" icon="ChevronsUpDown" aria-label={OUTLINE_EXPAND} onClick={props.onExpandAll} />
        </div>
      ) : null}
      <div className="flex items-center gap-2 pb-1">
        <p className="min-w-0 flex-1 truncate text-xs text-muted-foreground" data-agent-outline-total="">
          {rollupText(tree.sessions)}
        </p>
        {props.onByMachine ? (
          <label className="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground" data-agent-outline-group-machine="">
            <Switch checked={props.byMachine === true} onChange={props.onByMachine} label={GROUP_BY_MACHINE_LABEL} />
            {GROUP_BY_MACHINE_LABEL}
          </label>
        ) : null}
      </div>
      <ul role="tree" aria-label={OUTLINE_LABEL} className="flex flex-col">
        {rows.map((row) => {
          const foldable =
            row.kind === "person" || row.kind === "machine" || (row.kind === "orch" && row.lanes.length > 0) || (row.kind === "agent" && row.folded !== null);
          const folded = foldable && "folded" in row ? Boolean(row.folded) : false;
          const foldId = row.kind === "agent" ? `u:${row.session.id}` : row.id;
          const session =
            row.kind === "orch" || row.kind === "agent" || row.kind === "sub" || row.kind === "job" || row.kind === "subrest" ? row.session : null;
          // A tap on a person or a machine folds it. A tap on an agent opens its sheet.
          const press = session ? () => onOpenSession(session) : () => onFold(foldId, false);
          // AMR-21: the row of the open session, as its card is selected on the canvas.
          const picked = (row.kind === "orch" || row.kind === "agent") && selectedId !== null && row.session.id === selectedId;
          return (
            <li
              key={row.id}
              role="treeitem"
              aria-level={row.depth + 1}
              aria-selected={picked}
              aria-expanded={foldable ? !folded : undefined}
              data-agent-outline-row={row.kind}
              data-agent-fade={row.fade}
              data-agent-outline-selected={picked ? "" : undefined}
              className={`flex min-h-9 items-center gap-1 border-b border-border ${INDENT[row.depth]} ${row.fade === "miss" ? "opacity-40" : row.fade === "quiet" ? "opacity-60" : ""}${picked ? " bg-primary/10" : ""}`}
            >
              <span className="flex w-6 shrink-0 justify-center">
                {foldable ? <Chevron folded={folded} name={rowName(row, nameOf)} onFold={(deep) => onFold(foldId, deep)} /> : null}
              </span>
              <span
                role="button"
                tabIndex={0}
                onClick={press}
                onKeyDown={pressKeys(press)}
                className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 py-1.5 text-xs"
              >
                <RowBody row={row} nameOf={nameOf} />
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default AgentsOutline;
