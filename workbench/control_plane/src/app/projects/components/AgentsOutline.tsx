"use client";

/**
 * The Agents view on a phone, under All (WS-MCP AMR-7, task 4208,
 * `agent_coordination.md` §3.12.13 item 10).
 *
 * Reading this as: the whole map as an outline list, with the same levels as
 * the canvas (person, machine, orchestrator, agent, sub-agent) and the same
 * chevrons. AMR-20d (task 4597): the machine row shows with the switch "Group
 * by machine", which sits at the top, ON by default. A "Machine not named" row
 * shows how to fix it as text (`noMachineHint`), because a phone has no
 * hover. Each agent stands under the machine of its own host. A lane under
 * another machine than its orchestrator says "of <orchestrator>". A tap on a chevron folds or opens that row in place. Shift and a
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
 * node is selected, as its node is on the canvas (`selectedId`). On the desktop a
 * person row and a machine row open the details (`onOpenRow`), and the chevron
 * folds. On the desktop only, a jump to a session (`focus`) and a new Find
 * scroll their row into view, once each, as the canvas centres its card. The
 * view that owns `focus` keeps what scrolled (`scrolled`). The phone scrolls
 * nothing: its Find box sits inside the scroll area. The rows keep a sensible
 * width (`bounded`), and the scroll area stays full width.
 *
 * AMR-8 (task 4209): a team is one level. Its orchestrator row, or the row of
 * a team of one, shows the chip of its topology.
 *
 * LIMIT-1c (task 4704): the row of a paused orchestrator or agent shows
 * "Paused: limit" beside its state.
 *
 * ⚠️ It reads nothing and keeps no fold of its own. The rows come from
 * `outlineRows`, and the folds are the one `TreeFolds` of the whole map, so a
 * fold made on the canvas holds here too. Every name is untrusted text.
 */
import { useEffect, useMemo, useRef } from "react";

import { prefersReducedMotion } from "@/lib/panelMotion";
import { OverflowTip } from "@/components/ui/OverflowTip";
import Icon from "@/components/Icon";
import { PersonAvatar } from "@/components/room/Identity";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Switch } from "@/components/ui/Switch";

import { type DownRow, JOB_STATE_WORDS } from "../lib/agentDownstream";
import { type LensSession, lensWord, lookState, sessionWord } from "../lib/agentLenses";
import { GROUP_BY_MACHINE_LABEL } from "../lib/agentMap";
import { hostKindIcon } from "../lib/agentPlace";
import {
  type OutlineRow,
  type TreeFolds,
  type WholeTree,
  agentRollupParts,
  findPath,
  machineUnnamed,
  machinesTip,
  noMachineHint,
  outlineRows,
  rollupText,
  selectionHolders,
} from "../lib/agentTree";
import { type Team, teamRollupParts, topologyChip } from "../lib/agentTeams";
import { type MachineState, downOf } from "../lib/machineStates";
import { JobLine } from "./AgentJobs";
import { CHEVRON_TIP } from "./AgentGraphLens";
import { PausedLimitChip, pressKeys } from "./AgentSessionCard";
import { MachineDownWords } from "./MachineDown";
import { Square } from "./AgentSquares";

export const OUTLINE_LABEL = "Outline of the whole map";
export const OUTLINE_FIND_LABEL = "Find a session, task or subagent";
export const OUTLINE_COLLAPSE = "Collapse all";
export const OUTLINE_EXPAND = "Expand all";
/** The words of a sub-agent row that the tree read did not load. The canvas note says the same. */
export const OUTLINE_SUBS_FAILED = "The subagents did not load. Open the session.";

/** AMR-20d: the words of a lane that stands under another machine than its orchestrator. */
export const laneOfWords = (orchestrator: string): string => `of ${orchestrator}`;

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
  /** AMR-21: the node id that the details show (`selectionNodeId`). Its row is selected. */
  selectedId?: string | null;
  /**
   * MCAP-3 on the List: more node ids that the selection lights, the agents of
   * the machine that the Machines panel picked (`selectionNodeIds`). Their rows are selected too.
   */
  selectedIds?: ReadonlySet<string>;
  /**
   * AMR-21: the desktop List. A person row and a machine row open the details
   * through it, and only the chevron folds. Absent (the phone), a tap folds them.
   */
  onOpenRow?: (row: OutlineRow) => void;
  /** AMR-21: a jump to a session, the trigger of the canvas. Each new `n` scrolls its row into view once. */
  focus?: { id: string; n: number } | null;
  /**
   * AMR-21: what the desktop List already scrolled to. The view that owns
   * `focus` holds it, so a new mount of the outline replays nothing. Absent
   * (the phone), the outline scrolls nothing, as before AMR-21.
   */
  scrolled?: ScrollMemory;
  /**
   * AMR-21b: a pick of the Machines panel, by its `n`. Each new `n` scrolls the
   * first selected row into view once, or the folded row that holds it.
   */
  pick?: number | null;
  /** AMR-21: the desktop List keeps its rows to a sensible width. */
  bounded?: boolean;
  /** AMR-20: "Group by machine". Absent: the outline offers no switch. */
  byMachine?: boolean;
  onByMachine?: (next: boolean) => void;
  /** MCAP-6b: the machine states of the map. A machine that is down says so on its row, and its agents draw muted. */
  machines?: readonly MachineState[];
  downIds?: ReadonlySet<string>;
  nowMs?: number;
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

