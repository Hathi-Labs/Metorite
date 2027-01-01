"use client";

/**
 * The Agents view · the map (WS-MCP AMR-5, `agent_coordination.md` §3.12.8).
 *
 * Reading this as: everyone's work as one mind map, left to right: the scope,
 * the person, the orchestrator, the agent and its sub-agents. The layout is the
 * pure `layoutGraph`. `@xyflow/react` pans and zooms it (§3.12.4 rule 6), as the
 * map of SW-103 does. Each node folds in place with one chevron.
 *
 * AMR-4 (§3.12.9): an agent opens its sub-agent rows. Under 60 % zoom the cards
 * show their names only.
 *
 * AMR-9 (task 4227): the delivery rail at the right says who holds the work
 * now. A click on a station filters the map to the cards it holds. A click on
 * a People row opens the questions. Each card draws at most one baton line.
 *
 * AMR-7 (task 4208): under All, the map is the whole tree, with a machine
 * level between the person and the orchestrator. Each parent node keeps its
 * chevron. Shift and a click on a chevron folds or opens the whole branch. A
 * click on a node selects it and never changes the scope. A minimap shows
 * where the view is, and only the nodes on screen draw.
 *
 * AMR-8 (task 4209): on the whole map, each team draws inside one frame, with
 * the chip of its topology and its count. The chevron of the frame rolls the
 * team into its orchestrator card, which says "Pipeline · 3 agents · working".
 * A line between two cards says its SW-115 kind: hands off to, verifies,
 * reviews or merges.
 *
 * LIMIT-1c (task 4704): a paused session says "Paused: limit", and a machine
 * node of a machine with a Claude limit shows the red badge of
 * `MachineLimitBadges`.
 *
 * ⚠️ **Read only.** Nothing drags, connects or edits. A click selects a node,
 * and the details open beside the map.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BaseEdge,
  Background,
  EdgeLabelRenderer,
  Handle,
  MiniMap,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  getBezierPath,
  useReactFlow,
  useStore,
  type Edge,
  type EdgeProps,
  type FitViewOptions,
  type Node,
  type NodeHandle,
  type NodeProps,
} from "@xyflow/react";
import { LineHover } from "./LineHover";
import "@xyflow/react/dist/style.css";
import { useTheme } from "next-themes";

import Icon from "@/components/Icon";
import { PersonAvatar } from "@/components/room/Identity";
import Button from "@/components/ui/Button";
import { TOKEN_FLOW_THROUGH } from "@/app/workflows/lib/canvasLook";
import { AGENT_PAUSED_LIMIT, agentLineStroke } from "@/lib/statusAccent";
import { TYPE } from "@/lib/typeScale";
import { relativeTime } from "@/lib/taskCard";

import {
  type StationKey,
  NO_DATA_MARK,
  ageWords,
  personRowText,
  stationText,
  toneChip,
  toneKey,
  toneMark,
  toneWord,
} from "../lib/agentBaton";
import {
  DOWN_SLOTS,
  type Graph,
  type GraphEdge,
  type GraphEdgeKind,
  type GraphFrame,
  type GraphNode,
  type GraphOptions,
  GRAPH_W,
  layoutGraph,
  relatedNodes,
} from "../lib/agentGraph";
import { CURVE_R, type HitLine, type Pt, arrowHead, branchFromTrunk, levelEnds, nodeHandles, roundedPath } from "../lib/agentLines";
import { limitSpoken } from "../lib/agentMachines";
import { pausedLimitText } from "../lib/agentRuns";
import {
  type LensModel,
  type LensSession,
  type LensState,
  activeCount,
  cardFact,
  countStates,
  downWords,
  hasDown,
  jobTotal,
  lensWord,
  sessionWord,
  machineWord,
  mapEdge,
  subRowWords,
  workLine,
} from "../lib/agentLenses";
import { jobRowWords } from "../lib/agentDownstream";
import {
  NO_DATA,
  NO_ONE_WAITS,
  OLDEST_WORD,
  PEOPLE_STATION,
  STATION_WORDS,
  WAITS_ON_WORD,
  childStartedWhen,
  contextPlace,
} from "../lib/agentMap";
import { hostKindIcon, hostKindWord, hostSourceWord } from "../lib/agentPlace";
import { NAMES_ONLY_BELOW, subTotals } from "../lib/agentScale";
import { agentRollupParts, isNeedsYou, machineUnnamed, machinesTip, noMachineHint, personFootParts, rollupParts, rollupText } from "../lib/agentTree";
import { elsewhereShort, elsewhereWords, teamCountWords, teamRollupParts, topologyChip } from "../lib/agentTeams";
import { EVERYONE } from "./AgentDetails";
import { JobLine, JobLink } from "./AgentJobs";
import { CARD_FACE, COUNT_CHIP, COUNT_ROOM, CardFact, CountLine, DownShort, FootPills, HeadAge, MachineChip, PausedLimitChip, RoleChip, STATE_PILL, SessionCard, WORK_LINE_CLASS, narrowCount, ZoomCue, hasZoomCue, pressKeys } from "./AgentSessionCard";
import { machineDownWords } from "../lib/machineStates";
import { MachineDownWords } from "./MachineDown";
import { MachineLimitBadges } from "./MachineLimit";
import { BucketRow, Square, Squares, TileCounts, rowSquares } from "./AgentSquares";

export const GRAPH_LABEL = "Map of people, orchestrators and agents";
export { EVERYONE };
export const LEGEND_LABEL = "Legend";
const LINE: Record<GraphEdgeKind, string> = {
  tree: "color-mix(in srgb, var(--muted-foreground) 45%, transparent)",
  dispatch: "color-mix(in srgb, var(--muted-foreground) 70%, transparent)",
  baton: agentLineStroke(toneKey("ok")),
  trunk: agentLineStroke(toneKey("ok")),
};
/** AMR-9: a baton line is dashed, so it never reads as a dispatch line. */
const BATON_DASH = "5 4";


/** What a node can ask of the map. */
export interface NodeActions {
  onPick: (node: GraphNode) => void;
  /** Folds or unfolds the node in place. AMR-7: `deep` (Shift and a click) does the whole branch. */
  onFold: (node: GraphNode, deep?: boolean) => void;
  onHover: (id: string | null) => void;
  /** AMR-4: opens or closes the sub-agents of a session. */
  onToggleSubs: (sessionId: string) => void;
  /** Opens the "idle or done" node of a person, or closes it. */
  onRest: (person: string) => void;
  onBucket: (person: string, state: LensState, next: number) => void;
  onPickSession: (session: LensSession) => void;
  /** Opens the details of a session by its id. */
  onPickId: (sessionId: string) => void;
  /** AMR-9: a click on a station sets or clears the station filter. */
  onStation?: (key: StationKey) => void;
  /** AMR-9: a click on a People row opens the questions of that person. */
  onPersonRow?: (person: string) => void;
  /** AMR-20: a click on the host chip of a card opens the card of its machine. */
  onMachine?: (session: LensSession) => void;
}

interface NodeData extends Record<string, unknown>, NodeActions {
  node: GraphNode;
  selected: boolean;
  dim: boolean;
  nowMs: number;
  nameOf: (email: string) => string;
  subsOpen: boolean;
  namesOnly: boolean;
  /** AMR-9: the sessions that a baton line can reach (`Graph.reach`). */
  reach: ReadonlySet<string> | null;
}

/** "47 agents · 4 active". */
export function agentTotals(sessions: readonly LensSession[]): string {
  const n = sessions.length;
  return `${n} ${n === 1 ? "agent" : "agents"} · ${activeCount(sessions)} active`;
}

const needWord = (n: number): string => (n === 1 ? "1 needs you" : `${n} need you`);

const subagentWord = (n: number): string => `${n} ${n === 1 ? "subagent" : "subagents"}`;

/** "idle or done" for a fold under the Active switch. */
export const restWord = (node: { count: number; open: boolean }): string =>
  `${node.open ? "Hide " : ""}${node.count} idle or done`;

/** AMR-7: the tip of a chevron, which says what Shift does. */
export const CHEVRON_TIP = "Shift and click: the whole branch";

/**
 * AMR-7. The large rollup must fit its card at the zoom of Fit. These are the
 * line heights in px of the classes that draw it (`text-xl` for the name,
 * `text-lg leading-tight` for the rollup), and the lines that each card gives
 * the parts after "needs you". Fence: `AgentMapNodes.test.ts`.
 */
export const ROLLUP_FIT = { nameLine: 28, line: 22.5, pad: 12, person: 2, orch: 1, team: 2 } as const;

/**
 * AMR-22 (task 4781). The height budget of a folded person card, which has a
 * fixed height (`GRAPH_H.card`). `scaled` values are rem, so they follow the
 * density. `fixed` values are px: the avatar, the border and the 11px lines.
 * The counts can take `countLines` lines, and the squares take one row.
 * Fence: `AgentMapNodes.test.ts`.
 */
export const CARD_FIT = {
  scaled: { pad: 12, name: 20, gaps: 12, square: 10 },
  fixed: { border: 2, avatar: 28, text: 16.5, more: 11 },
  countLines: 3,
} as const;

/** AMR-22: the px that the worst folded person card needs at density `unit`. */
export function cardNeeds(unit: number): number {
  const { scaled, fixed, countLines } = CARD_FIT;
  const head = Math.max(fixed.avatar, scaled.name * unit + fixed.text);
  const row = Math.max(scaled.square * unit, fixed.more);
  // The border, the padding and 3 gaps, then the head, the counts, the squares and the foot.
  return fixed.border + (scaled.pad + scaled.gaps) * unit + head + countLines * fixed.text + row + fixed.text;
}

/** AMR-22: the one row of squares of a folded person card. The rest read "+N". */
function CardSquares({ node, data }: { node: Extract<GraphNode, { kind: "person" }>; data: NodeData }) {
  // The width of the node is that of the layout, which takes the density.
  const max = rowSquares(node.sessions.length, node.w, node.w / GRAPH_W.person);
  return (
    <span className="min-w-0">
      <Squares row sessions={node.sessions} nowMs={data.nowMs} max={max} onPick={data.onPickSession} />
    </span>
  );
}

/**
 * AMR-7. The rollup of a folded node of the whole map. Under 60 % zoom the
 * card shows its name only, so the rollup draws large. "Needs you" comes
 * first, on a line of its own in the warning tone, so no cut ever hides it.
 * The other parts wrap and clamp to `lines` lines. The title holds the full
 * text.
 */
export function Rollup({
  parts,
  large,
  lines = 2,
  tip,
  all = parts,
}: {
  parts: readonly string[];
  large: boolean;
  lines?: 1 | 2;
  tip?: string;
  /** AMR-22: the parts that the title says, when the line shows fewer of them. */
  all?: readonly string[];
}) {
  // AMR-20: a tip adds what the parts leave out, such as the agents with no machine named.
  const full = tip ? `${all.join(" · ")} (${tip})` : all.join(" · ");
  if (!large) {
    return (
      <span data-agent-rollup="" title={full} className="truncate text-[11px] text-muted-foreground">
        {parts.map((part, i) => (
          <span key={part} className={isNeedsYou(part) ? "text-warning" : undefined}>
            {part}
            {i < parts.length - 1 ? " · " : ""}
          </span>
        ))}
      </span>
    );
  }
  const need = parts.find(isNeedsYou);
  const rest = parts.filter((part) => !isNeedsYou(part)).join(" · ");
  return (
    <span data-agent-rollup="large" title={full} className="flex min-w-0 flex-col text-lg leading-tight">
      {need ? (
        <span data-agent-rollup-need="" className="truncate text-warning">
          {need}
        </span>
      ) : null}
      <span data-agent-rollup-rest="" className={`text-muted-foreground ${lines === 1 ? "line-clamp-1" : "line-clamp-2"}`}>
        {rest}
      </span>
    </span>
  );
}

/** The one chevron of a node that folds in place. Shift and a click (`deep`) folds the whole branch. */
function Chevron({
  folded,
  name,
  onClick,
  foldId,
}: {
  folded: boolean;
  name: string;
  onClick: (deep: boolean) => void;
  /** AMR-8: the node whose fold it holds, so the focus can follow the fold to the chevron that holds it next. */
  foldId: string;
}) {
  return (
    <Button
      data-agent-fold={foldId}
      variant="ghost"
      size="icon-xs"
      icon={folded ? "ChevronRight" : "ChevronDown"}
      aria-label={`${folded ? "Unfold" : "Fold"} ${name}`}
      aria-expanded={!folded}
      title={CHEVRON_TIP}
      data-agent-chevron=""
      onClick={(e) => onClick(e.shiftKey)}
      className="!absolute right-1.5 top-1.5 z-10"
    />
  );
}

function ring(selected: boolean): string {
  return selected ? "ring-2 ring-primary ring-offset-2 ring-offset-background" : "";
}