/**
 * LIMIT-1c. The state of a row, with "Paused: limit" before it. The two take
 * the end of the row as one cell, and the name gives way.
 */
function StateCell({ session, folded, lead = "", children }: { session: LensSession; folded: boolean; lead?: string; children: React.ReactNode }) {
  const state = (
    <span className={folded ? COUNT_CLASS : STATUS_CLASS}>
      {lead}
      {children}
    </span>
  );
  if (!session.pausedLimit) return state;
  return (
    <span className="ml-auto flex min-w-0 items-center gap-1.5">
      <PausedLimitChip limit={session.pausedLimit} />
      {state}
    </span>
  );
}

/** The words and the icon of one row. */
/** AMR-21b: the words before the rollup of a folded row that holds selected agents. */
export const heldWords = (n: number): string => `${n} selected`;

function RowBody({ row, nameOf, held = 0, down = null, nowMs = 0 }: { row: OutlineRow; nameOf: (email: string) => string; held?: number; down?: MachineState | null; nowMs?: number }) {
  const lead = held > 0 ? `${heldWords(held)} · ` : "";
  if (row.kind === "person") {
    const name = nameOf(row.person);
    return (
      <>
        <PersonAvatar email={row.person} displayName={name} size={20} />
        <OverflowTip text={name} className="min-w-0 font-semibold text-foreground" />
        <span className={COUNT_CLASS} title={machinesTip(row)}>
          {lead}
          {rollupText(row.sessions, { machines: row.machines })}
        </span>
      </>
    );
  }
  if (row.kind === "machine") {
    const icon = <Icon name={hostKindIcon(row.place.kind)} size={14} className="shrink-0 text-muted-foreground" aria-hidden />;
    const rollupCell = (
      <span className={COUNT_CLASS}>
        {lead}
        {rollupText(row.sessions)}
      </span>
    );
    if (!machineUnnamed(row.place)) {
      return (
        <>
          {icon}
          {down ? (
            <span className="flex min-w-0 flex-col">
              <OverflowTip text={row.label} className="min-w-0 font-medium text-foreground" />
              <MachineDownWords down={down} nowMs={nowMs} />
            </span>
          ) : (
            <OverflowTip text={row.label} className="min-w-0 font-medium text-foreground" />
          )}
          {rollupCell}
        </>
      );
    }
    // AMR-20d: "Machine not named" says how to fix it, as text under the name.
    return (
      <>
        {icon}
        <span className="flex min-w-0 flex-col">
          <OverflowTip text={row.label} className="min-w-0 font-medium text-foreground" />
          <span className="text-[11px] text-muted-foreground" data-agent-machine-hint="">
            {noMachineHint(row.sessions.length)}
          </span>
        </span>
        {rollupCell}
      </>
    );
  }
  if (row.kind === "orch") {
    const s = row.session;
    return (
      <>
        <Icon name="Bot" size={13} className="shrink-0 text-muted-foreground" aria-hidden />
        <Square state={lookState(s)} />
        <OverflowTip text={s.name} className="min-w-0 font-medium text-foreground" />
        {row.team ? <TeamChip team={row.team} /> : null}
        <StateCell session={s} folded={row.folded} lead={lead}>
          {row.folded ? (row.team ? teamRollupParts(row.team).slice(1).join(" · ") : rollupText(row.lanes)) : sessionWord(s)}
        </StateCell>
      </>
    );
  }
  if (row.kind === "agent") {
    const s = row.session;
    return (
      <>
        <Square state={lookState(s)} />
        <span className="min-w-0 truncate text-foreground">{s.name}</span>
        {row.of ? (
          // AMR-20d: a lane under another machine than its orchestrator says whose it is.
          <span className="min-w-0 shrink truncate text-[11px] text-muted-foreground" title={laneOfWords(row.of.name)} data-agent-outline-of="">
            {laneOfWords(row.of.name)}
          </span>
        ) : null}
        {row.team ? <TeamChip team={row.team} /> : null}
        <StateCell session={s} folded={Boolean(row.folded)} lead={lead}>
          {row.folded ? [sessionWord(s), ...agentRollupParts(s)].join(" · ") : sessionWord(s)}
        </StateCell>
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

/** AMR-21: the kinds of row that a selection lights. */
const SELECTABLE: ReadonlySet<OutlineRow["kind"]> = new Set(["person", "machine", "orch", "agent"]);

/** AMR-21: true when the row is the node that the details show. */
export function rowPicked(row: OutlineRow, selectedId: string | null, selectedIds?: ReadonlySet<string>): boolean {
  if (!SELECTABLE.has(row.kind)) return false;
  return (selectedId !== null && row.id === selectedId) || (selectedIds?.has(row.id) ?? false);
}

/**
 * What a click on the body of a row does. A row of a session opens it. AMR-21:
 * on the desktop (`rowDetails`), a person or a machine opens its details.
 * On the phone, a tap on them folds them (§3.12.13 rule 10).
 */
export function rowPress(row: OutlineRow, rowDetails: boolean): "session" | "details" | "fold" {
  if (row.kind === "person" || row.kind === "machine") return rowDetails ? "details" : "fold";
  return "session";
}

/** AMR-21: the first row that a Find matches: an orchestrator, an agent, a sub-agent or a job that it does not dim. */
export function firstMatchId(rows: readonly OutlineRow[], find: string): string | null {
  if (!find.trim()) return null;
  const hit = rows.find((r) => (r.kind === "orch" || r.kind === "agent" || r.kind === "sub" || r.kind === "job") && r.fade !== "miss");
  return hit?.id ?? null;
}

/** AMR-21: the jump (by its `n`) and the Find that the list already scrolled to. */
export interface ListScrolled {
  n: number | null;
  find: string;
  /** AMR-21b: the pick of the Machines panel that already scrolled. */
  pick?: number | null;
}

/** AMR-21: the memory of what scrolled, held by the view that owns the jump. */
export interface ScrollMemory {
  read: () => ListScrolled;
  keep: (done: ListScrolled) => void;
}

/**
 * AMR-21b: the first row, in the order of the list, that a pick of the Machines
 * panel points at: a selected row, or the folded row that holds one. Null when
 * no row does, such as a machine with no agent on the map.
 */
export function pickRowId(rows: readonly OutlineRow[], ids: ReadonlySet<string>): string | null {
  return rows.find((r) => ids.has(r.id))?.id ?? null;
}

/**
 * AMR-21: the row to scroll into view on this render, or null. A new jump
 * (`focus.n`) wins, then a new pick of the Machines panel (AMR-21b, `pick`),
 * then a new Find. A plain click and a refresh change none of them, so they
 * never move the list. `done` holds what already scrolled, and the caller
 * writes back the answer's `done`. A pick that finds no row is still done, so a
 * later render does not scroll for an old pick.
 */
export function scrollTarget(
  rows: readonly OutlineRow[],
  focus: { id: string; n: number } | null,
  find: string,
  done: ListScrolled,
  pick: { n: number; ids: ReadonlySet<string> } | null = null,
): { id: string | null; done: ListScrolled; how?: "pick" | "center" } {
  const kept = { n: done.n, find: done.find, pick: done.pick ?? null };
  if (focus && done.n !== focus.n && rows.some((r) => r.id === focus.id)) {
    return { id: focus.id, done: { ...kept, n: focus.n }, how: "center" };
  }
  if (pick && kept.pick !== pick.n) {
    return { id: pickRowId(rows, pick.ids), done: { ...kept, pick: pick.n }, how: "pick" };
  }
  const text = find.trim();
  if (!text) return { id: null, done: { ...kept, find: "" } };
  if (done.find === text) return { id: null, done };
  const hit = firstMatchId(rows, text);
  return hit ? { id: hit, done: { ...kept, find: text }, how: "center" } : { id: null, done };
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
  const { tree, folds, subs, failed, find, onFind, onFold, onOpenSession, nameOf, tools = true, selectedId = null, selectedIds, onOpenRow, focus = null, scrolled, bounded = false, pick = null, machines, downIds, nowMs } = props;
  const rows = outlineRows(tree, folds, { find, nameOf, subs, failed });
  // AMR-21b: a folded row that hides a selected agent holds the selection, so a pick shows. The folds stay as they are.
  const everySelected = useMemo(() => {
    const all = new Set<string>(selectedIds ?? []);
    if (selectedId !== null) all.add(selectedId);
    return all;
  }, [selectedIds, selectedId]);
  const held = useMemo(() => selectionHolders(tree, folds, everySelected, findPath(tree, find, nameOf)), [tree, folds, everySelected, find, nameOf]);
  // AMR-21: on the desktop List, a jump or a new Find scrolls its row into view, once each.
  const listRef = useRef<HTMLUListElement>(null);
  useEffect(() => {
    if (!scrolled) return;
    const next = scrollTarget(
      rows,
      focus,
      find,
      scrolled.read(),
      pick === null ? null : { n: pick, ids: new Set<string>([...everySelected, ...held.keys()]) },
    );
    scrolled.keep(next.done);
    if (!next.id) return;
    const row = listRef.current?.querySelector(`[data-agent-outline-id="${CSS.escape(next.id)}"]`);
    // A pick keeps the rows in view with the least move. A jump and a Find centre their row.
    row?.scrollIntoView(
      next.how === "pick" ? { block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" } : { block: "center" },
    );
  }, [rows, focus, find, scrolled, pick, everySelected, held]);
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
      <div className={bounded ? "max-w-3xl" : undefined} data-agent-outline-body="">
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
        <ul ref={listRef} role="tree" aria-label={OUTLINE_LABEL} className="flex flex-col">
          {rows.map((row) => {
            const foldable =
              row.kind === "person" || row.kind === "machine" || (row.kind === "orch" && row.lanes.length > 0) || (row.kind === "agent" && row.folded !== null);
            const folded = foldable && "folded" in row ? Boolean(row.folded) : false;
            const foldId = row.kind === "agent" ? `u:${row.session.id}` : row.id;
            const session =
              row.kind === "orch" || row.kind === "agent" || row.kind === "sub" || row.kind === "job" || row.kind === "subrest" ? row.session : null;
            // A tap on a person or a machine folds it. A tap on an agent opens its sheet.
            // AMR-21: on the desktop, a person or a machine opens its details, and the chevron folds.
            const how = rowPress(row, Boolean(onOpenRow));
            const press =
              how === "session" && session
                ? () => onOpenSession(session)
                : how === "details" && onOpenRow
                  ? () => onOpenRow(row)
                  : () => onFold(foldId, false);
            // AMR-21: the row of the open node, as its node is selected on the canvas.
            const picked = rowPicked(row, selectedId, selectedIds);
            // AMR-21b: a folded row that holds selected agents wears the same marker, and says how many.
            const holds = held.get(row.id) ?? 0;
            return (
              <li
                key={row.id}
                role="treeitem"
                aria-level={row.depth + 1}
                aria-selected={picked}
                aria-expanded={foldable ? !folded : undefined}
                data-agent-outline-row={row.kind}
                data-agent-fade={row.fade}
                data-agent-outline-id={row.id}
                data-agent-outline-selected={picked ? "" : undefined}
                data-agent-outline-holds={holds > 0 ? holds : undefined}
                className={`flex min-h-9 scroll-mb-20 scroll-mt-2 items-center gap-1 border-b border-border ${INDENT[row.depth]} ${row.fade === "miss" ? "opacity-40" : row.fade === "quiet" || ("session" in row && downIds?.has(row.session.id)) ? "opacity-60" : ""}${bounded ? " pr-2" : ""}${picked || holds > 0 ? " bg-primary/10" : ""}`}
              >
                <span className="flex w-6 shrink-0 justify-center">
                  {foldable ? <Chevron folded={folded} name={rowName(row, nameOf)} onFold={(deep) => onFold(foldId, deep)} /> : null}
                </span>
                <span
                  role="button"
                  tabIndex={0}
                  onClick={press}
                  onKeyDown={pressKeys(press)}
                  // `cc-link`: the one focus ring of the product, as the controls beside it.
                  // LIMIT-1c: on a narrow screen, the chip and the state of a paused row take a second line.
                  className={`cc-link flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 rounded-sm py-1.5 text-xs ${"session" in row && row.session.pausedLimit ? "flex-wrap" : ""}`}
                >
                  <RowBody row={row} nameOf={nameOf} held={holds} down={row.kind === "machine" ? downOf(machines, row.sessions[0]?.person ?? "", row.place.host) : null} nowMs={nowMs} />
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

export default AgentsOutline;