export function GraphCard({ data }: { data: NodeData }) {
  const { node, selected, nowMs, nameOf, onPick, onFold, subsOpen, namesOnly, onToggleSubs } = data;
  const pick = () => onPick(node);
  const fold = (deep: boolean) => onFold(node, deep);
  if (node.kind === "station" || node.kind === "people" || node.kind === "personrow" || node.kind === "trunk") {
    return <RailCard data={data} />;
  }
  if (node.kind === "session") {
    // AMR-7: an agent whose sub-agent rows are folded says what it holds, at every zoom.
    // AMR-6: on the whole map (`subsOpen` set), its jobs unfold with its sub-agents.
    const whole = node.subsOpen !== undefined;
    const subsFolded = node.subsOpen === false && hasDown(node.session);
    return (
      <div className="relative h-full">
      <SessionCard
        session={node.session}
        nowMs={nowMs}
        selected={selected}
        onOpen={pick}
        subsOpen={subsOpen}
        onToggleSubs={() => onToggleSubs(node.session.id)}
        namesOnly={namesOnly}
        onMap
        inScope={data.reach}
        jobsUnfold={whole}
        onMachine={data.onMachine ? () => data.onMachine?.(node.session) : undefined}
      />
        {subsFolded && namesOnly ? (
          <span
            data-agent-rollup="large"
            className="pointer-events-none absolute inset-x-2.5 bottom-1.5 truncate text-base text-muted-foreground"
          >
            {agentRollupParts(node.session).join(" · ")}
          </span>
        ) : null}
      </div>
    );
  }
  if (node.kind === "rest") {
    const word = restWord(node);
    const toggle = () => data.onRest(node.person);
    return (
      <div
        role="button"
        tabIndex={0}
        aria-expanded={node.open}
        aria-label={node.open ? word : `Show ${word}`}
        onClick={toggle}
        onKeyDown={pressKeys(toggle)}
        data-agent-rest={node.person}
        className="flex h-full w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-border bg-card px-2.5 text-xs text-muted-foreground hover:bg-secondary"
      >
        <span className="truncate">{node.open ? word.replace(/^Hide /, "") : word}</span>
        <span className="shrink-0 font-medium text-primary">{node.open ? "Hide" : "Show"}</span>
      </div>
    );
  }
  if (node.kind === "bucket") {
    const n = node.sessions.length;
    const word = `+${n} ${lensWord(node.state).toLowerCase()}`;
    return (
      <BucketRow
        word={word}
        sessions={node.sessions}
        nowMs={nowMs}
        max={namesOnly ? 0 : n > 24 ? 12 : 16}
        onOpen={() => data.onBucket(node.person, node.state, node.next)}
        onPick={data.onPickSession}
      />
    );
  }
  if (node.kind === "job") {
    // AMR-6: one external job of the agent. The click opens the agent; the link opens the job.
    const open = () => data.onPickId(node.sessionId);
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={open}
        onKeyDown={pressKeys(open)}
        aria-label={jobRowWords(node.row, childStartedWhen(node.row.age, nowMs))}
        data-agent-graph-sub="job"
        data-agent-job-kind={node.row.job}
        className="flex h-full w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md border border-border bg-card px-2 text-xs text-foreground shadow-sm hover:bg-secondary"
      >
        <JobLine row={node.row} nowMs={nowMs} compact={namesOnly} />
        {namesOnly ? null : <JobLink row={node.row} />}
      </div>
    );
  }
  if (node.kind === "sub" || node.kind === "submore" || node.kind === "subnote") {
    const open = () => data.onPickId(node.sessionId);
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={open}
        onKeyDown={pressKeys(open)}
        data-agent-graph-sub={node.kind}
        className="flex h-full w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-md border border-border bg-card px-2 text-xs text-foreground shadow-sm hover:bg-secondary"
      >
        {node.kind === "sub" ? (
          <>
            <Square state={node.row.state} />
            <span className="min-w-0 truncate font-medium" title={subRowWords(node.row, childStartedWhen(node.row.age, nowMs))}>
              {node.row.name}
            </span>
            {namesOnly ? null : <span className="shrink-0 text-muted-foreground">{lensWord(node.row.state)}</span>}
          </>
        ) : node.kind === "submore" ? (
          <span className="truncate text-primary">+{node.count} more · open the list</span>
        ) : (
          <span className="truncate text-muted-foreground">
            {node.failed ? "The subagents did not load. Open the session." : "Loading the subagents…"}
          </span>
        )}
      </div>
    );
  }
  if (node.kind === "root") {
    const name = node.person ? nameOf(node.person) : EVERYONE;
    const need = countStates(node.sessions).you;
    const subs = subTotals(node.sessions).total;
    return (
      <div className="relative h-full">
        <div
          role="button"
          tabIndex={0}
          aria-pressed={selected}
          aria-label={`${name}. ${agentTotals(node.sessions)}.${need > 0 ? ` ${needWord(need)}.` : ""} ${subagentWord(subs)}.`}
          onClick={pick}
          onKeyDown={pressKeys(pick)}
          data-agent-graph-root=""
          className={`flex h-full w-full cursor-pointer flex-col justify-center gap-0.5 rounded-lg border-2 border-border bg-card px-2.5 text-left shadow-sm hover:shadow-md ${ring(selected)}`}
        >
          <span className="flex min-w-0 items-center gap-1.5 pr-6">
            {/* AMR-22: the name at 20px needs the room of the icon on this narrow card. */}
            {namesOnly ? null : <Icon name={node.person ? "User" : "Users"} size={15} className="shrink-0 text-muted-foreground" aria-hidden />}
            <span title={name} className={`truncate font-semibold text-foreground ${namesOnly ? "text-xl" : "text-sm"}`}>{name}</span>
          </span>
          {namesOnly ? null : (
            <>
              <span className="text-[11px] text-muted-foreground">{agentTotals(node.sessions)}</span>
              {need > 0 ? <span className="text-[11px] text-warning">{needWord(need)}</span> : null}
              <span className="text-[11px] text-muted-foreground">{subagentWord(subs)}</span>
            </>
          )}
        </div>
        {node.canFold ? <Chevron folded={node.folded} name={name} onClick={fold} foldId={node.id} /> : null}
      </div>
    );
  }
  if (node.kind === "person") {
    const name = nameOf(node.person);
    /** AMR-7: the person card of the whole map. */
    const whole = node.machines !== undefined;
    const personTip = machinesTip({ machines: node.machines ?? 0, unnamed: node.unnamed ?? 0 });
    const counts = countStates(node.sessions);
    const subs = subTotals(node.sessions).total;
    return (
      <div className="relative h-full">
        <div
          role="button"
          tabIndex={0}
          aria-pressed={selected}
          aria-label={`${name}. ${agentTotals(node.sessions)}.${counts.you > 0 ? ` ${needWord(counts.you)}.` : ""}`}
          onClick={pick}
          onKeyDown={pressKeys(pick)}
          data-agent-graph-person={node.folded ? "folded" : "open"}
          className={`flex h-full w-full cursor-pointer flex-col justify-center gap-1 rounded-lg border border-border bg-card px-2.5 py-1.5 text-left shadow-sm hover:shadow-md ${ring(selected)}`}
        >
          {/* AMR-5c: only the name keeps clear of the chevron, so the count line shows 3 and 4 digits. */}
          <span className="flex min-w-0 items-center gap-2">
            <PersonAvatar email={node.person} displayName={name} size={28} />
            <span className="flex min-w-0 flex-col">
              <span title={name} className={`truncate pr-6 font-semibold text-foreground ${namesOnly ? "text-xl" : "text-sm"}`}>{name}</span>
              {namesOnly ? null : (
                <span className="truncate text-[11px] text-muted-foreground" title={agentTotals(node.sessions)}>
                  {agentTotals(node.sessions)}
                </span>
              )}
            </span>
          </span>
          {whole && node.folded ? (
            namesOnly ? (
              <Rollup parts={rollupParts(node.sessions, { machines: node.machines })} large lines={ROLLUP_FIT.person} tip={personTip} />
            ) : (
              <>
                <TileCounts counts={counts} />
                <CardSquares node={node} data={data} />
                <Rollup
                  parts={personFootParts(node.sessions, { machines: node.machines })}
                  all={rollupParts(node.sessions, { machines: node.machines })}
                  large={false}
                  tip={personTip}
                />
              </>
            )
          ) : namesOnly ? null : node.folded ? (
            <>
              <TileCounts counts={counts} />
              <CardSquares node={node} data={data} />
              <span className="truncate text-[11px] text-muted-foreground">{subagentWord(subs)}</span>
            </>
          ) : (
            <span className="flex min-w-0 gap-2 whitespace-nowrap text-[11px] text-muted-foreground">
              {counts.you > 0 ? <span className="text-warning">{needWord(counts.you)}</span> : null}
              <span className="truncate">{subagentWord(subs)}</span>
            </span>
          )}
        </div>
        {node.canFold ? <Chevron folded={node.folded} name={name} onClick={fold} foldId={node.id} /> : null}
      </div>
    );
  }
  if (node.kind === "machine") {
    // AMR-7: one machine of one person on the whole map. The rollup shows open or folded.
    const kind = hostKindWord(node.place.kind);
    const source = hostSourceWord(node.place.source);
    const rollup = rollupText(node.sessions);
    // AMR-20d: "Machine not named" says how to fix it, in its tip and its spoken label.
    const unnamed = machineUnnamed(node.place);
    const hint = unnamed ? noMachineHint(node.sessions.length) : undefined;
    // LIMIT-1c: the limits of the machine, in words for a screen reader.
    // MCAP-6b: a machine that went down says so first, in the error tone.
    const down = node.down ?? null;
    const limited = (node.limits ?? []).map((limit) => ` ${limitSpoken(limit, nowMs)}.`).join("");
    return (
      <div className="relative h-full">
        <div
          role="button"
          tabIndex={0}
          aria-pressed={selected}
          aria-label={`Machine ${node.label}${node.place.kind ? `, ${kind}` : ""}${source ? `, ${source}` : ""}.${down ? ` ${machineDownWords(down, nowMs)}` : ""} ${rollup}.${limited}${hint ? ` ${hint}` : ""}`}
          title={hint}
          data-agent-machine-hint={hint ? "" : undefined}
          onClick={pick}
          onKeyDown={pressKeys(pick)}
          data-agent-graph-machine={node.folded ? "folded" : "open"}
          className={`flex h-full w-full cursor-pointer flex-col justify-center gap-0.5 rounded-lg border ${down ? "border-destructive" : "border-border"} bg-card px-2.5 text-left shadow-sm hover:shadow-md ${ring(selected)}`}
        >
          <span className="flex min-w-0 items-center gap-1.5 pr-6">
            <Icon name={hostKindIcon(node.place.kind)} size={14} className="shrink-0 text-muted-foreground" aria-hidden />
            {/* AMR-20d: a machine name wraps to two lines on its node, so "Machine not named" and a long host read whole at Fit. */}
            <span
              title={unnamed ? undefined : node.label}
              className={`line-clamp-2 min-w-0 leading-tight [overflow-wrap:anywhere] font-semibold text-foreground ${namesOnly ? "text-xl" : "text-sm"}`}
              data-agent-machine-name=""
            >
              {node.label}
            </span>
          </span>
          {down ? <MachineDownWords down={down} nowMs={nowMs} large={namesOnly} /> : null}
          {namesOnly ? (
            // Under 60 % zoom only a folded machine keeps its rollup: an open one shows what it holds.
            node.folded ? (
              <span data-agent-rollup="large" title={rollup} className="truncate text-base text-muted-foreground">
                {rollup}
              </span>
            ) : null
          ) : (
            // AMR-22: the rollup of a machine wraps to a second line, and its title says it all.
            <span data-agent-rollup="" title={rollup} className="line-clamp-2 text-[11px] text-muted-foreground">
              {rollup}
            </span>
          )}
          <MachineLimitBadges limits={node.limits} nowMs={nowMs} />
        </div>
        {node.canFold ? <Chevron folded={node.folded} name={`machine ${node.label}`} onClick={fold} foldId={node.id} /> : null}
      </div>
    );
  }
  if (node.kind === "context") {
    // AMR-5b: an orchestrator outside the project. No chevron: it never folds.
    const c = node.context;
    return (
      <div
        role="button"
        tabIndex={0}
        aria-pressed={selected}
        aria-label={`Orchestrator ${c.name}. ${contextPlace(c.project)}.`}
        onClick={pick}
        onKeyDown={pressKeys(pick)}
        data-agent-graph-context={c.id}
        className={`${CARD_FACE} ${ring(selected)}`}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          <Icon name="Bot" size={13} className="shrink-0 text-muted-foreground" aria-hidden />
          <span className={`min-w-0 truncate font-semibold ${namesOnly ? "text-xl" : "text-sm"}`}>{c.name}</span>
        </span>
        {namesOnly ? null : (
          <>
            <span className="truncate text-xs text-muted-foreground">{contextPlace(c.project)}</span>
          </>
        )}
      </div>
    );
  }
  if (node.kind !== "orch") return null;
  const s = node.session;
  const place = `${machineWord(s)}${s.model ? ` · ${s.model}` : ""}`;
  const fact = cardFact(s, nowMs, data.reach);
  // AMR-7: a folded orchestrator of the whole map says what it holds, as a rollup.
  // AMR-8: a rolled-up team says its topology, its agents and its most urgent state.
  // AMR-20d: a team across machines speaks for the whole team. It says its lanes
  // here (the ones its chevron folds) and its lanes on other machines.
  const apart = node.apart ?? 0;
  const elsewhere = apart > 0 ? elsewhereWords(apart) : "";
  const here = node.folded ? `${node.hidden} folded here` : `${node.members.length - 1} here`;
  const teamParts = node.team ? teamRollupParts(node.team, apart > 0 ? [here, elsewhere] : undefined) : null;
  const folded =
    node.subsOpen !== undefined
      ? teamParts
        ? teamParts.join(" · ")
        : [rollupText(node.members.slice(1)), elsewhere].filter(Boolean).join(" · ")
      : `${node.hidden} ${node.hidden === 1 ? "agent" : "agents"} folded`;
  // AMR-20d: a team with no frame shows its topology chip on its head card, with the words of a frame.
  const spreadChip = node.team && apart > 0 ? topologyChip(node.team) : null;
  const spreadTip = node.team && spreadChip ? `Team ${spreadChip}: ${teamCountWords(node.team)}, ${elsewhere}` : "";
  // AMR-20d: the line of the spread says the chip and the count elsewhere, so the rollup says neither again.
  const spreadParts = apart > 0 ? (node.team ? teamRollupParts(node.team, [here]).slice(1) : rollupParts(node.members.slice(1))) : null;
  const spreadLine =
    apart > 0 ? (
      // Its own line under the name: it never covers the sub-agent button, the wait fact or the role chip.
      <span className="flex min-w-0 items-center gap-1.5 pr-7" data-agent-head-spread="">
        {spreadChip ? (
          <span data-agent-team-chip="" title={spreadTip} className={`${HEAD_TEAM_CHIP_CLASS} ${namesOnly ? "text-sm" : "text-[11px]"}`}>
            {spreadChip}
          </span>
        ) : null}
        <span
          title={elsewhere}
          data-agent-orch-elsewhere=""
          className={`shrink-0 whitespace-nowrap text-muted-foreground ${namesOnly ? "text-sm" : "text-[11px]"}`}
        >
          {elsewhereShort(apart)}
        </span>
      </span>
    ) : null;
  const age = relativeTime(s.lastAt, nowMs);
  // AMR-6: on the whole map (`subsOpen` set), the jobs of the orchestrator unfold with its sub-agents.
  const unfolds = node.subsOpen !== undefined ? hasDown(s) : s.subs.total > 0;
  // AMR-22: this card is narrower, so a failure alone, or a job, also gives the narrow count.
  const shortCount = narrowCount(s, fact) || s.subs.failed > 0 || jobTotal(s) > 0;
  return (
    <div className="relative h-full">
      <div data-agent-edge={mapEdge(s.state).edge ?? undefined} data-agent-graph-orch={s.state} className={`h-full rounded-lg ${mapEdge(s.state).border} ${ring(selected)}`}>
        <div
          role="button"
          tabIndex={0}
          aria-pressed={selected}
          aria-label={`Orchestrator ${s.name}. ${sessionWord(s)}.${s.pausedLimit ? ` ${pausedLimitText(s.pausedLimit)}.` : ""}${fact && !s.stopped ? ` ${fact}.` : ""} ${workLine(s, nowMs)}. Machine ${place}.${node.folded ? ` ${folded}.` : ""}${spreadTip ? ` ${spreadTip}.` : !node.folded && elsewhere ? ` ${elsewhere}.` : ""}`}
          onClick={pick}
          onKeyDown={pressKeys(pick)}
          className={CARD_FACE}
        >
          {/* The room at the right is that of the chevron and the sub-agent button. */}
          <span className="flex min-w-0 items-center gap-1.5 pr-7">
            {namesOnly && hasZoomCue(s.state) ? (
              <ZoomCue state={s.state} />
            ) : namesOnly && s.pausedLimit ? (
              // LIMIT-1c: under 60 % zoom the chip has no room, so its glyph leads the name.
              <span data-agent-paused={s.pausedLimit} title={pausedLimitText(s.pausedLimit)} className="shrink-0 text-destructive">
                <Icon name={AGENT_PAUSED_LIMIT.icon} size={18} aria-hidden />
              </span>
            ) : (
              <Icon name="Bot" size={13} className="shrink-0 text-muted-foreground" aria-hidden />
            )}
            <span className={`min-w-0 truncate font-semibold ${namesOnly ? "text-xl" : "text-sm"}`}>{s.name}</span>
            {namesOnly ? null : <HeadAge narrow state={s.state} age={age} />}
          </span>
          {spreadLine}
          {namesOnly && node.folded && node.subsOpen !== undefined ? (
            spreadParts ? (
              <Rollup parts={spreadParts} large lines={ROLLUP_FIT.orch} />
            ) : teamParts && node.team ? (
              // AMR-8: the large rollup of a team leaves "(inferred)" to its title, so its parts fit two lines.
              <Rollup parts={teamRollupParts({ ...node.team, inferred: false }, apart > 0 ? [here, elsewhere] : undefined)} large lines={ROLLUP_FIT.team} />
            ) : (
              <Rollup parts={[...rollupParts(node.members.slice(1)), ...(elsewhere ? [elsewhere] : [])]} large lines={ROLLUP_FIT.orch} />
            )
          ) : null}
          {namesOnly ? null : (
            <>
              <span className="flex min-w-0 items-center gap-1.5">
                <span className={WORK_LINE_CLASS}>{workLine(s, nowMs)}</span>
                <MachineChip session={s} onOpen={data.onMachine ? () => data.onMachine?.(s) : undefined} />
              </span>
              <span className="flex min-w-0 items-baseline gap-2 text-[11px] text-muted-foreground">
                {node.folded && node.subsOpen !== undefined && spreadParts ? (
                  <Rollup parts={spreadParts} large={false} />
                ) : node.folded && teamParts ? (
                  // AMR-8: a rolled-up team says its rollup on its own line, cut with a title.
                  <Rollup parts={teamParts} large={false} />
                ) : (
                  <>
                    {node.folded ? <span className="shrink-0">{folded}</span> : null}
                    <CountLine counts={countStates(node.members)} />
                  </>
                )}
              </span>
              <span className="flex h-5 min-w-0 items-center gap-1.5" data-agent-card-foot="">
                <FootPills>
                  <PausedLimitChip limit={s.pausedLimit} />
                  <CardFact session={s} nowMs={nowMs} inScope={data.reach} />
                  {s.pausedLimit ? null : <RoleChip role={s.role} />}
                </FootPills>
                {/* Holds the room of the count button, which sits above the card. */}
                {unfolds ? (
                  <span aria-hidden className={`${COUNT_CHIP} ${COUNT_ROOM} ml-auto`}>
                    <DownShort session={s} icon="GitFork" short={shortCount} />
                  </span>
                ) : null}
              </span>
            </>
          )}
        </div>
      </div>
      {node.canFold ? (
        // AMR-20d: with lanes on other machines, the chevron folds its lanes here only, and says so.
        <Chevron folded={node.folded} name={apart > 0 ? `${s.name}, its lanes on this machine only` : s.name} onClick={fold} foldId={node.id} />
      ) : null}
      {unfolds && !namesOnly ? (
        <Button
          variant="ghost"
          size="none"
          selected={subsOpen}
          aria-expanded={subsOpen}
          aria-label={`${subsOpen ? "Hide" : "Show"} ${downWords(s)} of ${s.name}`}
          title={downWords(s)}
          data-agent-sub-toggle={s.id}
          onClick={() => onToggleSubs(s.id)}
          layout={`!absolute bottom-1.5 right-2.5 z-10 flex ${COUNT_CHIP} items-center`}
        >
          <DownShort session={s} icon={subsOpen ? "ChevronDown" : "GitFork"} short={shortCount} />
        </Button>
      ) : null}
    </div>
  );
}

/** "3 lines drawn": the words of a trunk chip. */
export const linesWord = (n: number): string => `${n} ${n === 1 ? "line" : "lines"} drawn`;

/** AMR-9. A station, the People head, a People row or a trunk node of the rail. */
function RailCard({ data }: { data: NodeData }) {
  const { node, namesOnly, nameOf } = data;
  if (node.kind === "trunk") {
    return (
      // The chip counts the lines that the map draws. The station counts every
      // session in scope that it holds, folded or not (`batonBoard`).
      <span
        role="img"
        aria-label={linesWord(node.count)}
        title={linesWord(node.count)}
        data-agent-trunk={node.target}
        data-agent-tone={node.tone}
        className={`${STATE_PILL} h-full w-full justify-center ${toneChip(node.tone)}`}
      >
        {node.count}
      </span>
    );
  }
  if (node.kind === "people") {
    return (
      <div data-agent-people-station="" className="flex h-full w-full items-center gap-1.5 px-1 text-xs font-semibold text-muted-foreground">
        <Icon name="Users" size={13} aria-hidden />
        <span>{PEOPLE_STATION}</span>
        {node.count === 0 && !namesOnly ? <span className="font-normal">· {NO_ONE_WAITS}</span> : null}
      </div>
    );
  }
  if (node.kind === "personrow") {
    const row = node.row;
    const text = personRowText(row, nameOf);
    const open = () => data.onPersonRow?.(row.person);
    const name = nameOf(row.person);
    return (
      <div
        role="button"
        tabIndex={0}
        aria-label={text}
        onClick={open}
        onKeyDown={pressKeys(open)}
        data-agent-person-row={row.person}
        data-agent-tone={row.tone}
        className="flex h-full w-full cursor-pointer items-center gap-2 rounded-lg border border-border bg-card px-2 text-left text-xs shadow-sm hover:shadow-md"
      >
        <span aria-hidden className={`size-2 shrink-0 rounded-full ${toneMark(row.tone)}`} />
        {namesOnly ? null : <PersonAvatar email={row.person} displayName={name} size={20} />}
        <span className={`min-w-0 flex-1 truncate font-medium text-foreground ${namesOnly ? "text-xl" : ""}`}>{name}</span>
        <span aria-hidden data-agent-rail-count="" className={`shrink-0 font-semibold text-foreground ${namesOnly ? "text-xl" : ""}`}>
          {row.count}
        </span>
        {!namesOnly && row.oldestS !== null ? (
          <span className="shrink-0 text-muted-foreground">{ageWords(row.oldestS)}</span>
        ) : null}
        {/* The word, not only the colour: in light mode the amber and red tokens look alike. */}
        {!namesOnly && row.tone !== "ok" ? (
          <span data-agent-row-word="" className={`${STATE_PILL} shrink-0 ${toneChip(row.tone)}`}>{toneWord(row.tone)}</span>
        ) : null}
      </div>
    );
  }
  if (node.kind !== "station") return null;
  const row = node.row;
  const can = row.count > 0;
  const press = () => data.onStation?.(row.key);
  return (
    <div
      role="button"
      tabIndex={can ? 0 : -1}
      aria-disabled={!can}
      aria-pressed={node.picked}
      aria-label={stationText(row)}
      onClick={can ? press : undefined}
      onKeyDown={can ? pressKeys(press) : undefined}
      data-agent-station={row.key}
      data-agent-tone={row.data ? row.tone : "none"}
      className={`flex h-full w-full flex-col justify-center gap-0.5 rounded-lg border border-border bg-card px-2.5 text-left shadow-sm ${can ? "cursor-pointer hover:shadow-md" : ""} ${ring(node.picked)}`}
    >
      <span className="flex min-w-0 items-center gap-1.5">
        <span aria-hidden className={`size-2 shrink-0 rounded-full ${row.data && can ? toneMark(row.tone) : NO_DATA_MARK}`} />
        <span className={`min-w-0 flex-1 truncate font-semibold text-foreground ${namesOnly ? "text-xl" : "text-sm"}`}>
          {STATION_WORDS[row.key]}
        </span>
        {/* The count shows at every zoom, names-only too. A station with no data shows none. */}
        {row.data ? <span
          aria-hidden
          data-agent-rail-count=""
          className={`shrink-0 font-semibold ${namesOnly ? "text-xl" : "text-sm"} ${can ? "text-foreground" : "text-muted-foreground"}`}
        >
          {row.count}
        </span> : null}
      </span>
      {namesOnly ? null : (
        <span className="flex min-w-0 items-center gap-1.5 text-[11px] text-muted-foreground">
          {!row.data ? (
            <span>{NO_DATA}</span>
          ) : can && row.oldestS !== null ? (
            <span className="truncate">
              {OLDEST_WORD} {ageWords(row.oldestS)}
            </span>
          ) : null}
          {row.data && can && row.tone !== "ok" ? (
            <span className={`${STATE_PILL} ml-auto ${toneChip(row.tone)}`}>{toneWord(row.tone)}</span>
          ) : null}
        </span>
      )}
    </div>
  );
}

/**
 * AMR-20d. The topology chip on the head of a team with no frame. Unlike
 * `STATE_PILL` it may shrink: it cuts with an ellipsis, and its title holds the whole words.
 */
export const HEAD_TEAM_CHIP_CLASS =
  "inline-block min-w-0 max-w-full shrink truncate rounded-full bg-secondary px-1.5 py-px font-medium text-secondary-foreground";

/** AMR-8. What a frame can ask of the map: the chevron folds the orchestrator node of its team. */
interface FrameData extends Record<string, unknown> {
  frame: GraphFrame;
  /** The orchestrator node whose fold rolls the team up, or `null`: no chevron. */
  lead: GraphNode | null;
  onFold: NodeActions["onFold"];
  namesOnly: boolean;
}

/**
 * AMR-8. The frame of one team, behind its cards. Only its chip and its
 * chevron take a press: the rest lets each press reach the cards and the pane.
 */
export function TeamFrame({ data }: { data: FrameData }) {
  const { frame, lead, onFold, namesOnly } = data;
  const chip = topologyChip(frame.team);
  const teamWords = teamCountWords(frame.team);
  return (
    <div
      role="group"
      aria-label={`Team ${frame.team.head.name}: ${chip}. ${teamWords}.`}
      data-agent-team={frame.team.topology}
      data-agent-team-nested={frame.nested ? "" : undefined}
      data-agent-team-inferred={frame.team.inferred ? "" : undefined}
      data-agent-fade={frame.fade}
      style={{ width: frame.w, height: frame.h }}
      className={`pointer-events-none relative rounded-xl border ${frame.nested ? "border-dashed border-border" : "border-border bg-muted/30"} ${frame.fade === "miss" ? "opacity-25" : ""}`}
    >
      <span className="pointer-events-auto absolute left-2 top-1 flex max-w-[calc(100%-2.5rem)] items-center gap-1.5">
        <span data-agent-team-chip="" className={`${STATE_PILL} bg-secondary text-secondary-foreground ${namesOnly ? "text-sm" : ""}`}>
          {chip}
        </span>
        {namesOnly ? null : (
          <span data-agent-team-count="" className="truncate text-[11px] text-muted-foreground">
            {teamWords}
          </span>
        )}
      </span>
      {lead ? (
        <span className="pointer-events-auto">
          <Chevron folded={false} name={`team of ${frame.team.head.name}`} onClick={(deep) => onFold(lead, deep)} foldId={lead.id} />
        </span>
      ) : null}
    </div>
  );
}

function FrameNode({ data }: NodeProps<Node<FrameData>>) {
  return <TeamFrame data={data} />;
}

function FlowNode({ data }: NodeProps<Node<NodeData>>) {
  const { node, dim, onHover } = data;
  return (
    <>
      <Handle id="l" type="target" position={Position.Left} isConnectable={false} className="!opacity-0" />
      <div
        data-graph-node={node.id}
        style={{ width: node.w, height: node.h }}
        onMouseEnter={() => onHover(node.id)}
        onMouseLeave={() => onHover(null)}
        onFocus={() => onHover(node.id)}
        onBlur={() => onHover(null)}
        // `nopan` lets a press reach the card. `nodrag` stops a drag from a card.
        data-agent-fade={node.fade}
        className={`nopan nodrag pointer-events-auto transition-opacity motion-reduce:transition-none ${dim || node.fade === "miss" ? "opacity-25" : node.fade === "quiet" ? "opacity-60" : ""}`}
      >
        <GraphCard data={data} />
      </div>
      <Handle id="r" type="source" position={Position.Right} isConnectable={false} className="!opacity-0" />
      {/* The end of a line between two sessions of the same column. */}
      <Handle id="rt" type="target" position={Position.Right} isConnectable={false} className="!opacity-0" />
      {/* AMR-8: a line between two cards of one column leaves the left edge, through the gap. */}
      <Handle id="ls" type="source" position={Position.Left} isConnectable={false} className="!opacity-0" />
      {/* AMR-8: the line into a card of a row ends at its top centre. */}
      <Handle id="t" type="target" position={Position.Top} isConnectable={false} className="!opacity-0" />
      {/* AMR-8: each line of a row leaves the head from its own point, left to right. */}
      {node.kind === "orch"
        ? Array.from({ length: DOWN_SLOTS }, (_, i) => (
            <Handle
              key={i}
              id={`b${i}`}
              type="source"
              position={Position.Bottom}
              isConnectable={false}
              className="!opacity-0"
              style={{ left: `${((i + 0.5) / DOWN_SLOTS) * 100}%` }}
            />
          ))
        : null}
    </>
  );
}

const NODE_TYPES = { agentGraph: FlowNode, agentFrame: FrameNode };

/**
 * AMR-8. What a line of a SW-115 kind carries: its label box, and whether it
 * loops through the gap. AMR-12: `points`, the route of a line between two
 * cards of one team frame (`GraphEdge.route`).
 */
interface LineData extends Record<string, unknown> {
  label: GraphEdge["label"] | null;
  loop: boolean;
  points?: Pt[] | null;
  /** AMR-25: the trunk of the line. AMR-27: no dot marks its branch, the branch peels off. */
  fan?: string | null;
  /** AMR-27: the branch starts on its trunk, so its first run is free of the half-run cap. */
  open?: boolean;
}

/**
 * AMR-25: the nodes that the lines light. The lines under the pointer light
 * their own ends. Else a hovered node lights its chain. Else a picked node that
 * stands on a trunk lights its chain, so a pick shows its one branch. An id
 * that left the graph counts for nothing.
 */
export function litForLines(
  graph: Graph,
  edgeIds: readonly string[],
  lit: ReadonlySet<string> | null,
  selectedId: string | null,
): ReadonlySet<string> | null {
  const on = graph.edges.filter((e) => edgeIds.includes(e.id));
  if (on.length > 0) return new Set(on.flatMap((e) => [e.from, e.to]));
  if (lit !== null) return lit;
  // AMR-26: a tree trunk is no dispatch, so a pick on it lights nothing.
  const picked = graph.edges.some((e) => e.kind === "dispatch" && e.route?.fan && (e.from === selectedId || e.to === selectedId));
  return picked ? relatedNodes(graph, selectedId!) : null;
}

const NO_LINES: readonly string[] = [];

/** The stroke width of a line at rest, and lit. A trunk line is wider. The head never changes. */
export const LINE_WIDTH = { rest: 1.4, lit: 2.25, trunk: 0.8 } as const;

/** AMR-12: the handle that a routed line names. The route draws its own ends, so the handle only has to exist. */
function routeHandles(edge: GraphEdge, route: NonNullable<GraphEdge["route"]>): { sourceHandle: string; targetHandle: string } {
  const sourceHandle = route.from === "left" ? "ls" : route.from === "bottom" && edge.down ? `b${edge.slot ?? 0}` : "r";
  const targetHandle = route.to === "right" ? "rt" : route.to === "top" ? "t" : "l";
  return { sourceHandle, targetHandle };
}

/**
 * AMR-25: every routed line the pointer can stand on. A trunk line and a lone
 * dispatch line light their pair. A tree line is inert: it lights nothing, and
 * a line beside it does not light through it. AMR-26: so a tree trunk gives no
 * dot here, and it never wins a tie with a dispatch line that crosses it.
 */
export function hitLines(graph: Pick<Graph, "edges">): HitLine[] {
  return graph.edges.flatMap((e) =>
    e.route ? { id: e.id, fan: e.route.fan ?? e.id, points: e.route.points, dot: e.kind === "dispatch" ? (e.route.dot ?? null) : null, inert: e.kind !== "dispatch" } : [],
  );
}

/**
 * AMR-26: the tree lines that draw the stub and the trunk of their card (AMR-27: a dispatch trunk too, so its stem never doubles): the one
 * whose branch leaves highest and the one whose branch leaves lowest. The colour
 * of a tree line is partly transparent, so ten strokes on one run would draw it
 * near black. Each other line of the trunk draws its branch only.
 */
function trunkCarriers(edges: readonly GraphEdge[]): ReadonlySet<string> {
  const ends = new Map<string, [GraphEdge, GraphEdge]>();
  for (const e of edges) {
    if ((e.kind !== "tree" && e.kind !== "dispatch") || !e.route?.fan || !e.route.dot) continue;
    const [top, low] = ends.get(e.route.fan) ?? [e, e];
    ends.set(e.route.fan, [e.route.dot.y < top.route!.dot!.y ? e : top, e.route.dot.y > low.route!.dot!.y ? e : low]);
  }
  return new Set([...ends.values()].flat().map((e) => e.id));
}

/**
 * The lines of the map, as React Flow takes them. `lit`: the nodes that a
 * hover lights, or `null`. AMR-25: `only` names the lines under the pointer,
 * and then no other line is lit. AMR-12: every head is the one head of
 * `arrowHead`, in the colour of its stroke, at rest, lit and on a trunk.
 */
export function flowEdges(graph: Pick<Graph, "edges">, lit: ReadonlySet<string> | null, only: readonly string[] = NO_LINES): Edge[] {
  const under = new Set(graph.edges.filter((e) => only.includes(e.id)).map((e) => e.id));
  const isLit = (e: { id: string; from: string; to: string }) =>
    under.size > 0 ? under.has(e.id) : lit !== null && lit.has(e.from) && lit.has(e.to);
  // AMR-25: the lit lines draw last, so no dimmed sibling lies on a shared trunk over them.
  const ordered = lit === null ? graph.edges : [...graph.edges].sort((a, b) => Number(isLit(a)) - Number(isLit(b)));
  const carriers = trunkCarriers(graph.edges);
  return ordered.map((edge) => {
    const on = isLit(edge);
    // A dispatch line into a card that waits on that dispatcher takes the baton style.
    const toned = edge.kind === "baton" || edge.kind === "trunk" || edge.waits === true;
    const dashed = edge.kind === "baton" || edge.waits === true;
    const stroke = toned ? agentLineStroke(toneKey(edge.tone ?? "ok")) : LINE[edge.kind];
    // A baton into a trunk node has no arrow: the trunk carries it on.
    // AMR-27: a tree line has no head. A head means that work or a question moves.
    const arrow = !edge.to.startsWith("tk:") && edge.kind !== "tree";
    // AMR-8: a line between two cards says its SW-115 kind, in the free spot of its label.
    const route = edge.route;
    const custom = Boolean(edge.label || edge.loop || route);
    // AMR-26: a tree trunk draws one time. A lit line still draws its whole route, from the card.
    const branchOnly = (edge.kind === "tree" || edge.kind === "dispatch") && route?.fan && route.dot && !on && !carriers.has(edge.id);
    // AMR-27: a branch peels off its trunk with the same curve. A tree line with level ends draws straight.
    const peeled = branchOnly ? branchFromTrunk(route.points, route.dot!, CURVE_R) : null;
    const points = peeled ? peeled.points : route ? (edge.kind === "tree" ? levelEnds(route.points) : route.points) : null;
    const handles = route
      ? routeHandles(edge, route)
      : {
          sourceHandle: edge.down ? `b${edge.slot ?? 0}` : edge.loop ? "ls" : "r",
          targetHandle: edge.down ? "t" : edge.loop ? "l" : edge.side ? "rt" : "l",
        };
    return {
      id: edge.id,
      source: edge.from,
      target: edge.to,
      ...handles,
      ...(custom
        ? { type: "agentLine", data: { label: edge.label ?? null, loop: !route && edge.loop === true, points, fan: route?.fan ?? null, open: peeled?.open ?? false } }
        : {}),
      focusable: false,
      selectable: false,
      style: {
        stroke,
        strokeWidth: (on ? LINE_WIDTH.lit : LINE_WIDTH.rest) + (edge.kind === "trunk" ? LINE_WIDTH.trunk : 0),
        opacity: lit !== null && !on ? 0.2 : 1,
        ...(dashed ? { strokeDasharray: BATON_DASH } : {}),
      },
      ...(arrow ? { markerEnd: arrowHead(stroke) } : {}),
    };
  });
}

/**
 * AMR-12 (task 4340). The size and the handles of a node, as React Flow
 * would measure them. With them, React Flow never drops the ends of a line
 * when the list of nodes changes, so a line always draws, and Fit counts
 * every node, also the ones off screen.
 */
export function flowNodeFrame(node: Pick<GraphNode, "kind" | "w" | "h">): { measured: { width: number; height: number }; handles: NodeHandle[] } {
  return { measured: { width: node.w, height: node.h }, handles: nodeHandles(node.w, node.h, node.kind === "orch" ? DOWN_SLOTS : 0) };
}

/** How far a line between two cards of one column bends into the gap left of them. */
const LOOP_BEND = 44;

/**
 * AMR-8. A line with a label, or a line between two cards of one column. The
 * label stands in the free spot that `layoutGraph` found for it, never on a card.
 */
function AgentLine({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, style, markerEnd, data }: EdgeProps<Edge<LineData>>) {
  // AMR-12: a routed line draws the points of `layoutGraph`, so the screen draws what the test checks.
  // AMR-27: every turn is round, a trunk line too. A branch starts on its trunk, so there is no dot.
  const path = data?.points
    ? roundedPath(data.points, CURVE_R, data.open === true)
    : data?.loop
      ? `M ${sourceX},${sourceY} C ${sourceX - LOOP_BEND},${sourceY} ${targetX - LOOP_BEND},${targetY} ${targetX},${targetY}`
      : getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition })[0];
  const label = data?.label;
  return (
    <>
      <BaseEdge path={path} style={style} markerEnd={markerEnd} />
      {label ? (
        <EdgeLabelRenderer>
          <span
            data-agent-line-label=""
            style={{
              position: "absolute",
              transform: `translate(${label.x}px, ${label.y}px)`,
              width: label.w,
              height: label.h,
              lineHeight: `${label.h}px`,
              fontSize: TYPE.caption,
            }}
            className="pointer-events-none truncate rounded bg-background text-center text-muted-foreground"
          >
            {label.text}
          </span>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
}

const EDGE_TYPES = { agentLine: AgentLine };

/**
 * AMR-8. Where the chevron of a fold stands after a fold or an unfold: on the
 * frame of the team while it is open, else on the node itself. `null`: no
 * chevron holds it now. The focus moves there, so a keyboard never loses it.
 */
export function foldHolder(graph: Pick<Graph, "nodes" | "frames">, id: string): "frame" | "node" | null {
  if ((graph.frames ?? []).some((f) => f.head === id)) return "frame";
  const node = graph.nodes.find((n) => n.id === id);
  return node && "canFold" in node && node.canFold ? "node" : null;
}
/** AMR-8: the frames and the cards in one reading order, so a frame chevron is a tab stop just before its head card. */
function readingFlow(list: Node[]): Node[] {
  return [...list].sort((a, b) => a.position.x - b.position.x || a.position.y - b.position.y);
}

/** The order of the tab stops: column by column, from the top, as the map reads. */
export function readingOrder<N extends { x: number; y: number }>(nodes: readonly N[]): N[] {
  return [...nodes].sort((a, b) => a.x - b.x || a.y - b.y);
}
/** The move of a node to its new place (decision G4). */
export const NODE_MOVE = "transition-transform duration-200 ease-out motion-reduce:transition-none";
const MIN_ZOOM = 0.3;
/** AMR-7: the whole map can be large, so it zooms further out. Under 60 % a card shows its name only. */
const WHOLE_MIN_ZOOM = 0.1;
export const MINIMAP_LABEL = "Where the view is on the map";
const MAX_ZOOM = 2;
/** The first view never shrinks the cards below this: a tall graph starts at its top. */
const READABLE_ZOOM = 0.85;
const PAD = 24;

/** The first view: readable, centred, and from the top when the graph is tall. */
export function startViewport(
  nodes: ReadonlyArray<{ x: number; y: number; w: number; h: number }>,
  box: { width: number; height: number },
): { x: number; y: number; zoom: number } {
  if (nodes.length === 0 || box.width <= 0 || box.height <= 0) return { x: 0, y: 0, zoom: 1 };
  const x0 = Math.min(...nodes.map((n) => n.x)) - PAD;
  const y0 = Math.min(...nodes.map((n) => n.y)) - PAD;
  const x1 = Math.max(...nodes.map((n) => n.x + n.w)) + PAD;
  const y1 = Math.max(...nodes.map((n) => n.y + n.h)) + PAD;
  const wide = box.width / (x1 - x0);
  const tall = box.height / (y1 - y0);
  const zoom = Math.min(Math.max(Math.min(wide, tall), READABLE_ZOOM), wide, 1);
  const height = (y1 - y0) * zoom;
  return {
    zoom,
    x: (box.width - (x1 - x0) * zoom) / 2 - x0 * zoom,
    y: (height < box.height ? (box.height - height) / 2 : 0) - y0 * zoom,
  };
}

/** Tells the graph when the zoom is so low that a card can show its name only. */
function ZoomWatch({ onChange }: { onChange: (namesOnly: boolean) => void }) {
  const far = useStore((s) => s.transform[2] < NAMES_ONLY_BELOW);
  useEffect(() => onChange(far), [far, onChange]);
  return null;
}

/** A request to centre one node. A new `n` asks again. */
export interface GraphFocus {
  id: string;
  n: number;
}

/**
 * AMR-5c. The requests that the map centred. Each request is one object, so the
 * set remembers it while the view holds it, also after the map mounts again.
 */
const centred = new WeakSet<GraphFocus>();

/** The node that a request must still centre, or `null`. */
export function focusTarget(graph: Pick<Graph, "nodes">, focus: GraphFocus | null): GraphNode | null {
  if (!focus || centred.has(focus)) return null;
  return graph.nodes.find((n) => n.id === focus.id) ?? null;
}

/** Marks a request as done. No later mount of the map centres it again. */
export function markCentred(focus: GraphFocus): void {
  centred.add(focus);
}

/** Centres the node that a question or a square asked for, once, when it draws. */
function CenterOn({ graph, focus }: { graph: Graph; focus: GraphFocus | null }) {
  const { getZoom, setCenter } = useReactFlow();
  useEffect(() => {
    const node = focusTarget(graph, focus);
    if (!focus || !node) return undefined;
    // After the first view, and after the dock has taken its width.
    const timer = window.setTimeout(() => {
      markCentred(focus);
      void setCenter(node.x + node.w / 2, node.y + node.h / 2, { zoom: Math.max(getZoom(), READABLE_ZOOM) });
    }, 180);
    return () => window.clearTimeout(timer);
  }, [focus, graph, getZoom, setCenter]);
  return null;
}

/**
 * AMR-7. Find on the whole map: Fit centres on the matches, once for each new
 * find. A refresh with the same find moves nothing (decision G4).
 */
function FitMatches({ graph, find }: { graph: Graph; find: string }) {
  const { fitView } = useReactFlow();
  const done = useRef("");
  useEffect(() => {
    const ids = graph.matches ?? [];
    if (!find || ids.length === 0 || done.current === find) return undefined;
    const timer = window.setTimeout(() => {
      done.current = find;
      void fitView({ nodes: ids.map((id) => ({ id })), padding: 0.2, maxZoom: 1 });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [graph, find, fitView]);
  return null;
}

/**
 * AMR-5e. True when the left edge of the map (the person column) is past the
 * left edge of the box.
 */
export function leftClipped(nodes: ReadonlyArray<{ x: number }>, view: { x: number; zoom: number }): boolean {
  if (nodes.length === 0) return false;
  const left = Math.min(...nodes.map((n) => n.x));
  return left * view.zoom + view.x < PAD / 2;
}

/** The first view that StartView set: for which key, and for which left edge of the graph. */
export interface StartDone {
  key: string;
  left: number;
}

/**
 * AMR-5e. Whether StartView sets the first view again. A new key always does.
 * Under the same key, the graph can grow to the left after the first view (a
 * refresh adds a wider person card or a new column). Then the view starts
 * again only if the left column is now cut. A change that cuts nothing moves
 * nothing (decision G4).
 */
export function startAgain(
  done: StartDone | null,
  key: string,
  nodes: ReadonlyArray<{ x: number }>,
  view: { x: number; zoom: number },
): boolean {
  if (nodes.length === 0) return false;
  if (!done || done.key !== key) return true;
  const left = Math.min(...nodes.map((n) => n.x));
  if (left === done.left) return false;
  return leftClipped(nodes, view);
}

/** Sets the first view when the box has a size, and again when the person or the scale changes. */
function StartView({ box, graph, resetKey }: { box: React.RefObject<HTMLDivElement | null>; graph: Graph; resetKey: string }) {
  const { getViewport, setViewport } = useReactFlow();
  const done = useRef<StartDone | null>(null);
  useEffect(() => {
    const el = box.current;
    if (!el || graph.nodes.length === 0) return;
    const left = Math.min(...graph.nodes.map((n) => n.x));
    if (done.current?.key === resetKey && done.current.left === left) return;
    const apply = () => {
      const size = el.getBoundingClientRect();
      if (size.width <= 0 || size.height <= 0) return;
      const again = startAgain(done.current, resetKey, graph.nodes, getViewport());
      done.current = { key: resetKey, left };
      if (again) void setViewport(startViewport(graph.nodes, size));
    };
    const timer = window.setTimeout(apply, 60);
    return () => window.clearTimeout(timer);
  }, [box, graph, resetKey, getViewport, setViewport]);
  return null;
}

/**
 * AMR-9. True when the right edge of the map (the rail and its text) is past
 * the right edge of the box, so the view must fit again.
 */
export function rightClipped(
  nodes: ReadonlyArray<{ x: number; w: number }>,
  view: { x: number; zoom: number },
  width: number,
): boolean {
  if (nodes.length === 0 || width <= 0) return false;
  const right = Math.max(...nodes.map((n) => n.x + n.w));
  return right * view.zoom + view.x > width - PAD / 2;
}

/**
 * AMR-9. The box narrows when the dock opens or the window shrinks. If the rail
 * is then cut at the right, the view fits again, with the full rail. A change
 * that cuts nothing moves nothing.
 */
function KeepRail({ box, graph }: { box: React.RefObject<HTMLDivElement | null>; graph: Graph }) {
  const { getViewport, setViewport } = useReactFlow();
  const latest = useRef(graph);
  useEffect(() => {
    latest.current = graph;
  }, [graph]);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    let timer = 0;
    const watch = new ResizeObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        const size = el.getBoundingClientRect();
        const nodes = latest.current.nodes;
        if (!nodes.some((n) => n.kind === "station")) return;
        const view = getViewport();
        if (!rightClipped(nodes, view, size.width)) return;
        // Fit the width, and keep the rows that the member looks at near the same place.
        const fit = startViewport(nodes, size);
        void setViewport({ x: fit.x, zoom: fit.zoom, y: view.y * (fit.zoom / view.zoom) });
      }, 120);
    });
    watch.observe(el);
    return () => {
      window.clearTimeout(timer);
      watch.disconnect();
    };
  }, [box, getViewport, setViewport]);
  return null;
}

/**
 * The dock narrows the graph when it opens. If the selected node is then past
 * the right edge, the graph pans it into view. It moves nothing else.
 */
export function panToShow(
  node: { x: number; w: number },
  view: { x: number; zoom: number },
  width: number,
): number | null {
  const right = (node.x + node.w) * view.zoom + view.x;
  return width > 0 && right > width - PAD ? view.x - (right - width + PAD) : null;
}

function KeepSelected({ box, graph, selectedId }: { box: React.RefObject<HTMLDivElement | null>; graph: Graph; selectedId: string | null }) {
  const { getViewport, setViewport } = useReactFlow();
  const latest = useRef(graph);
  useEffect(() => {
    latest.current = graph;
  }, [graph]);
  // Only a new selection pans. A refresh never moves the view (decision G4).
  useEffect(() => {
    if (selectedId === null) return undefined;
    // The wait lets the dock take its width first.
    const timer = window.setTimeout(() => {
      const node = latest.current.nodes.find((n) => n.id === selectedId);
      if (!node) return;
      const view = getViewport();
      const next = panToShow(node, view, box.current?.getBoundingClientRect().width ?? 0);
      if (next !== null) void setViewport({ ...view, x: next });
    }, 80);
    return () => window.clearTimeout(timer);
  }, [box, selectedId, getViewport, setViewport]);
  return null;
}

/**
 * The sub-agent column opens to the right of the cards. A click that opens it
 * pans it into view, once. A refresh never moves the view (decision G4).
 */
function ShowSubs({ box, graph, sessionId }: { box: React.RefObject<HTMLDivElement | null>; graph: Graph; sessionId: string | null }) {
  const { getViewport, setViewport } = useReactFlow();
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (sessionId === null) {
      done.current = null;
      return undefined;
    }
    if (done.current === sessionId) return undefined;
    const column = graph.nodes.find((n) => "sessionId" in n && n.sessionId === sessionId);
    if (!column) return undefined;
    const timer = window.setTimeout(() => {
      done.current = sessionId;
      const view = getViewport();
      const next = panToShow(column, view, box.current?.getBoundingClientRect().width ?? 0);
      if (next !== null) void setViewport({ ...view, x: next });
    }, 80);
    return () => window.clearTimeout(timer);
  }, [box, graph, sessionId, getViewport, setViewport]);
  return null;
}

/** AMR-7: the size of the minimap, in px. It docks beside the bar of controls. */
export const MINIMAP_SIZE = { width: 168, height: 104 } as const;
export const MINIMAP_TOGGLE = "Minimap";
/** The space that Fit leaves at the bottom of the box while the minimap shows: the bar or the minimap, then a gap. */
const MINIMAP_ROOM = `${MINIMAP_SIZE.height + 24}px` as const;
/**
 * AMR-24: the space that Fit leaves at the bottom while the minimap is off: the control bar
 * (about 40 px) and the gap under it. With the old 6 % pad, a short box at 1280 px left the last
 * machine row behind the bar.
 */
const BAR_ROOM = "64px" as const;

/**
 * The fit of the Fit button. AMR-7: with the minimap docked at the bottom left,
 * the fit leaves its height free, so no card fits under it.
 */
export function fitPadding(minimap: boolean): NonNullable<FitViewOptions["padding"]> {
  return { top: "24px", right: "24px", left: "24px", bottom: minimap ? MINIMAP_ROOM : BAR_ROOM };
}

function Controls({
  legend,
  onLegend,
  matches,
  minimap,
  onMinimap,
}: {
  legend: boolean;
  onLegend: () => void;
  matches?: readonly string[];
  /** AMR-7: `null` on a map with no minimap. Else whether it shows. */
  minimap: boolean | null;
  onMinimap?: () => void;
}) {
  const flow = useReactFlow();
  const bar = useRef<HTMLDivElement | null>(null);
  const [barWidth, setBarWidth] = useState(0);
  useEffect(() => {
    const el = bar.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const watch = new ResizeObserver(() => setBarWidth(el.getBoundingClientRect().width));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  // AMR-7: with a find on the whole map, Fit centres on the matches.
  const fit = () =>
    void flow.fitView(
      matches && matches.length > 0
        ? { nodes: matches.map((id) => ({ id })), padding: 0.2, maxZoom: 1 }
        : { padding: fitPadding(minimap === true), maxZoom: 1 },
    );
  return (
    <>
      <Panel position="bottom-left">
        <div
          ref={bar}
          role="group"
          aria-label="Map controls"
          className="flex items-center gap-0.5 rounded-xl border border-border bg-card p-1 shadow-md"
        >
          <Button variant="ghost" size="sm" icon="Scan" onClick={fit}>
            Fit
          </Button>
          <Button variant="ghost" size="icon-sm" icon="Minus" aria-label="Zoom out" onClick={() => void flow.zoomOut()} />
          <Button variant="ghost" size="icon-sm" icon="Plus" aria-label="Zoom in" onClick={() => void flow.zoomIn()} />
          <Button variant="ghost" size="sm" icon="Info" selected={legend} aria-expanded={legend} onClick={onLegend}>
            {LEGEND_LABEL}
          </Button>
          {minimap !== null ? (
            <Button
              variant="ghost"
              size="icon-sm"
              icon="Map"
              selected={minimap}
              aria-pressed={minimap}
              aria-label={MINIMAP_TOGGLE}
              title={MINIMAP_TOGGLE}
              data-agent-minimap-toggle=""
              onClick={onMinimap}
            />
          ) : null}
        </div>
      </Panel>
      {minimap ? (
        // Docked beside the bar, at the bottom left: never over the rail at the right.
        <MiniMap
          position="bottom-left"
          pannable
          zoomable
          ariaLabel={MINIMAP_LABEL}
          // AMR-8: a frame is an outline in the minimap, so it never hides the cards in it.
          nodeColor={(n) => (n.type === "agentFrame" ? "transparent" : "var(--muted-foreground)")}
          nodeStrokeColor={(n) => (n.type === "agentFrame" ? "var(--border)" : "transparent")}
          maskColor="color-mix(in srgb, var(--background) 70%, transparent)"
          bgColor="var(--card)"
          className="!rounded-lg !border !border-border"
          style={{ width: MINIMAP_SIZE.width, height: MINIMAP_SIZE.height, marginLeft: barWidth > 0 ? barWidth + 24 : 300 }}
        />
      ) : null}
    </>
  );
}

/** The states that the legend draws with their card edge (`mapEdge`). Done draws as its square. */
const LEGEND_STATES: readonly LensState[] = ["you", "failed", "working", "waiting", "idle"];

export function Legend() {
  return (
    <Panel position="bottom-left" className="!mb-16">
      <dl
        aria-label={LEGEND_LABEL}
        className="grid grid-cols-[1.75rem_auto] items-center gap-x-2 gap-y-1 rounded-xl border border-border bg-card px-3 py-2 text-[11px] text-muted-foreground shadow-md"
      >
        {LEGEND_STATES.map((state) => (
          <div key={state} className="contents">
            <dt data-agent-edge={mapEdge(state).edge ?? undefined} aria-hidden className={`h-4 w-6 !rounded ${mapEdge(state).border}`}>
              <span className="relative z-[1] block h-full w-full rounded-sm bg-card" />
            </dt>
            <dd>{lensWord(state)}</dd>
          </div>
        ))}
        <div className="contents">
          <dt aria-hidden className="flex justify-center">
            <Square state="done" />
          </dt>
          <dd>{lensWord("done")}</dd>
        </div>
        <div className="contents">
          <dt aria-hidden>
            <svg width="28" height="8">
              <path d="M1,4 H27" fill="none" stroke={LINE.tree} strokeWidth={1.5} />
            </svg>
          </dt>
          <dd>Belongs to</dd>
        </div>
        <div className="contents">
          <dt aria-hidden>
            <svg width="28" height="8">
              <path d="M1,4 H21" fill="none" stroke={LINE.dispatch} strokeWidth={1.5} />
              <path d="M20,0.5 L27,4 L20,7.5 Z" fill={LINE.dispatch} />
            </svg>
          </dt>
          <dd>Dispatched</dd>
        </div>
        <div className="contents">
          <dt aria-hidden>
            <svg width="28" height="8">
              <path d="M1,4 H27" fill="none" stroke={LINE.baton} strokeWidth={1.5} strokeDasharray={BATON_DASH} />
            </svg>
          </dt>
          <dd>{WAITS_ON_WORD}</dd>
        </div>
      </dl>
    </Panel>
  );
}

/** The root font size over 16: a change of density scales the whole graph. */
function useRootScale(): number {
  const [scale, setScale] = useState(1);
  useEffect(() => {
    const root = document.documentElement;
    const read = () => {
      const size = parseFloat(window.getComputedStyle(root).fontSize);
      setScale(Number.isFinite(size) && size > 0 ? size / 16 : 1);
    };
    read();
    const watch = new MutationObserver(read);
    watch.observe(root, { attributes: true });
    return () => watch.disconnect();
  }, []);
  return scale;
}

/**
 * Whether a node dims. A hover dims the nodes outside the hovered ones. MCAP-3:
 * a picked machine (`selectedIds` not empty) dims every node but its own
 * agents, by the same dim. No pick, no dim: closing the panel restores all.
 */
export function isDimmed(id: string, lit: ReadonlySet<string> | null, selectedIds?: ReadonlySet<string>): boolean {
  if (lit !== null && !lit.has(id)) return true;
  return selectedIds !== undefined && selectedIds.size > 0 && !selectedIds.has(id);
}

export interface AgentGraphLensProps {
  model: LensModel;
  /** What the map shows: the scope, the switch, the find and the folds. */
  options: Omit<GraphOptions, "unit" | "subs">;
  selectedId: string | null;
  /** MCAP-3: more nodes that the selection lights, the agents of a machine of the Machines panel. */
  selectedIds?: ReadonlySet<string>;
  nowMs: number;
  /** The one session whose sub-agents show. */
  subs?: GraphOptions["subs"];
  actions: Omit<NodeActions, "onHover" | "onPickId">;
  focus?: GraphFocus | null;
  /** AMR-7: whether the minimap of the whole map shows. The member keeps the choice. */
  minimap?: boolean;
  onMinimap?: () => void;
}

export function AgentGraphLens({
  model,
  options,
  selectedId,
  selectedIds,
  nowMs,
  subs = null,
  actions,
  focus = null,
  minimap = false,
  onMinimap,
}: AgentGraphLensProps) {
  const { resolvedTheme } = useTheme();
  const unit = useRootScale();
  const box = useRef<HTMLDivElement | null>(null);
  const [legend, setLegend] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [namesOnly, setNamesOnly] = useState(false);
  // AMR-25: the lines under the pointer: a whole trunk, or one branch.
  const [hoverLines, setHoverLines] = useState<readonly string[]>(NO_LINES);
  const graph = useMemo(() => layoutGraph(model, { ...options, unit, subs }), [model, options, unit, subs]);
  const whole = Boolean(options.whole);
  const { onPick, onFold, onRest, onBucket, onToggleSubs, onPickSession, onStation, onPersonRow, onMachine } = actions;
  const pickId = useCallback(
    (sessionId: string) => {
      const session = model.byId.get(sessionId);
      if (session) onPickSession(session);
    },
    [model, onPickSession],
  );
  const lit = useMemo(
    () => (hover && graph.nodes.some((n) => n.id === hover) ? relatedNodes(graph, hover) : null),
    [graph, hover],
  );
  /**
   * AMR-8: a fold moves its chevron between the frame and the card. When a
   * chevron had the focus, the focus follows the fold to the chevron that
   * holds it next (`foldHolder`), so a keyboard never drops to the page.
   */
  const refocus = useRef<string | null>(null);
  const foldKeep = useCallback(
    (node: GraphNode, deep?: boolean) => {
      const active = typeof document === "undefined" ? null : document.activeElement;
      refocus.current = active instanceof HTMLElement && active.dataset.agentFold === node.id ? node.id : null;
      onFold(node, deep);
    },
    [onFold],
  );
  useEffect(() => {
    const id = refocus.current;
    if (!id || !box.current) return;
    refocus.current = null;
    if (!foldHolder(graph, id)) return;
    // The new chevron mounts with the next frame of React Flow.
    const handle = requestAnimationFrame(() => {
      const target = box.current?.querySelector<HTMLElement>(`[data-agent-fold="${CSS.escape(id)}"]`);
      target?.focus();
    });
    return () => cancelAnimationFrame(handle);
  }, [graph]);
  // AMR-8: the frames draw behind the cards and the lines. Their chevrons keep the reading order.
  const frames: Node<FrameData>[] = useMemo(
    () =>
      (graph.frames ?? []).map((frame) => ({
        id: frame.id,
        type: "agentFrame",
        position: { x: frame.x, y: frame.y },
        width: frame.w,
        height: frame.h,
        // AMR-12 (task 4340): a frame holds no line, and React Flow never waits to measure it.
        measured: { width: frame.w, height: frame.h },
        handles: [],
        zIndex: -1,
        className: NODE_MOVE,
        style: { pointerEvents: "none" },
        data: { frame, lead: frame.head ? (graph.nodes.find((n) => n.id === frame.head) ?? null) : null, onFold: foldKeep, namesOnly },
        draggable: false,
        connectable: false,
        selectable: false,
        focusable: false,
      })),
    [graph, foldKeep, namesOnly],
  );
  const nodes: Node<NodeData>[] = useMemo(
    () =>
      readingOrder(graph.nodes).map((node) => ({
        id: node.id,
        type: "agentGraph",
        position: { x: node.x, y: node.y },
        width: node.w,
        height: node.h,
        // AMR-12 (task 4340): the size and the handles are known, so React Flow never waits to measure them.
        ...flowNodeFrame(node),
        // Decision G4: a move takes 200 ms, and none with reduced motion.
        className: NODE_MOVE,
        data: {
          node,
          selected: selectedId === node.id || (selectedIds?.has(node.id) ?? false),
          dim: isDimmed(node.id, litForLines(graph, hoverLines, lit, null), selectedIds),
          nowMs,
          nameOf: options.nameOf,
          onPick,
          onFold: foldKeep,
          onHover: setHover,
          subsOpen:
            (node.kind === "session" || node.kind === "orch") &&
            (node.subsOpen ?? subs?.sessionId === node.session.id),
          namesOnly,
          onToggleSubs,
          onRest,
          onBucket,
          onPickSession,
          onPickId: pickId,
          onStation,
          onPersonRow,
          onMachine,
          reach: graph.reach ?? null,
        },
        draggable: false,
        connectable: false,
        selectable: false,
        focusable: false,
      })),
    [graph, selectedId, selectedIds, lit, hoverLines, nowMs, options.nameOf, onPick, foldKeep, subs, namesOnly, onToggleSubs, onRest, onBucket, onPickSession, pickId, onStation, onPersonRow, onMachine],
  );
  const edges: Edge[] = useMemo(
    () => flowEdges(graph, litForLines(graph, hoverLines, lit, selectedId), hoverLines),
    [graph, hoverLines, lit, selectedId],
  );
  const trunkLines = useMemo(() => hitLines(graph), [graph]);
  return (
    <div
      ref={box}
      role="group"
      aria-label={GRAPH_LABEL}
      data-agent-graph=""
      data-agent-names-only={namesOnly ? "" : undefined}
      className="min-h-0 flex-1"
      style={{ minHeight: 360 }}
      onKeyDown={(e) => {
        // Escape closes the legend first, and keeps the details open.
        if (e.key === "Escape" && legend) {
          e.preventDefault();
          setLegend(false);
        }
      }}
    >
      <ReactFlowProvider>
        <ReactFlow
          nodes={readingFlow([...frames, ...nodes] as Node[])}
          edges={edges}
          edgeTypes={EDGE_TYPES}
          nodeTypes={NODE_TYPES}
          nodesDraggable={false}
          nodesConnectable={false}
          edgesFocusable={false}
          elementsSelectable={false}
          // The wheel pans. Ctrl and the wheel (or a pinch) zoom.
          panOnScroll
          zoomOnScroll={false}
          zoomOnDoubleClick={false}
          colorMode={resolvedTheme === "light" ? "light" : "dark"}
          // AMR-5c: in light mode xyflow adds the class `light` here, which selects the classic
          // tokens again. So each token inherits from `<html>`: the accent and the look.
          style={{ ...TOKEN_FLOW_THROUGH, "--xy-background-color": "transparent" } as React.CSSProperties}
          minZoom={whole ? WHOLE_MIN_ZOOM : MIN_ZOOM}
          maxZoom={MAX_ZOOM}
          // AMR-7: the whole map can hold 2000 nodes, so only the nodes on screen draw.
          onlyRenderVisibleElements={whole}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={20} size={1.2} />
          <LineHover box={box} lines={trunkLines} onLines={setHoverLines} />
          <StartView
            box={box}
            graph={graph}
            resetKey={`${options.person}|${options.mode}|${whole ? "" : options.find.trim()}|${options.rail?.picked ?? ""}|${unit}`}
          />
          <ZoomWatch onChange={setNamesOnly} />
          <CenterOn graph={graph} focus={focus} />
          <KeepSelected box={box} graph={graph} selectedId={selectedId} />
          <KeepRail box={box} graph={graph} />
          <ShowSubs box={box} graph={graph} sessionId={subs?.sessionId ?? null} />
          {whole ? <FitMatches graph={graph} find={options.find.trim()} /> : null}
          {legend ? <Legend /> : null}
          <Controls
            legend={legend}
            onLegend={() => setLegend((v) => !v)}
            matches={graph.matches}
            minimap={whole ? minimap : null}
            onMinimap={onMinimap}
          />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );
}

export default AgentGraphLens;
