/**
 * The Agents view · the map (WS-MCP AMR-5, `agent_coordination.md` §3.12.8).
 *
 * A fixed layered layout, left to right: the scope, the person, the
 * orchestrator and the agent. The sub-agents of one open agent add a column.
 * One pure function places the nodes, so a vitest proves it (§3.12.4 rule 6).
 * No layout library.
 *
 * AMR-4 (§3.12.9): an agent draws its sub-agents as a count. The one agent that
 * is open adds a column of at most `SUB_ROWS_MAX` rows. `planMap` bounds the
 * agent cards.
 *
 * AMR-5b (§3.12.8, G8): an orchestrator whose run is outside the project draws
 * as a context card in the orchestrator column, only while a lane that it
 * dispatched draws. It has no chevron, and it counts in no total.
 *
 * AMR-9 (task 4227): with `rail`, a fixed column at the right holds the
 * delivery rail (Review, CI, Merge queue, Release, Live) at fixed rows in
 * delivery order, and the People station under it. Each own card draws at most
 * one baton line to its holder (`agentBaton.ts`). Two or more lines to one
 * station or People row join in one trunk node that shows their count.
 * Stations are not cards: they count in no bound.
 *
 * AMR-7 (task 4208): with `whole`, the map draws the whole tree, every level
 * open: the scope, the person, the orchestrator, the agent and its sub-agents.
 * AMR-20 (task 4374): the machine level draws only with "Group by machine"
 * (`WholeInput.byMachine`), and then the card columns move one level right. No bound folds a card. Each parent node folds in place, and a
 * folded node keeps its place and stands for what it holds. A find opens the
 * path to each match and dims the rest. `agentTree.ts` holds the rules.
 *
 * AMR-8 (task 4209): on the whole map, the agents of one team draw inside ONE
 * frame (`Graph.frames`), with the chip of its topology and its count. The
 * topology sets the places inside the frame (`agentTeams.ts`): a column, a row
 * under the head, or a ring. A Hierarchical team draws a nested frame for each
 * sub-orchestrator. The orchestrator fold of AMR-7 rolls the team into one
 * node, which keeps its place. A frame is no node: it holds no line and counts
 * in no bound.
 *
 * AMR-20d (task 4597): with the machine level, a team draws its frame only
 * when all its members stand under one machine node (`unitFramed`), and a row
 * or a ring starts in the agent column, so the lines between machines keep
 * their gap.
 *
 * The lines (decision G1: the wait stays a fact of the card, and the baton
 * line only points to who holds it):
 *  - `tree`  neutral: a node holds the node.
 *  - `dispatch` neutral, with an arrow: one agent dispatched another.
 *  - `baton` dashed, with an arrow, in the tone of the baton: who holds the work.
 *  - `trunk` the bundle of the batons of one station, from its trunk node.
 */
import {
  type BatonBoard,
  type BatonTone,
  type PersonRow,
  STATION_ORDER,
  type StationKey,
  type StationRow,
  worse,
} from "./agentBaton";
import { type DownRow, type JobRow, isJobRow } from "./agentDownstream";
import {
  type LensContext,
  type LensModel,
  type LensSession,
  type LensState,
  type SubRow,
  hasDown,
  lineKey,
  matchesFind,
  membersOf,
  waitedAgent,
} from "./agentLenses";
import type { MachineLimit } from "./agentMachines";
import { type LineKind, MACHINE_DOWN_H, machineLimitsHeight } from "./agentMap";
import type { MachineState } from "./machineStateRows";
import { type Place } from "./agentPlace";
import {
  type Block,
  HEAD,
  CLEAR,
  LANE,
  type Pt,
  ROUTE,
  type Run,
  type Side,
  bearingOf,
  closeRuns,
  crossingCount,
  endsFit,
  headBox,
  nearBoxes,
  routeHits,
  routeLine,
  END_RUN,
  cleanPoints,
  branchRoute,
  routeRuns,
  sidePoint,
  sidesOf,
  spreadFractions,
} from "./agentLines";
import { type SubTeam, type Team, lineLabel } from "./agentTeams";
import {
  type FindPath,
  type TreeFolds,
  type WholeTree,
  cardRows,
  drawnUnder,
  findPath,
  branchesOf,
  foldedOnMap,
  hostLabelMatches,
  machineCount,
  machineLabel,
  subsNodeId,
  unitFramed,
  unitTeam,
  wholeTree,
} from "./agentTree";
import {
  type PersonPlan,
  type PlanOptions,
  SUB_ROWS_MAX,
  contextNodeId,
  isActive,
  isFiltering,
  orderGroups,
  personNodeId,
  planMap,
  sessionNodeId,
} from "./agentScale";

export type GraphNode = {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  /** AMR-7: `quiet` for an idle or done agent of the whole map, `miss` for a node that a find dims. */
  fade?: "quiet" | "miss";
} & (
  /** The scope: everyone, or one person. */
  | { kind: "root"; person: string; sessions: LensSession[]; folded: boolean; canFold: boolean }
  /** `canFold`: false for an open person under a find, which ignores folds. */
  | {
      kind: "person";
      person: string;
      sessions: LensSession[];
      folded: boolean;
      canFold: boolean;
      /** AMR-7: on the whole map, the distinct named hosts of the person, for the rollup of its folded card. */
      machines?: number;
      /** AMR-20c: its agents with no machine named, which the rollup names in its tip only. */
      unnamed?: number;
    }
  /** `hidden`: the agents under it that draw no card. */
  | {
      kind: "orch";
      session: LensSession;
      members: LensSession[];
      hidden: number;
      folded: boolean;
      canFold: boolean;
      /** AMR-7: on the whole map, whether its sub-agent rows show. */
      subsOpen?: boolean;
      /** AMR-8: the team that it leads. Folded, the card stands for the whole team and says its rollup. */
      team?: Team;
      /**
       * AMR-20d: the lanes of its group that stand under other machine nodes.
       * Its team then draws no frame, so the card shows the topology chip and says the count.
       */
      apart?: number;
    }
  | { kind: "session"; session: LensSession; subsOpen?: boolean }
  /** AMR-7. One machine of one person on the whole map. */
  | {
      kind: "machine";
      person: string;
      machineKey: string;
      place: Place;
      label: string;
      sessions: LensSession[];
      folded: boolean;
      canFold: boolean;
      /** LIMIT-1c: the open limits of the machine, at most one of each kind. */
      limits?: MachineLimit[];
      /** MCAP-6b: the machine went down with work on it. */
      down?: MachineState;
    }
  /**
   * AMR-5b. An orchestrator outside the project. `person` is the person it
   * draws under, or `null` when it draws after the people. It never folds.
   */
  | { kind: "context"; context: LensContext; person: string | null }
  /** The idle and done agents of a person, under the Active switch. */
  | { kind: "rest"; person: string; count: number; open: boolean }
  /** `next`: where a click starts the next cards of the state (`StateNode.next`). */
  | { kind: "bucket"; person: string; state: LensState; sessions: LensSession[]; next: number }
  | { kind: "sub"; sessionId: string; row: SubRow }
  /** AMR-6: one external job of an agent, in the sub-agent column of the whole map. */
  | { kind: "job"; sessionId: string; row: JobRow }
  | { kind: "submore"; sessionId: string; count: number }
  /** The open session's rows are loading, or did not load. */
  | { kind: "subnote"; sessionId: string; failed: boolean }
  /** AMR-9. One station of the delivery rail. `picked`: the station filter is on it. */
  | { kind: "station"; row: StationRow; picked: boolean }
  /** AMR-9. The head of the People station. */
  | { kind: "people"; count: number }
  /** AMR-9. One person who holds a question or an approval. */
  | { kind: "personrow"; row: PersonRow }
  /** AMR-9. Where the batons to one station join. `target`: the station or the People row. */
  | { kind: "trunk"; count: number; tone: BatonTone; target: string }
);

export type GraphEdgeKind = "tree" | "dispatch" | "baton" | "trunk";

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  kind: GraphEdgeKind;
  /** The target is not right of the source, so the line bends out to the right. */
  side: boolean;
  /** AMR-9: the tone of a `baton` or `trunk` line, or of a line that `waits`. */
  tone?: BatonTone;
  /**
   * AMR-9: a `dispatch` or `tree` line into a card whose baton its own
   * dispatcher holds. It draws in the baton style, so no second line loops back.
   */
  waits?: boolean;
  /** AMR-8: the SW-115 kind of a `dispatch` line between two cards. */
  line?: LineKind;
  /** AMR-8: the line runs from the bottom of the head to the top of a card in the row under it. */
  down?: boolean;
  /** AMR-8: the bottom handle of the head that a `down` line leaves from, 0 to `DOWN_SLOTS` - 1. */
  slot?: number;
  /** AMR-8: a labelled line between two cards of one column runs left edge to left edge, through the gap. */
  loop?: boolean;
  /**
   * AMR-8: the label of the line and its box, in a free spot near the card at
   * the end of the line. A line with no free spot draws no label. Never on a card.
   */
  label?: { text: string; x: number; y: number; w: number; h: number };
  /**
   * AMR-12: on the whole map, the route of a line between two agent cards, on
   * right angles. The view draws these points, so the test and the screen agree.
   * `from` and `to` are the sides it leaves and enters. Absent: React Flow
   * draws the line between the handles.
   */
  route?: {
    from: Side;
    to: Side;
    points: Pt[];
    /**
     * AMR-25: the trunk of a dispatch line. The lines of one dispatcher and one
     * kind share one exit point and one trunk. `dot`: where this branch leaves it.
     */
    fan?: string;
    dot?: Pt;
  };
}

/**
 * AMR-8. The frame of one team on the whole map, drawn behind its cards. It is
 * no node: it holds no line, and no bound counts it. `head` is the node id of
 * the orchestrator whose chevron rolls the team up, or `null` when the frame
 * has no chevron (a team of one, or a nested frame).
 */
export interface GraphFrame {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  team: Team | SubTeam;
  nested: boolean;
  head: string | null;
  fade?: "miss";
}

export interface Graph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  /**
   * AMR-9: the sessions that a node stands for on this map. A baton line to
   * another agent ends only on one of them, and a card whose agent is not in
   * it reads "Waits on another agent" (`waitedAgent`).
   */
  reach?: ReadonlySet<string>;
  /** AMR-7: the node ids of the matches of a find on the whole map. Fit centres on them. */
  matches?: string[];
  /** AMR-8: the team frames of the whole map, outer frames first. */
  frames?: GraphFrame[];
}

/** AMR-7. The whole map: the folds of the member, and the sub-agent rows of the tree read. */
export interface WholeInput {
  folds: TreeFolds;
  /**
   * The child rows by session, from a good tree read: the sub-agents and,
   * AMR-6, the jobs, in the order of `downRows`. A session with no entry got
   * no row from the caps, so it reads "+N more". `null` while the tree read loads.
   */
  subs: ReadonlyMap<string, readonly DownRow[]> | null;
  /** The answer is not a tree: the rows did not load, and each note says so. */
  failed?: boolean;
  /** AMR-20: "Group by machine". Off by default: no machine node, and the card columns move left. */
  byMachine?: boolean;
}

export interface GraphOptions extends PlanOptions {
  /** The root font size over 16, so density scales the graph. */
  unit: number;
  /** The one session whose sub-agents show. */
  subs?: OpenSubs | null;
  /** AMR-9: the batons of the sessions in scope, and the station of the filter. Absent: no rail. */
  rail?: RailInput | null;
  /** AMR-7: the whole map. Absent: the bounded map of AMR-5. */
  whole?: WholeInput | null;
  /** LIMIT-1c: the limits of the machine of these sessions, for a machine node. */
  limitsOf?: (sessions: readonly LensSession[]) => MachineLimit[];
  /** MCAP-6b: the state of a machine that is down, for its node. */
  downOf?: (person: string, host: string | null) => MachineState | null;
  /** MCAP-6b: the sessions on a machine that is down. Their cards draw muted. */
  downIds?: ReadonlySet<string>;
}

export interface RailInput {
  board: BatonBoard;
  picked: StationKey | null;
}

/** The one open session. `rows` is `null` while they load, or after a failed read. */
export interface OpenSubs {
  sessionId: string;
  rows: readonly SubRow[] | null;
  failed?: boolean;
}

/** The four columns, left to right. They never move, so a refresh keeps each node in place. */
/**
 * AMR-9: the rail stands right of the sub-agent column and the trunk room, so
 * an open sub-agent column never moves it.
 */
export const GRAPH_X = { root: 0, person: 166, orch: 388, session: 626, rail: 1240 } as const;
/**
 * AMR-7: the columns of the whole map with "Group by machine" (AMR-20). The
 * machine column stands between the person and the orchestrator.
 * The rail stands clear of the sub-agent column (1216 + 230), with room for the trunk nodes.
 * AMR-8: the gap between the orchestrator (612 + 214) and the agents is 94, so the
 * label of a line ("hands off to") fits in it, clear of both cards.
 * AMR-23: the gap after the person is 48 (it was 16), so the lines that leave
 * the person card have room for their own turns, and no line bundles in it.
 * AMR-27: the gap after a person, a machine and an agent is 64 here and in `TREE_X`.
 * `GRAPH_X` below is the scoped map of one person, and it keeps its own gaps.
 */
export const TREE_X_BY_MACHINE = { root: 0, person: 206, machine: 476, orch: 746, session: 1054, sub: 1382, rail: 1734 } as const;
/** How far the card columns move left when the machine column is gone. */
const MACHINE_STEP = TREE_X_BY_MACHINE.orch - TREE_X_BY_MACHINE.machine;
/**
 * AMR-20 (task 4374): the columns of the whole map by default, with no machine
 * level. The orchestrator takes the place of the machine column, and every
 * column right of it moves left by the same step. So the gaps of AMR-8 and
 * AMR-12 stay: 94 between the orchestrator and the agents, 32 before the
 * sub-agents, and the room of the trunk nodes before the rail.
 */
export const TREE_X = {
  root: TREE_X_BY_MACHINE.root,
  person: TREE_X_BY_MACHINE.person,
  orch: TREE_X_BY_MACHINE.orch - MACHINE_STEP,
  session: TREE_X_BY_MACHINE.session - MACHINE_STEP,
  sub: TREE_X_BY_MACHINE.sub - MACHINE_STEP,
  rail: TREE_X_BY_MACHINE.rail - MACHINE_STEP,
} as const;
/** AMR-20. The x of each card column of the whole map. */
export type TreeColumns = Record<"root" | "person" | "orch" | "session" | "sub" | "rail", number>;
/** AMR-20. The columns of the whole map with "Group by machine" on or off. */
export function treeColumns(byMachine: boolean): TreeColumns {
  return byMachine ? TREE_X_BY_MACHINE : TREE_X;
}
export const GRAPH_W = {
  root: 142,
  person: 206,
  machine: 206,
  orch: 214,
  session: 264,
  sub: 230,
  station: 220,
  trunk: 34,
} as const;
/**
 * AMR-22 (task 4781): a card never grows after the layout, so each height holds
 * the worst case at compact density too. `card` is a folded person, with three
 * lines of counts (`CARD_FIT` in `AgentGraphLens.tsx`). In `root` the totals
 * can wrap. `person` is an open person.
 */
export const GRAPH_H = {
  root: 104,
  person: 76,
  card: 150,
  orch: 96,
  /** AMR-20d: an orchestrator with lanes on other machines: one more line, for its team chip and that count. */
  orchSpread: 118,
  context: 72,
  /** AMR-20d: a machine name wraps to two lines at Fit, so it reads whole with its rollup. */
  machine: 84,
  session: 82,
  row: 40,
  sub: 30,
  station: 48,
  trunk: 22,
} as const;
export const ROOT_ID = "root";
/** The space between the agents and the next column. */
export const COLUMN_GAP = 32;
/**
 * AMR-27: the gap right of a person, a machine and an agent holds a trunk 26 right of its card and a round
 * turn, so it is at least 64. Rows and rings of a team keep COLUMN_GAP.
 */
export const CURVE_GAP = 64;
/** AMR-27: how far right of its card a trunk stands. */
export const TRUNK_OFF = 26;
/** How far below the top of what it holds a node may sit, so the first view holds it. */
const ROOT_LOWEST = 140;
const GAP = 10;
/** AMR-24: the width of one lane of a dispatch line, the lanes that the gap holds at most, and the room for the turns and the heads. */
const LANE_PX = 8;
/** The gap stops at GAP_WIDEN_MAX, so past about 30 lines the lane pitch shrinks to the router's 3px floor. Checked to 40 lines from one card. */
const GAP_LANES_MAX = 30;
const GAP_SPARE = 52;
const GAP_WIDEN_MAX = 300;
const PERSON_GAP = 24;
/** AMR-8: the room of the head of a frame (its chip and its count), and the padding inside it. */
export const TEAM_HEAD = 28;
export const TEAM_PAD = 10;
/** AMR-8: the room of the head of a nested frame, and the gap between the head and the row under it. */
const NEST_HEAD = 24;
/** AMR-12: the band under the head of a row holds a lane for each line that leaves it. */
const ROW_GAP = 64;
/** AMR-8: the most cards on one line of a row. More wrap to the next line, so the rail stays in its column. */
export const ROW_MAX = 3;
/** AMR-8: the bottom handles of a head, so each line of a row leaves from its own point. */
export const DOWN_SLOTS = 6;
/** AMR-8: the size of the label of a line. The view draws the box at this size. */
export const LABEL_H = 16;
/**
 * AMR-12: the room between a trunk node and its station. The head of the
 * trunk line (9.6 units long) fits in it, with a gap to the count chip.
 */
export const TRUNK_GAP = 24;
export const labelWidth = (text: string): number => Math.ceil(text.length * 6.2) + 10;

/**
 * AMR-8. The centres of `n` boxes of `w` by `h` on a ring, the first at the
 * top, clockwise. The ring grows until no two boxes overlap. Pure, so a
 * vitest proves it.
 */
export function ringSpots(n: number, w: number, h: number): Array<{ x: number; y: number }> {
  if (n <= 1) return [{ x: 0, y: 0 }];
  const step = 2 * Math.sin(Math.PI / n);
  let rx = w / step;
  let ry = h / step;
  let spots: Array<{ x: number; y: number }> = [];
  for (let k = 0; k < 60; k++) {
    spots = Array.from({ length: n }, (_, i) => {
      const a = -Math.PI / 2 + (2 * Math.PI * i) / n;
      return { x: Math.round(rx * Math.cos(a)), y: Math.round(ry * Math.sin(a)) };
    });
    const clear = spots.every((p, i) => spots.every((q, j) => j <= i || Math.abs(p.x - q.x) >= w || Math.abs(p.y - q.y) >= h));
    if (clear) return spots;
    rx *= 1.1;
    ry *= 1.1;
  }
  return spots;
}

export { contextNodeId, personNodeId, sessionNodeId };
export const restNodeId = (person: string): string => `r:${person}`;
export const bucketNodeId = (person: string, state: LensState): string => `k:${person}:${state}`;
/** AMR-9: the node ids of the rail. */
export const stationNodeId = (key: StationKey): string => `st:${key}`;
export const PEOPLE_STATION_ID = "st:people";
export const personRowId = (person: string): string => `pr:${person}`;
export const trunkNodeId = (target: string): string => `tk:${target}`;
/**
 * The sub-agent rows of the open session, from the top of its card: at most
 * `SUB_ROWS_MAX`, then one row that opens the full list. Returns the bottom of
 * the column, or `top` when the session is not the open one.
 */
function placeSubs(
  graph: Graph,
  subs: OpenSubs | null | undefined,
  session: LensSession,
  at: { x: number; top: number; u: number },
): number {
  if (!subs || subs.sessionId !== session.id || session.subs.total === 0) return at.top;
  const from = sessionNodeId(session.id);
  const h = GRAPH_H.sub * at.u;
  let y = at.top;
  const put = (id: string, node: DistributiveOmit<GraphNode, "id" | "x" | "y" | "w" | "h">) => {
    graph.nodes.push({ ...node, id, x: at.x, y, w: GRAPH_W.sub * at.u, h } as GraphNode);
    graph.edges.push({ id: `${from}>${id}`, from, to: id, kind: "tree", side: false });
    y += h + 6 * at.u;
  };
  if (!subs.rows) {
    put(`u:${session.id}:note`, { kind: "subnote", sessionId: session.id, failed: subs.failed === true });
    return y;
  }
  const rows = subs.rows.slice(0, SUB_ROWS_MAX);
  for (const row of rows) put(`u:${session.id}:${row.id}`, { kind: "sub", sessionId: session.id, row });
  const more = Math.max(session.subs.total, subs.rows.length) - rows.length;
  if (more > 0) put(`u:${session.id}:more`, { kind: "submore", sessionId: session.id, count: more });
  return y;
}

type DistributiveOmit<T, K extends keyof never> = T extends unknown ? Omit<T, K> : never;

/**
 * AMR-5b. The ids of the context nodes that the map draws: a context card draws
 * only while a lane that it dispatched draws a card. ONE rule for the layout and
 * for the view, which closes the details of a context whose card left the map.
 * `plans` is the `planMap` of the same options, when the caller has it.
 */
export function drawnContextIds(
  model: LensModel,
  options: PlanOptions & { whole?: WholeInput | null },
  plans?: readonly PersonPlan[],
): Set<string> {
  if (options.whole) {
    // AMR-7: on the whole map a context draws while a lane of it is in the tree.
    // The one fold rule of `placeWhole`: a fold, unless a find opens the way.
    const tree = wholeTree(model, treeOptions(options));
    const path = findPath(tree, options.find, options.nameOf);
    if (foldedOnMap(options.whole.folds, path, ROOT_ID)) return new Set();
    // AMR-20d: with the machine level, a context draws only while a lane of it draws a card.
    // A lane under a folded orchestrator counts: the orchestrator card stands for it.
    const inTree: ReadonlySet<string> = tree.byMachine
      ? new Set(tree.sessions.filter((s) => drawnUnder(tree, options.whole!.folds, path, s.id)).map((s) => s.id))
      : new Set(tree.sessions.map((s) => s.id));
    return new Set(model.contexts.filter((c) => c.lanes.some((id) => inTree.has(id))).map((c) => c.id));
  }
  plans ??= planMap(model, options);
  const inScope = options.person ? model.sessions.filter((s) => s.person === options.person) : model.sessions;
  const rootFolded = !isFiltering(options) && options.folds.get(ROOT_ID) === false;
  if (inScope.length === 0 || rootFolded) return new Set();
  const drawn = new Set(plans.filter((p) => p.open).flatMap((p) => [...p.shown]));
  return new Set(model.contexts.filter((c) => c.lanes.some((id) => drawn.has(id))).map((c) => c.id));
}

/**
 * The one map of the Agents view (AMR-5): the scope, each person, their
 * orchestrators, their agents and the sub-agents of the one open agent.
 * `planMap` bounds the cards. A fold, a state node and the "idle or done" node
 * stand for what they hide, so a dispatch line always has an end.
 */
export function layoutGraph(model: LensModel, options: GraphOptions): Graph {
  const { unit: u, subs, person: scope, folds, find, nameOf } = options;
  const filtering = isFiltering(options);
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  const graph: Graph = { nodes, edges };
  const seen = new Set<string>();
  const link = (from: string, to: string, kind: GraphEdgeKind) => {
    const id = `${from}>${to}`;
    if (from === to || seen.has(id)) return;
    seen.add(id);
    edges.push({ id, from, to, kind, side: false });
  };
  const inScope = scope ? model.sessions.filter((s) => s.person === scope) : model.sessions;
  if (inScope.length === 0) return graph;
  if (options.whole) return placeWhole(model, options, options.whole, inScope);
  const rootFolded = !filtering && folds.get(ROOT_ID) === false;
  const plans = planMap(model, options);
  const orchX = GRAPH_X.orch;
  const sessionX = GRAPH_X.session;
  const subX = (sessionX + GRAPH_W.session + CURVE_GAP) * u;
  /** Session id to the node that draws it, or that stands for it. */
  const rep = new Map<string, string>();
  /** The sessions that draw their own card. */
  const own = new Set<string>();
  const centers: number[] = [];
  let y = 0;
  const drawnIds = drawnContextIds(model, options, plans);
  const contexts = model.contexts.filter((c) => drawnIds.has(c.id));
  /** A context draws under its person when that person is open on the map. Else after the people. */
  const homeOf = new Map(
    contexts.map((c) => [c.id, plans.some((p) => p.open && p.person === c.person) ? c.person : null]),
  );
  const placed = new Set<string>();

  for (const plan of rootFolded ? [] : plans) {
    const person = model.people.find((p) => p.person === plan.person)!;
    const pid = personNodeId(plan.person);
    const h = (plan.open ? GRAPH_H.person : GRAPH_H.card) * u;
    const blockTop = y;
    const kids: number[] = [];
    const put = (node: DistributiveOmit<GraphNode, "x" | "y" | "w" | "h">, x: number, w: number, tall: number, top: number) => {
      nodes.push({ ...node, x, y: top, w: w * u, h: tall * u } as GraphNode);
    };
    /** One agent card in the agent column, with its sub-agent rows. */
    const card = (s: LensSession, holder: string) => {
      const id = sessionNodeId(s.id);
      put({ id, kind: "session", session: s }, sessionX * u, GRAPH_W.session, GRAPH_H.session, y);
      own.add(s.id);
      rep.set(s.id, id);
      const mine = s.dispatchers.some((d) => model.byId.get(d)?.person === s.person && plan.shown.has(d));
      // A card that no agent of its own person dispatched hangs from its holder.
      if (!mine) link(holder, id, "tree");
      const centre = y + (GRAPH_H.session * u) / 2;
      const bottom = placeSubs(graph, subs, s, { x: subX, top: y, u });
      y = Math.max(y + (GRAPH_H.session + GAP) * u, bottom + (GAP - 6) * u);
      return centre;
    };

    /**
     * AMR-5b. A context card under this person, and the lanes of the person that
     * it dispatched with no orchestrator of their own, which hang from it.
     */
    const contextCard = (c: LensContext, lanes: readonly LensSession[]) => {
      const id = contextNodeId(c.id);
      const from = y;
      const inGroup = lanes.map((s) => card(s, id));
      const tall = GRAPH_H.context * u;
      const top = inGroup.length > 0
        ? Math.max(Math.min((inGroup[0] + inGroup[inGroup.length - 1]) / 2 - tall / 2, from + ROOT_LOWEST * u), from)
        : from;
      put({ id, kind: "context", context: c, person: plan.person }, orchX * u, GRAPH_W.orch, GRAPH_H.context, top);
      placed.add(c.id);
      link(pid, id, "tree");
      kids.push(top + tall / 2);
      y = Math.max(y, top + tall + GAP * u);
    };
    /** The lanes of a group with no orchestrator: each context of this person takes its own first. */
    const ownLanes = (lanes: readonly LensSession[]) => {
      let left = [...lanes];
      for (const c of contexts) {
        if (homeOf.get(c.id) !== plan.person || placed.has(c.id)) continue;
        const held = left.filter((s) => s.contexts.includes(c.id));
        left = left.filter((s) => !held.includes(s));
        contextCard(c, held);
      }
      for (const s of left) kids.push(card(s, pid));
    };

    if (plan.open) {
      for (const group of orderGroups(person.groups, options.starts)) {
        const orch = group.orch;
        const lanes = group.sessions.filter((s) => plan.shown.has(s.id));
        if (!orch) {
          ownLanes(lanes);
          continue;
        }
        if (!plan.shown.has(orch.id)) {
          for (const s of lanes) kids.push(card(s, pid));
          continue;
        }
        const id = sessionNodeId(orch.id);
        const folded = !filtering && folds.get(id) === false;
        const inGroup: number[] = [];
        const from = y;
        for (const s of lanes) inGroup.push(card(s, id));
        const tall = GRAPH_H.orch * u;
        let top = from;
        if (inGroup.length > 0) {
          // A tall group keeps its card near its top, where the view is.
          const centred = (inGroup[0] + inGroup[inGroup.length - 1]) / 2 - tall / 2;
          top = Math.max(Math.min(centred, from + ROOT_LOWEST * u), from);
        }
        const members = membersOf(group).filter(
          (s) => matchesFind(s, find, nameOf(s.person)) && (!options.only || options.only.has(s.id)),
        );
        const hidden = members.filter((s) => s.id !== orch.id && !plan.shown.has(s.id)).length;
        put(
          { id, kind: "orch", session: orch, members, hidden, folded, canFold: !filtering && group.sessions.length > 0 },
          orchX * u,
          GRAPH_W.orch,
          GRAPH_H.orch,
          top,
        );
        own.add(orch.id);
        rep.set(orch.id, id);
        link(pid, id, "tree");
        kids.push(top + tall / 2);
        // A short group must not let the tall orchestrator overlap what follows.
        y = Math.max(y, top + tall + GAP * u);
        const bottom = placeSubs(graph, subs, orch, { x: subX, top: Math.max(top, from), u });
        if (bottom > top) y = Math.max(y, bottom + (GAP - 6) * u);
      }
      // A context of this person whose lanes are all of other people, or under an orchestrator.
      ownLanes([]);
      const row = (node: DistributiveOmit<GraphNode, "x" | "y" | "w" | "h">) => {
        put(node, sessionX * u, GRAPH_W.session, GRAPH_H.row, y);
        link(pid, node.id, "tree");
        kids.push(y + (GRAPH_H.row * u) / 2);
        y += (GRAPH_H.row + GAP) * u;
      };
      for (const bucket of plan.buckets) {
        const id = bucketNodeId(plan.person, bucket.state);
        row({ id, kind: "bucket", person: plan.person, state: bucket.state, sessions: bucket.sessions, next: bucket.next });
        for (const s of bucket.sessions) if (!rep.has(s.id)) rep.set(s.id, id);
      }
      if (plan.rest) {
        const id = restNodeId(plan.person);
        row({ id, kind: "rest", person: plan.person, count: plan.rest.count, open: plan.rest.open });
        for (const s of plan.sessions) if (!rep.has(s.id) && !isActive(s)) rep.set(s.id, id);
      }
      // An agent under a folded orchestrator stands where its orchestrator does:
      // on its card, in its state node or in the "idle or done" node. An agent
      // with nothing else stands on its person, so no line is lost.
      for (const group of person.groups) {
        const stand = group.orch ? rep.get(group.orch.id) : undefined;
        const folded = group.orch !== null && folds.get(sessionNodeId(group.orch.id)) === false;
        for (const s of group.sessions) {
          if (folded && stand && !own.has(s.id)) rep.set(s.id, stand);
        }
      }
      for (const s of plan.sessions) if (!rep.has(s.id)) rep.set(s.id, pid);
    } else {
      for (const s of plan.sessions) rep.set(s.id, pid);
    }
    const middle = kids.length > 0 ? (Math.min(...kids) + Math.max(...kids)) / 2 : blockTop + h / 2;
    const top = Math.max(Math.min(middle - h / 2, blockTop + ROOT_LOWEST * u), blockTop);
    put(
      {
        id: pid,
        kind: "person",
        person: plan.person,
        sessions: plan.sessions,
        folded: !plan.open,
        // A find ignores a fold, but the bound can fold a person under it.
        canFold: !filtering || !plan.open,
      },
      GRAPH_X.person * u,
      GRAPH_W.person,
      plan.open ? GRAPH_H.person : GRAPH_H.card,
      top,
    );
    link(ROOT_ID, pid, "tree");
    centers.push(top + h / 2);
    y = Math.max(y, top + h + GAP * u) + (PERSON_GAP - GAP) * u;
  }

  // AMR-5b: a context whose person is not open on the map draws after the people.
  for (const c of contexts) {
    if (placed.has(c.id)) continue;
    const id = contextNodeId(c.id);
    const h = GRAPH_H.context * u;
    nodes.push({ id, kind: "context", context: c, person: null, x: orchX * u, y, w: GRAPH_W.orch * u, h });
    placed.add(c.id);
    link(ROOT_ID, id, "tree");
    centers.push(y + h / 2);
    y += h + GAP * u;
  }

  const tall = GRAPH_H.root * u;
  const middle = centers.length > 0 ? (centers[0] + centers[centers.length - 1]) / 2 : tall / 2;
  nodes.push({
    id: ROOT_ID,
    kind: "root",
    person: scope,
    sessions: inScope,
    folded: rootFolded,
    canFold: !filtering,
    x: GRAPH_X.root,
    y: Math.max(Math.min(middle - tall / 2, ROOT_LOWEST * u), 0),
    w: GRAPH_W.root * u,
    h: tall,
  });

  // The dispatch lines, between whatever stands for each end.
  for (const s of inScope) {
    const to = rep.get(s.id);
    if (!to) continue;
    for (const dispatcher of s.dispatchers) {
      const from = rep.get(dispatcher);
      if (!from) continue;
      // Two fold nodes of one person say nothing: the person holds both.
      if (!own.has(s.id) && !own.has(dispatcher) && model.byId.get(dispatcher)?.person === s.person) continue;
      link(from, to, "dispatch");
    }
  }
  // AMR-5b: a context card to each lane it dispatched, or what stands for it.
  for (const c of contexts) {
    for (const lane of c.lanes) {
      const to = rep.get(lane);
      if (to) link(contextNodeId(c.id), to, "dispatch");
    }
  }

  const reach = new Set(rep.keys());
  graph.reach = reach;
  if (options.rail) placeRail(graph, model, options.rail, { u, rep, own, placed, reach, x: GRAPH_X.rail });

  for (const edge of edges) {
    const from = nodes.find((n) => n.id === edge.from)!;
    const to = nodes.find((n) => n.id === edge.to)!;
    edge.side = to.x <= from.x;
  }
  return graph;
}


/** AMR-7. The options of `wholeTree` out of the options of the map. */
function treeOptions(options: PlanOptions & { whole?: WholeInput | null }) {
  return {
    person: options.person,
    only: options.only ?? null,
    ended: options.ended ?? null,
    pin: options.pin,
    starts: options.starts,
    me: options.me,
    byMachine: options.whole?.byMachine === true,
  };
}

/**
 * AMR-7 (task 4208). The whole map: the scope, each person, their machines
 * (with "Group by machine" only, AMR-20), the orchestrators and the agents,
 * and the sub-agent rows of each agent. No
 * bound folds a card. A folded node keeps its place: the nodes under it draw
 * no card, and it stands for them, so a dispatch line still has an end. A
 * find dims each node off the path to a match, and removes none.
 */
function placeWhole(model: LensModel, options: GraphOptions, input: WholeInput, inScope: readonly LensSession[], wide = false): Graph {
  const u = options.unit;
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  const frames: GraphFrame[] = [];
  const graph: Graph = { nodes, edges, frames };
  const seen = new Set<string>();
  const link = (from: string, to: string, kind: GraphEdgeKind, extra: Pick<GraphEdge, "line" | "down" | "slot"> = {}) => {
    const id = `${from}>${to}`;
    if (from === to || seen.has(id)) return;
    seen.add(id);
    edges.push({
      id,
      from,
      to,
      kind,
      side: false,
      ...(extra.line ? { line: extra.line } : {}),
      ...(extra.down ? { down: true, slot: extra.slot ?? 0 } : {}),
    });
  };
  /** AMR-8: the SW-115 kind of the line from one session to another. */
  const lineOf = (from: string, to: string): LineKind | undefined => model.lineKinds?.get(lineKey(from, to));
  const tree: WholeTree = wholeTree(model, treeOptions(options));
  // AMR-20: with no machine level, each card column stands one level left.
  // AMR-24: the gap between the orchestrators and the agents holds the lanes of the dispatch lines.
  // It grows with their number, so each line gets a lane of LANE_PX, up to GAP_LANES_MAX lines.
  // Past 30 lines the lane pitch shrinks to the router floor of 3px, and buses bundle.
  // `dispatches` counts every dispatch line of the whole map, not the lines of one corridor.
  // So a map with many orchestrators widens the gap more than one corridor needs.
  // Example: bigFleet(120) gets a gap 198px wider, and the canvas grows from 1254 to 1452px.
  // Every column right of the gap moves by the same step, so the other gaps stay.
  const base = treeColumns(tree.byMachine);
  const dispatches = tree.sessions.reduce((sum, s) => sum + s.dispatchers.length, 0);
  const need = Math.min(dispatches, GAP_LANES_MAX) * LANE_PX + GAP_SPARE;
  const widen = Math.min(GAP_WIDEN_MAX, Math.max(0, need - (base.session - base.orch - GRAPH_W.orch)));
  // With no machine level, a row or a ring starts in the orchestrator column, so the gap left of it holds lanes too.
  // The gap left of it grows only on the second try (`wide`): a map whose lines already keep apart needs no room there.
  const early = tree.byMachine || !wide ? 0 : Math.min(GAP_WIDEN_MAX, Math.max(0, need - (base.orch - base.person - GRAPH_W.person)));
  const X: TreeColumns = {
    ...base,
    orch: base.orch + early,
    session: base.session + early + widen,
    sub: base.sub + early + widen,
    rail: base.rail + early + widen,
  };
  const path: FindPath | null = findPath(tree, options.find, options.nameOf);
  const folded = (id: string) => foldedOnMap(input.folds, path, id);
  /** A node that a find dims: off the path, and no match. */
  const miss = (id: string, match: boolean) => (path && !match && !path.open.has(id) ? "miss" : undefined);
  const rep = new Map<string, string>();
  const own = new Set<string>();
  const rootFolded = folded(ROOT_ID);
  const put = (node: DistributiveOmit<GraphNode, "x" | "y" | "w" | "h">, x: number, w: number, tall: number, top: number) => {
    nodes.push({ ...node, x: x * u, y: top, w: w * u, h: tall * u } as GraphNode);
  };
  /** Where a node with children sits: by the middle of what it holds, near the top of a tall block. */
  const centred = (kids: readonly number[], from: number, tall: number) =>
    kids.length > 0 ? Math.max(Math.min((Math.min(...kids) + Math.max(...kids)) / 2 - tall / 2, from + ROOT_LOWEST * u), from) : from;
  let y = 0;

  /**
   * The last sub-agent row of each session whose rows draw. A baton to the rail
   * starts at its right edge, so no baton crosses the sub-agent column.
   */
  const lastSub = new Map<string, string>();
  /**
   * The child rows of a session, from `top` in the sub-agent column: at most
   * `DOWN_ROWS_MAX` sub-agents and jobs, the most urgent first, then "+N more"
   * (AMR-6). Returns the bottom.
   */
  const subRows = (s: LensSession, top: number, x: number = X.sub): number => {
    if (!hasDown(s) || folded(subsNodeId(s.id))) return top;
    const from = sessionNodeId(s.id);
    const h = GRAPH_H.sub * u;
    let at = top;
    const row = (id: string, node: DistributiveOmit<GraphNode, "id" | "x" | "y" | "w" | "h">) => {
      const fade = path && !path.matches.has(s.id) ? "miss" : undefined;
      nodes.push({ ...node, id, x: x * u, y: at, w: GRAPH_W.sub * u, h, ...(fade ? { fade } : {}) } as GraphNode);
      link(from, id, "tree");
      lastSub.set(s.id, id);
      at += h + 6 * u;
    };
    if (input.failed || !input.subs) {
      row(`u:${s.id}:note`, { kind: "subnote", sessionId: s.id, failed: input.failed === true });
      return at;
    }
    // A good read that the caps cut to no row for this session: "+N more".
    const { shown, more } = cardRows(s, input.subs.get(s.id) ?? []);
    for (const r of shown) {
      const id = `u:${s.id}:${r.id}`;
      if (isJobRow(r)) row(id, { kind: "job", sessionId: s.id, row: r });
      else row(id, { kind: "sub", sessionId: s.id, row: r });
    }
    if (more > 0) row(`u:${s.id}:more`, { kind: "submore", sessionId: s.id, count: more });
    return at;
  };
  /** AMR-8: how many child rows `subRows` draws for a session, so a ring or a row can make room. */
  const rowCount = (s: LensSession): number => {
    if (!hasDown(s) || folded(subsNodeId(s.id))) return 0;
    if (input.failed || !input.subs) return 1;
    const { shown, more } = cardRows(s, input.subs.get(s.id) ?? []);
    return shown.length + (more > 0 ? 1 : 0);
  };
  const fadeOf = (s: LensSession) => miss(sessionNodeId(s.id), path?.matches.has(s.id) ?? false) ?? (isActive(s) && !options.downIds?.has(s.id) ? undefined : "quiet");
  /**
   * One agent card, its sub-agent rows, and the line from what holds it.
   * Returns its centre. AMR-20: a lane with no orchestrator stays in the agent
   * column. When the line from its person crosses a card, `routeCards` routes it.
   */
  const card = (s: LensSession, holder: string, holderSession: string | null): number => {
    const id = sessionNodeId(s.id);
    const fade = fadeOf(s);
    put(
      { id, kind: "session", session: s, subsOpen: hasDown(s) && !folded(subsNodeId(s.id)), ...(fade ? { fade } : {}) },
      X.session,
      GRAPH_W.session,
      GRAPH_H.session,
      y,
    );
    own.add(s.id);
    rep.set(s.id, id);
    const sent = holderSession !== null && s.dispatchers.includes(holderSession);
    // AMR-8: an empty holder draws no line: the line of the member that dispatched the card draws.
    if (holder) link(holder, id, sent ? "dispatch" : "tree", sent ? { line: lineOf(holderSession, s.id) } : {});
    const centre = y + (GRAPH_H.session * u) / 2;
    const bottom = subRows(s, y);
    y = Math.max(y + (GRAPH_H.session + GAP) * u, bottom + (GAP - 6) * u);
    return centre;
  };
  /**
   * AMR-8. One agent card of a row or a ring at (`x`, `top`), with its child
   * rows under it. The head draws the line only to a card that no other member
   * dispatched: the line of that member draws instead. Returns its bottom.
   */
  const cardAt = (
    s: LensSession,
    head: LensSession,
    inTeam: ReadonlySet<string>,
    x: number,
    top: number,
    down: boolean,
    slot = 0,
  ): number => {
    const id = sessionNodeId(s.id);
    const fade = fadeOf(s);
    put(
      { id, kind: "session", session: s, subsOpen: hasDown(s) && !folded(subsNodeId(s.id)), ...(fade ? { fade } : {}) },
      x,
      GRAPH_W.session,
      GRAPH_H.session,
      top,
    );
    own.add(s.id);
    rep.set(s.id, id);
    const hid = sessionNodeId(head.id);
    if (s.dispatchers.includes(head.id)) link(hid, id, "dispatch", { line: lineOf(head.id, s.id), down, slot });
    else if (!s.dispatchers.some((d) => inTeam.has(d))) link(hid, id, "tree", { down, slot });
    const bottom = subRows(s, top + (GRAPH_H.session + 6) * u, x);
    return Math.max(top + GRAPH_H.session * u, bottom - 6 * u);
  };
  /** AMR-8: the box of each node added since `from`, and of each frame since `framesFrom`. */
  const boxSince = (from: number, framesFrom: number) => {
    const all = [...nodes.slice(from), ...frames.slice(framesFrom)];
    return {
      x0: Math.min(...all.map((n) => n.x)),
      x1: Math.max(...all.map((n) => n.x + n.w)),
      y1: Math.max(...all.map((n) => n.y + n.h)),
    };
  };

  /** AMR-8: a frame of a team that no find reaches is dimmed with its cards. */
  const frameFade = (members: readonly LensSession[]) => (path && !members.some((s) => path.matches.has(s.id)) ? "miss" : undefined);
  /**
   * AMR-8. The frame of one team around what `body` places: the head room for
   * its chip and its count first, then the members, then the padding. `lead`
   * is the node of the chevron that rolls the team up. Returns the centre of
   * the head card.
   */
  const framed = (team: Team, lead: string | null, body: () => number): number => {
    const top = y;
    y += TEAM_HEAD * u;
    const from = nodes.length;
    const framesFrom = frames.length;
    const centre = body();
    const box = boxSince(from, framesFrom);
    const pad = TEAM_PAD * u;
    const bottom = box.y1 + pad;
    const fade = frameFade(team.members);
    // The outer frame goes first, so a nested frame draws above it.
    frames.splice(framesFrom, 0, {
      id: team.id,
      x: box.x0 - pad,
      y: top,
      w: box.x1 - box.x0 + 2 * pad,
      h: bottom - top,
      team,
      nested: false,
      head: lead,
      ...(fade ? { fade } : {}),
    });
    y = Math.max(y, bottom + GAP * u);
    return centre;
  };
  /**
   * The orchestrator card of a group and its lanes. Without a frame, or rolled
   * up, the lanes stand in the column of AMR-7. In a frame, the topology of the
   * team sets the places (`Team.layout`). Returns the centre of the orchestrator.
   */
  /** `holder`: the node that holds the orchestrator, its machine or (AMR-20) its person. */
  const placeGroup = (
    orch: LensSession,
    lanes: readonly LensSession[],
    holder: string,
    team: Team | null,
    inFrame: boolean,
    apart = 0,
  ): number => {
    const oid = sessionNodeId(orch.id);
    const oFolded = folded(oid);
    // AMR-20d: a head with lanes on other machines has one more line, for its team chip and that count.
    const orchH = apart > 0 ? GRAPH_H.orchSpread : GRAPH_H.orch;
    const tall = orchH * u;
    const putOrch = (x: number, top: number) => {
      const fade = fadeOf(orch);
      put(
        {
          id: oid,
          kind: "orch",
          session: orch,
          members: [orch, ...lanes],
          hidden: oFolded ? lanes.length : 0,
          folded: oFolded,
          // AMR-8: in an open frame, the chevron sits on the frame.
          canFold: lanes.length > 0 && !inFrame,
          subsOpen: hasDown(orch) && !folded(subsNodeId(orch.id)),
          ...(team ? { team } : {}),
          ...(apart > 0 ? { apart } : {}),
          ...(fade ? { fade } : {}),
        },
        x,
        GRAPH_W.orch,
        orchH,
        top,
      );
      own.add(orch.id);
      rep.set(orch.id, oid);
      link(holder, oid, "tree");
    };
    const layout = inFrame && team ? team.layout : "column";
    const inTeam = new Set([orch.id, ...lanes.map((s) => s.id)]);
    /**
     * AMR-20d: with the machine level, a row or a ring starts in the agent
     * column. So it keeps the gap left of the agents free, where the lines
     * between machines run, and no line crosses its cards.
     */
    const teamX = tree.byMachine ? X.session : X.orch;
    if (layout === "row") {
      // The head above, the lanes in rows of at most ROW_MAX under it, each with its rows under its card.
      const step = GRAPH_W.session + COLUMN_GAP;
      const perLine = Math.min(lanes.length, ROW_MAX);
      const xs = lanes.map((_, k) => teamX + (k % ROW_MAX) * step);
      const headX =
        team?.topology === "debate" && lanes.length > 0
          ? Math.round((xs[0] + xs[perLine - 1] + GRAPH_W.session) / 2 - GRAPH_W.orch / 2)
          : teamX;
      const top = y;
      putOrch(headX, top);
      // The head's own rows stand to its right, in the band of the head.
      const headBottom = Math.max(top + tall, subRows(orch, top, headX + GRAPH_W.orch + COLUMN_GAP) - 6 * u);
      let lineTop = headBottom + ROW_GAP * u;
      let bottom = headBottom;
      lanes.forEach((s, k) => {
        if (k > 0 && k % ROW_MAX === 0) lineTop = bottom + ROW_GAP * u;
        // Each line leaves the head from its own point, left to right as the cards stand.
        const slot = Math.min(DOWN_SLOTS - 1, Math.floor((k * DOWN_SLOTS) / lanes.length));
        bottom = Math.max(bottom, cardAt(s, orch, inTeam, xs[k], lineTop, true, slot));
      });
      y = bottom + GAP * u;
      return top + tall / 2;
    }
    if (layout === "ring") {
      // Every member on a ring, the head at the top, each with its rows under its card.
      const members = [orch, ...lanes];
      const rowsH = (s: LensSession) => {
        const n = rowCount(s);
        return n > 0 ? 6 + n * (GRAPH_H.sub + 6) : 0;
      };
      const boxH = Math.max(...members.map((s) => (s.id === orch.id ? GRAPH_H.orch : GRAPH_H.session) + rowsH(s)));
      const boxW = GRAPH_W.session;
      const spots = ringSpots(members.length, boxW + COLUMN_GAP, boxH + GAP * 2);
      const minX = Math.min(...spots.map((p) => p.x));
      const minY = Math.min(...spots.map((p) => p.y));
      const maxY = Math.max(...spots.map((p) => p.y));
      const top = y;
      const at = (i: number) => ({ x: teamX + spots[i].x - minX, y: top + (spots[i].y - minY) * u });
      putOrch(at(0).x, at(0).y);
      subRows(orch, at(0).y + tall + 6 * u, at(0).x);
      lanes.forEach((s, k) => cardAt(s, orch, inTeam, at(k + 1).x, at(k + 1).y, false));
      y = top + (maxY - minY + boxH + GAP) * u;
      return at(0).y + tall / 2;
    }
    // The column of AMR-7. Hierarchical: a nested frame around each sub-orchestrator and its lanes.
    const from = y;
    const laneKids: number[] = [];
    if (!oFolded) {
      const blocks = new Map((team && inFrame ? team.subTeams : []).map((st) => [st.head.id, st]));
      let block: { team: SubTeam; left: number; top: number; nodes: number; frames: number } | null = null;
      for (const s of lanes) {
        const sub = blocks.get(s.id);
        if (sub && !block) {
          block = { team: sub, left: sub.members.length, top: y, nodes: nodes.length, frames: frames.length };
          y += NEST_HEAD * u;
        }
        // In a frame, a lane that another member dispatched hangs from that member's line only.
        const viaPeer = inFrame && !s.dispatchers.includes(orch.id) && s.dispatchers.some((d) => inTeam.has(d));
        laneKids.push(card(s, viaPeer ? "" : oid, orch.id));
        if (block && --block.left === 0) {
          const box = boxSince(block.nodes, block.frames);
          const pad = (TEAM_PAD / 2) * u;
          const fade = frameFade(block.team.members);
          frames.push({
            id: block.team.id,
            x: box.x0 - pad,
            y: block.top,
            w: box.x1 - box.x0 + 2 * pad,
            h: box.y1 + pad - block.top,
            team: block.team,
            nested: true,
            head: null,
            ...(fade ? { fade } : {}),
          });
          y = Math.max(y, box.y1 + pad + GAP * u);
          block = null;
        }
      }
    }
    const top = centred(laneKids, from, tall);
    putOrch(X.orch, top);
    y = Math.max(y, top + tall + GAP * u);
    // The orchestrator's own sub-agents come after its lanes, in the sub-agent column.
    const bottom = subRows(orch, y);
    if (bottom > y) y = bottom + (GAP - 6) * u;
    if (oFolded) for (const s of lanes) rep.set(s.id, oid);
    return top + tall / 2;
  };

  const centers: number[] = [];
  for (const p of rootFolded ? [] : tree.people) {
    const pFolded = folded(p.id);
    const blockTop = y;
    const kids: number[] = [];
    if (!pFolded) {
      for (const b of branchesOf(tree, p)) {
        const mFolded = b.id !== null && folded(b.id);
        const mTop = y;
        const mKids: number[] = [];
        // AMR-20: with no machine node, the orchestrators and the lone lanes hang from the person.
        const holder = b.id ?? p.id;
        if (!mFolded) {
          for (const unit of b.units) {
            // AMR-8: a team draws inside one frame. The fold of its orchestrator rolls it up.
            const team = unitTeam(unit);
            if (unit.kind === "lane") {
              const lane = unit.session;
              mKids.push(team ? framed(team, null, () => card(lane, holder, null)) : card(lane, holder, null));
              continue;
            }
            const oid = sessionNodeId(unit.orch.id);
            // AMR-20d: a team that spans machines draws no frame (`unitFramed`). Its lines and chips stay.
            if (!team || folded(oid) || !unitFramed(unit)) {
              mKids.push(placeGroup(unit.orch, unit.lanes, holder, team, false, unit.apart?.length ?? 0));
              continue;
            }
            const lead = unit.lanes.length > 0 ? oid : null;
            mKids.push(framed(team, lead, () => placeGroup(unit.orch, team.lanes, holder, team, true)));
          }
        }
        const m = b.machine;
        if (b.id === null || m === null) {
          kids.push(...mKids);
          continue;
        }
        // LIMIT-1c: the node also holds the lanes that run elsewhere under its
        // orchestrator, so only the sessions on its own host give its limits.
        const limits = options.limitsOf?.(m.sessions.filter((s) => hostLabelMatches(s.host, m.place.host))) ?? [];
        // AMR-20d: a machine node is tall enough for a name on two lines, so it reads whole at Fit.
        // LIMIT-1c: a limit adds a badge and an account, so the card grows.
        const down = options.downOf?.(p.person, m.place.host) ?? null;
        const mH = GRAPH_H.machine + machineLimitsHeight(limits) + (down ? MACHINE_DOWN_H : 0);
        const tall = mH * u;
        const top = centred(mKids, mTop, tall);
        const fade = miss(m.id, false);
        put(
          {
            id: m.id,
            kind: "machine",
            person: p.person,
            machineKey: m.key,
            place: m.place,
            label: machineLabel(m),
            sessions: m.sessions,
            folded: mFolded,
            canFold: true,
            ...(limits.length > 0 ? { limits } : {}),
            ...(down ? { down } : {}),
            ...(fade ? { fade } : {}),
          },
          TREE_X_BY_MACHINE.machine,
          GRAPH_W.machine,
          mH,
          top,
        );
        link(p.id, m.id, "tree");
        kids.push(top + tall / 2);
        y = Math.max(y, top + tall + GAP * u);
        if (mFolded) for (const s of m.sessions) rep.set(s.id, m.id);
      }
    }
    const h = (pFolded ? GRAPH_H.card : GRAPH_H.person) * u;
    const top = centred(kids, blockTop, h);
    const fade = miss(p.id, false);
    put(
      {
        id: p.id,
        kind: "person",
        person: p.person,
        sessions: p.sessions,
        folded: pFolded,
        canFold: true,
        ...machineCount(p.sessions),
        ...(fade ? { fade } : {}),
      },
      X.person,
      GRAPH_W.person,
      pFolded ? GRAPH_H.card : GRAPH_H.person,
      top,
    );
    link(ROOT_ID, p.id, "tree");
    centers.push(top + h / 2);
    y = Math.max(y, top + h + GAP * u) + (PERSON_GAP - GAP) * u;
    for (const s of p.sessions) if (!rep.has(s.id)) rep.set(s.id, p.id);
  }

  // AMR-5b: a context card draws after the people, while a lane of it is in the tree.
  // AMR-20d: with the machine level, only while a lane of it draws its own card, as its line needs one.
  const cardIds = new Set(nodes.filter((n) => n.kind === "session" || n.kind === "orch").map((n) => n.id));
  const contexts = rootFolded
    ? []
    : model.contexts.filter((c) => c.lanes.some((id) => rep.has(id) && (!tree.byMachine || cardIds.has(rep.get(id)!))));
  const placed = new Set<string>();
  for (const c of contexts) {
    const id = contextNodeId(c.id);
    const h = GRAPH_H.context * u;
    nodes.push({ id, kind: "context", context: c, person: null, x: X.orch * u, y, w: GRAPH_W.orch * u, h });
    placed.add(c.id);
    link(ROOT_ID, id, "tree");
    centers.push(y + h / 2);
    y += h + GAP * u;
  }

  const tall = GRAPH_H.root * u;
  const middle = centers.length > 0 ? (centers[0] + centers[centers.length - 1]) / 2 : tall / 2;
  nodes.push({
    id: ROOT_ID,
    kind: "root",
    person: options.person,
    sessions: [...inScope],
    folded: rootFolded,
    canFold: true,
    x: X.root,
    y: Math.max(Math.min(middle - tall / 2, ROOT_LOWEST * u), 0),
    w: GRAPH_W.root * u,
    h: tall,
  });
  if (rootFolded) for (const s of tree.sessions) rep.set(s.id, ROOT_ID);

  // The dispatch lines, between whatever stands for each end. Two ends that one
  // folded node stands for say nothing.
  // AMR-20d: with the machine level, a dispatch line joins two DRAWN agent cards
  // only. A folded machine, person or root draws no line for the agents it hides,
  // so no line reads as a machine that dispatches a machine, and none passes a card.
  const kindOf = new Map(nodes.map((n) => [n.id, n.kind]));
  const agentEnd = (id: string | undefined): id is string =>
    id !== undefined && (!tree.byMachine || kindOf.get(id) === "session" || kindOf.get(id) === "orch");
  for (const s of tree.sessions) {
    const to = rep.get(s.id);
    if (!agentEnd(to)) continue;
    for (const d of s.dispatchers) {
      const from = rep.get(d);
      if (!agentEnd(from)) continue;
      // AMR-8: a line between two cards says its SW-115 kind.
      if (from && from !== to) link(from, to, "dispatch", own.has(s.id) && own.has(d) ? { line: lineOf(d, s.id) } : {});
    }
  }
  for (const c of contexts) {
    for (const lane of c.lanes) {
      const to = rep.get(lane);
      if (agentEnd(to)) link(contextNodeId(c.id), to, "dispatch");
    }
  }

  const reach = new Set(rep.keys());
  graph.reach = reach;
  // AMR-8: a row or a ring can stand wider than the sub-agent column. The rail
  // then stands right of it, with the room of the trunk nodes.
  const right = Math.max(0, ...nodes.map((n) => n.x + n.w), ...frames.map((f) => f.x + f.w)) / u;
  const railX = Math.max(X.rail, Math.ceil(right + GRAPH_W.trunk + TRUNK_GAP + COLUMN_GAP));
  if (options.rail) placeRail(graph, model, options.rail, { u, rep, own, placed, reach, x: railX, batonFrom: lastSub });
  if (path) graph.matches = [...path.matches].filter((id) => own.has(id)).map(sessionNodeId);
  const byId = new Map(nodes.map((n) => [n.id, n]));
  for (const edge of edges) edge.side = byId.get(edge.to)!.x <= byId.get(edge.from)!.x;
  routeCards(graph, u);
  // Cost: the second try and `runsNear` make layout 2x to 3.5x slower than the parent on very large open maps.
  // bigFleet(500,2): 356 to 1247 ms with the machine level off, 1540 to 3155 ms with it on. 250 agents: 111 to 473 ms.
  // 60 to 120 agents stay under 240 ms. The layout runs in a useMemo keyed on the options, including `find`.
  // AMR-24: lines of a row or a ring that loop left take the gap left of the orchestrator. When two of them still share a lane, the map tries again with that gap wide.
  if (!wide && !tree.byMachine) {
    const faults = laneFaults(graph, u);
    if (faults > 0) {
      const again = placeWhole(model, options, input, inScope, true);
      if (laneFaults(again, u) < faults) return again;
    }
  }
  placeLabels(graph, u);
  return graph;
}

type Box = { x: number; y: number; w: number; h: number };
const hits = (a: Box, b: Box): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** AMR-12: the key of the kind of a line. Lines of one kind into one card share one label. */
const kindKey = (edge: GraphEdge): string => lineLabel(edge.line) ?? `:${edge.kind}`;

/** AMR-24: the dispatch lines of a graph that run closer than a lane to a run of another line. */
function laneFaults(graph: Graph, u: number): number {
  const group = (e: GraphEdge) => e.route?.fan ?? (e.kind === "tree" ? `tree:${e.from}` : e.id);
  const routed = graph.edges.filter((e) => e.route);
  const runs = routed.flatMap((e) => routeRuns(e.route!.points, group(e)));
  return routed.filter((e) => e.kind === "dispatch" && closeRuns(e.route!.points, runs, group(e), LANE * u) > 0).length;
}

/**
 * AMR-12. On the whole map, the route of each line between two agent cards
 * (`agentLines.ts`): the lines inside a team frame, and the lines between
 * teams. The sides come from where the target stands.
 *
 * Each side of a card has ONE list of slots, for the lines that leave and the
 * lines that enter it, from 20 to 80 %, in the order of the card at the other
 * end. So a line never leaves from the point where a head ends. When the
 * slots would put two heads on top of each other, the lines of one kind into
 * that side join just before the card, and enter as one line with one head.
 *
 * The lines route one by one, the short ones first. A run keeps `LANE` from
 * the runs of the lines before it, and `CLEAR` from each card it does not
 * join. A line in one column with no clear route goes left edge to left
 * edge, through the gap. AMR-25: two or more dispatch lines of one kind that
 * run right from one card share one exit point, below the middle of its side,
 * and one trunk, with a level branch to each agent. AMR-26: the tree lines
 * that leave one card on one side also start at ONE point, the middle of that
 * side. Two or more that run right share one trunk in the same way. A line to
 * the rail keeps the line of React Flow.
 */
/** AMR-25: the exit points of the trunks of a card, as parts of its height: below the tree handle. */
const FAN_FROM = 0.6;
const FAN_TO = 0.94;
/** AMR-25: the most places that one trunk tries. */
const FAN_TRIES = 40;
/** AMR-12: a map with at most this many routed lines tries the order of the routes again. */
const RETRY_LINES = 120;

function routeCards(graph: Graph, u: number): void {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const isCard = (n: GraphNode | undefined): n is GraphNode => n !== undefined && (n.kind === "session" || n.kind === "orch");
  // The boxes a route keeps out of: every node, and the head band of each frame.
  const blocks: Block[] = [
    ...graph.nodes.map((n) => ({ x: n.x, y: n.y, w: n.w, h: n.h, weight: 10, card: n.kind === "session" || n.kind === "orch" })),
    ...(graph.frames ?? []).map((f) => ({ x: f.x, y: f.y, w: f.w, h: (f.nested ? NEST_HEAD : TEAM_HEAD) * u, weight: 1 })),
  ];
  const margin = 3 * ROUTE.offset * u;
  const nearBox = (a: Box, b: Box): Box => {
    const x0 = Math.min(a.x, b.x) - margin;
    const y0 = Math.min(a.y, b.y) - margin;
    return { x: x0, y: y0, w: Math.max(a.x + a.w, b.x + b.w) + margin - x0, h: Math.max(a.y + a.h, b.y + b.h) + margin - y0 };
  };
  const nearBlocks = (a: Box, b: Box) => {
    const n = nearBox(a, b);
    return blocks.filter((k) => k.x < n.x + n.w && k.x + k.w > n.x && k.y < n.y + n.h && k.y + k.h > n.y);
  };
  /**
   * AMR-20d: the blocks near a route. A route can leave the box of its two
   * cards (a loop runs left of them), so it must see the cards out there too.
   */
  const routeBlocks = (a: Box, b: Box, points: readonly Pt[]) => {
    const xs = points.map((p) => p.x);
    const ys = points.map((p) => p.y);
    const x0 = Math.min(...xs);
    const y0 = Math.min(...ys);
    return nearBlocks(a, { x: x0, y: y0, w: Math.max(...xs) - x0, h: Math.max(...ys) - y0 });
  };
  type Line = { edge: GraphEdge; s: GraphNode; t: GraphNode; from: Side; to: Side; start: Pt; end: Pt; joined: boolean; looped: boolean; bus: string; fan: string; dot?: Pt };
  const lines: Line[] = [];
  for (const edge of graph.edges) {
    const s = byId.get(edge.from);
    const t = byId.get(edge.to);
    // AMR-23: ONE routing for every line of the map. A tree line, a dispatch
    // line, a baton and a trunk line all route, whatever node stands at each end.
    if (!s || !t) continue;
    const zero = { x: 0, y: 0 };
    lines.push({ edge, s, t, from: "right", to: "left", start: zero, end: zero, joined: false, looped: false, bus: "", fan: "" });
  }
  if (lines.length === 0) return;
  /** AMR-25: true when a straight run of END_RUN into the middle of this side goes through nothing. */
  const clearBeside = (n: GraphNode, side: Side) => {
    const end = sidePoint(n, side, 0.5);
    const run = END_RUN + 1;
    const out = { left: { x: end.x - run, y: end.y }, right: { x: end.x + run, y: end.y }, top: { x: end.x, y: end.y - run }, bottom: { x: end.x, y: end.y + run } }[side];
    return routeHits([out, end], blocks.filter((k) => k.x !== n.x || k.y !== n.y)) === 0;
  };
  const solve = () => {
    for (const l of lines) {
      if (l.looped) ({ from: l.from, to: l.to } = { from: "left", to: "left" });
      else if (l.edge.down) ({ from: l.from, to: l.to } = { from: "bottom", to: "top" });
      else ({ from: l.from, to: l.to } = sidesOf(bearingOf(l.s, l.t)));
      l.joined = false;
      l.bus = "";
      l.dot = undefined;
      // AMR-25: the dispatch lines of one card and kind share one exit and one trunk, in every layout.
      // AMR-26: so do the tree lines of one card that leave its right side.
      l.fan =
        l.edge.kind === "dispatch"
          ? `fan:${l.edge.from}|${kindKey(l.edge)}${l.edge.waits ? `|${l.edge.tone}` : ""}`
          : l.edge.kind === "tree" && l.from === "right"
            ? `tree:${l.edge.from}`
            : "";
    }
    // A lone line keeps its own port and route.
    const members = new Map<string, number>();
    for (const l of lines) if (l.fan) members.set(l.fan, (members.get(l.fan) ?? 0) + 1);
    for (const l of lines) {
      if (l.fan && members.get(l.fan)! < 2) l.fan = "";
      // AMR-23: a tree line keeps its entry on the left side.
      if (!l.fan || l.edge.kind === "tree") continue;
      // The trunk leaves the right side. A branch enters the side of its bearing,
      // when no node and no frame head stands in the way there. Else the next side.
      l.to = (["left", sidesOf(bearingOf(l.s, l.t)).to, "top", "bottom", "right"] as Side[]).find((side) => clearBeside(l.t, side)) ?? "left";
      l.from = "right";
      l.looped = false;
    }
    // ONE list of slots for each side of each card: the lines that leave it and the lines that enter it.
    type Pin = { line: Line; out: boolean; other: GraphNode };
    const pins = new Map<string, { card: GraphNode; side: Side; list: Pin[] }>();
    const pin = (card: GraphNode, side: Side, p: Pin) => {
      const key = `${card.id}|${side}`;
      const at = pins.get(key) ?? { card, side, list: [] };
      at.list.push(p);
      pins.set(key, at);
    };
    for (const l of lines) {
      if (!l.fan) pin(l.s, l.from, { line: l, out: true, other: l.t });
      pin(l.t, l.to, { line: l, out: false, other: l.s });
    }
    // AMR-26: the tree trunk of a card leaves its right side at the middle, the tree handle.
    const treeExits = new Set<string>();
    for (const l of lines) {
      if (!l.fan || l.edge.kind !== "tree") continue;
      l.start = sidePoint(l.s, "right", 0.5);
      treeExits.add(l.s.id);
    }
    // AMR-25: one exit point for each dispatch trunk, on the right side below the middle.
    const exits = new Map<string, string[]>();
    for (const l of lines) {
      if (!l.fan || l.edge.kind === "tree") continue;
      const list = exits.get(l.s.id) ?? [];
      if (!list.includes(l.fan)) exits.set(l.s.id, [...list, l.fan]);
    }
    for (const [id, fans] of exits) {
      const card = byId.get(id)!;
      fans.sort();
      // The stubs of two kinds stand a lane apart.
      const step = Math.min(0.14, (FAN_TO - FAN_FROM) / Math.max(1, fans.length - 1));
      for (const l of lines) if (l.fan && l.edge.kind !== "tree" && l.s === card) l.start = sidePoint(card, "right", FAN_FROM + fans.indexOf(l.fan) * step);
    }
    for (const { card, side, list } of pins.values()) {
      const across = side === "left" || side === "right";
      const along = across ? card.h : card.w;
      const order = (p: Pin) => (across ? p.other.y + p.other.h / 2 : p.other.x + p.other.w / 2);
      list.sort((a, b) => order(a) - order(b) || Number(a.out) - Number(b.out) || a.line.edge.id.localeCompare(b.line.edge.id));
      const mean = (g: Pin[]) => g.reduce((sum, p) => sum + order(p), 0) / g.length;
      // AMR-26: the tree lines that leave this side start at one point, so they take one slot.
      const treeOut = (p: Pin) => p.out && p.line.edge.kind === "tree";
      const trees = list.filter(treeOut);
      const others = list.filter((p) => !treeOut(p));
      let slots: Pin[][] = others.map((p) => [p]);
      if (trees.length > 0) slots = [...slots, trees].sort((a, b) => mean(a) - mean(b));
      if (!endsFit(slots.length, along)) {
        // The lines of one kind into this side join, and share one slot.
        const byKind = new Map<string, Pin[]>();
        slots = trees.length > 0 ? [trees] : [];
        for (const p of others) {
          if (p.out) {
            slots.push([p]);
            continue;
          }
          const key = kindKey(p.line.edge);
          const group = byKind.get(key);
          if (group) group.push(p);
          else {
            const fresh = [p];
            byKind.set(key, fresh);
            slots.push(fresh);
          }
        }
        slots.sort((a, b) => mean(a) - mean(b));
      }
      // AMR-24: a side holds at most one slot for each 3px, so no two stubs lie closer than that. The lines that
      // leave beyond that share a slot with their neighbour, and leave as one bus.
      // Known limit: bus siblings lie on top of each other for most of their route.
      // They part only about 90px before the heads, because `groupOf` returns `l.bus`,
      // and `routeLevel` skips the runs of its own group. A bus can mix two kinds of line.
      // This holds past about 29 out-lines from one card side.
      const cap = Math.max(1, Math.floor((0.9 * along) / 3));
      if (slots.length > cap) {
        const outs = slots.filter((g) => g.every((p) => p.out && !treeOut(p)));
        const rest = slots.filter((g) => !outs.includes(g));
        const room = Math.max(1, cap - rest.length);
        if (outs.length > room) {
          const per = Math.ceil(outs.length / room);
          const merged: Pin[][] = [];
          for (let i = 0; i < outs.length; i += per) merged.push(outs.slice(i, i + per).flat());
          slots = [...rest, ...merged];
          slots.sort((a, b) => mean(a) - mean(b));
        }
      }
      // AMR-26: on a right side with tree lines, the tree exit keeps the middle. A dispatch line leaves below
      // it. When a dispatch trunk holds the lower part, each other line leaves above the middle.
      // AMR-25: on a side with a dispatch trunk and no tree line, the other lines stay above the exit points,
      // so no level branch of the trunk lies on their stubs.
      const treeSlot = slots.find((g) => g.every(treeOut));
      let fractions: number[];
      if (side === "right" && (treeSlot || treeExits.has(card.id))) {
        const rest = slots.filter((g) => g !== treeSlot);
        const lower = exits.has(card.id)
          ? []
          : rest.filter((g) => g.some((p) => p.out && p.line.edge.kind === "dispatch") || mean(g) >= card.y + card.h / 2);
        const upper = rest.filter((g) => !lower.includes(g));
        const spread = (g: Pin[], group: Pin[][], from: number, to: number) =>
          group.length === 1 ? (from + to) / 2 : from + (group.indexOf(g) * (to - from)) / (group.length - 1);
        fractions = slots.map((g) => (g === treeSlot ? 0.5 : lower.includes(g) ? spread(g, lower, 0.64, 0.84) : spread(g, upper, 0.2, 0.4)));
      } else if (side === "right" && exits.has(card.id)) {
        fractions = slots.map((_, i) => (slots.length === 1 ? 0.3 : 0.15 + (i * 0.35) / (slots.length - 1)));
      } else fractions = spreadFractions(slots.length, along);
      slots.forEach((slot, i) => {
        const at = sidePoint(card, side, fractions[i]);
        for (const p of slot) {
          if (p.out) {
            p.line.start = at;
            if (slot.length > 1 && slot.every((q) => q.out)) p.line.bus = `bus:${card.id}|${side}|${i}`;
          } else {
            p.line.end = at;
            p.line.joined = slot.length > 1;
          }
        }
      });
    }
    // AMR-24: the nudge also moves some clean small maps by 4px (chains, swarms, hierarchies, with the machine
    // level off). It is not a pure no-op on a map with no fault.
    // Two ends on the left or right side of two cards can stand less than 3px apart in y, when the
    // cards stand level. Their last runs then lie side by side with no route to part them. Move one end by 4px.
    {
      type Port = { card: GraphNode; side: Side; at: Pt; ends: Array<{ line: Line; start: boolean }> };
      const ports: Port[] = [];
      for (const l of lines) {
        for (const start of [true, false]) {
          const card = start ? l.s : l.t;
          const side = start ? l.from : l.to;
          if ((side !== "left" && side !== "right") || (start && l.fan)) continue;
          const at = start ? l.start : l.end;
          const port = ports.find((q) => q.card === card && q.side === side && Math.abs(q.at.y - at.y) < 0.01);
          if (port) port.ends.push({ line: l, start });
          else ports.push({ card, side, at, ends: [{ line: l, start }] });
        }
      }
      const same = (a: Port, b: Port) => {
        const ga = a.ends.map((e) => (e.line.edge.kind === "tree" ? `tree:${e.line.edge.from}` : e.line.edge.id));
        return b.ends.some((e) => ga.includes(e.line.edge.kind === "tree" ? `tree:${e.line.edge.from}` : e.line.edge.id));
      };
      for (const a of ports) {
        for (const b of ports) {
          if (a === b || a.card === b.card || Math.abs(a.at.y - b.at.y) >= 3 || same(a, b)) continue;
          // Only when their lines could run side by side: the x-spans of the two lines overlap. A port with nothing near keeps its y.
          const span = (port: Port) =>
            port.ends.map((e) => {
              const x0 = Math.min(e.line.start.x, e.line.end.x);
              const x1 = Math.max(e.line.start.x, e.line.end.x);
              return e.line.from === "left" && e.line.to === "left" ? [x0 - 120, x1] : [x0, x1];
            });
          const near = span(a).some(([a0, a1]) => span(b).some(([b0, b1]) => Math.min(a1, b1) - Math.max(a0, b0) > 8));
          if (!near) continue;
          if (a.at.y > b.at.y || (a.at.y === b.at.y && a.card.id > b.card.id)) continue;
          // AMR-23: a lone end on its card side stays on the middle of that side, so it never moves.
          if (ports.every((q) => q === a || q.card !== a.card || q.side !== a.side)) continue;
          // `a` is the upper one: it moves up by 4, if its card side keeps 12px from its other ends and stays on the card.
          const y = a.at.y - 4;
          const room = ports.every((q) => q === a || q.card !== a.card || q.side !== a.side || Math.abs(q.at.y - y) >= 12);
          if (!room || y < a.card.y + 0.1 * a.card.h) continue;
          a.at = { ...a.at, y };
          for (const e of a.ends) (e.start ? (e.line.start = a.at) : (e.line.end = a.at));
        }
      }
    }
    // The short lines route first, and each keeps a lane from the lines before it.
    const first = [...lines].sort(
      (a, b) =>
        Math.abs(a.start.x - a.end.x) + Math.abs(a.start.y - a.end.y) - (Math.abs(b.start.x - b.end.x) + Math.abs(b.start.y - b.end.y)) ||
        a.edge.id.localeCompare(b.edge.id),
    );
    // Then up to 3 more tries: the lines with a fault go first. The try with the fewest faults wins.
    let order = first;
    let best: { faults: number; routes: Map<Line, NonNullable<GraphEdge["route"]>>; looped: Set<Line> } | null = null;
    // A large map routes once: the tries cost more than they gain there.
    const tries = lines.length <= RETRY_LINES ? 4 : 1;
    for (let attempt = 0; attempt < tries; attempt++) {
      const { faults, bad } = routeAll(order);
      if (!best || faults < best.faults) {
        best = { faults, routes: new Map(lines.map((l) => [l, l.edge.route!])), looped: new Set(lines.filter((l) => l.looped)) };
      }
      if (faults === 0 || bad.length === 0) break;
      order = [...bad, ...order.filter((l) => !bad.includes(l))];
    }
    for (const l of lines) l.edge.route = best!.routes.get(l);
    const changed = lines.some((l) => best!.looped.has(l) && !wasLooped.has(l));
    for (const l of lines) l.looped = best!.looped.has(l);
    return changed;
  };
  /**
   * AMR-23: the tree lines that leave one node are ONE bus. They may share the
   * run beside the node, so a person with many lanes never bundles its lines.
   */
  const groupOf = (l: Line) => (l.fan ? l.fan : l.joined ? `join:${l.end.x},${l.end.y}` : l.bus ? l.bus : l.edge.kind === "tree" ? `tree:${l.edge.from}` : l.edge.id);
  /** The faults of one line: a card it crosses, a run beside another line, a card closer than CLEAR. */
  /** The runs that stand near the two cards of a line. A run far away cannot lie beside it. */
  const runsNear = (l: Line, runs: readonly Run[]) => {
    const box = nearBox(l.s, l.t);
    // AMR-24: a line that does not run right to left can run its channel far from its two cards: a loop in the
    // gap at the left, a line under a card out at the side. It must see the runs out there, or two lines take one lane.
    const far = !(l.from === "right" && l.to === "left");
    const near = far ? { x: -1e6, y: -1e6, w: 2e6, h: 2e6 } : box;
    return runs.filter((r) => Math.max(r.a.x, r.b.x) >= near.x && Math.min(r.a.x, r.b.x) <= near.x + near.w && Math.max(r.a.y, r.b.y) >= near.y && Math.min(r.a.y, r.b.y) <= near.y + near.h);
  };
  const faultsOf = (l: Line, runs: readonly Run[]) => {
    const points = l.edge.route!.points;
    const cards = routeBlocks(l.s, l.t, [...points, { x: l.t.x, y: l.t.y }, { x: l.t.x + l.t.w, y: l.t.y + l.t.h }])
      .filter((k) => k.card && !(k.x === l.s.x && k.y === l.s.y) && !(k.x === l.t.x && k.y === l.t.y))
      .map((k, i) => ({ ...k, id: String(i) }));
    return closeRuns(points, runs, groupOf(l), LANE * u) + nearBoxes(points, cards, CLEAR * u).length;
  };
  /**
   * AMR-25: the trunks route first, so each other line keeps a lane from them.
   * One trunk takes the free x near its dispatcher. Two trunks never take one
   * lane. A branch runs level to its target when that is clear. Else
   * `branchRoute` finds its way from the trunk, in a row, a ring or a loop.
   */
  /** The trunks read no other line, so the same ends give the same routes again. */
  const trunkMemo = new Map<string, Array<{ route: NonNullable<GraphEdge["route"]>; runs: Run[] }>>();
  const isTree = (list: readonly Line[]) => list[0].edge.kind === "tree";
  type Fan = [string, Line[]];
  /**
   * AMR-26: the orders in which the trunks take their lanes. `byColumn`: from
   * left to right, and a dispatch trunk before a tree trunk of one column.
   * `cardsFirst`: the tree trunks of the root and the people, then the dispatch
   * trunks, then the other tree trunks. No one order gives the fewest crossings
   * on every map, so `routeFans` tries both.
   */
  const rank = ([, list]: Fan) => (!isTree(list) ? 1 : list[0].s.kind === "root" || list[0].s.kind === "person" ? 0 : 2);
  const byColumn = (a: Fan, b: Fan) => a[1][0].start.x - b[1][0].start.x || Number(isTree(a[1])) - Number(isTree(b[1])) || a[0].localeCompare(b[0]);
  const cardsFirst = (a: Fan, b: Fan) => rank(a) - rank(b) || byColumn(a, b);
  const routeFans = (runs: Run[]) => {
    const members = lines.filter((l) => l.fan);
    const memoKey = members.map((l) => `${l.fan}:${l.start.x},${l.start.y},${l.end.x},${l.end.y},${l.to},${l.joined}`).join(";");
    const done = trunkMemo.get(memoKey);
    if (done) {
      members.forEach((l, i) => {
        l.edge.route = done[i].route;
        l.dot = done[i].route.dot;
        runs.push(...done[i].runs);
      });
      return;
    }
    const fans = new Map<string, Line[]>();
    for (const l of members) fans.set(l.fan, [...(fans.get(l.fan) ?? []), l]);
    const snapshot = () => members.map((l) => ({ route: l.edge.route!, runs: routeRuns(l.edge.route!.points, l.fan) }));
    routeTrunks(fans, byColumn, runs);
    let best = snapshot();
    // AMR-26: a map with trunks of both kinds tries the other order too, and keeps the one with fewer crossings.
    const both = members.some((l) => l.edge.kind === "tree") && members.some((l) => l.edge.kind !== "tree");
    if (both && members.length <= 2 * RETRY_LINES) {
      const crossed = crossingCount(best.flatMap((r) => r.runs));
      routeTrunks(fans, cardsFirst, []);
      const other = snapshot();
      if (crossingCount(other.flatMap((r) => r.runs)) < crossed) best = other;
      members.forEach((l, i) => {
        l.edge.route = best[i].route;
        l.dot = best[i].route.dot;
      });
      runs.length = 0;
      runs.push(...best.flatMap((r) => r.runs));
    }
    trunkMemo.set(memoKey, best);
  };
  /** Routes every trunk and its branches, the trunks in the order of `before`. It adds their runs to `runs`. */
  const routeTrunks = (fans: ReadonlyMap<string, Line[]>, before: (a: Fan, b: Fan) => number, runs: Run[]) => {
    for (const list of fans.values()) for (const l of list) l.edge.route = undefined;
    const taken: Array<{ x: number; lo: number; hi: number; tree: boolean }> = [];
    const clear = CLEAR * u;
    const lane = LANE * u;
    const o = ROUTE.offset * u;
    // The head of a frame is as solid as a node: no trunk and no branch goes through it.
    const solid: readonly Block[] = blocks;
    const cards = blocks.filter((k) => k.card).map((k, i) => ({ ...k, id: String(i) }));
    const same = (a: Box, b: Box) => a.x === b.x && a.y === b.y;
    const shape = (l: Line, x: number): Pt[] => cleanPoints([l.start, { x, y: l.start.y }, { x, y: l.end.y }, l.end]);
    /** A level branch: the target lies right of the trunk, with room for the head. */
    const level = (l: Line, x: number) => l.to === "left" && l.end.x - x >= END_RUN - 0.01;
    const others = (l: Line, k: Box) => !same(k, l.s) && !same(k, l.t);
    /** True when a level branch is clear of every node and card. */
    const open = (l: Line, points: readonly Pt[]) => {
      const xs = points.map((p) => p.x);
      const ys = points.map((p) => p.y);
      const box = { x: Math.min(...xs) - clear, y: Math.min(...ys) - clear, w: Math.max(...xs) - Math.min(...xs) + 2 * clear, h: Math.max(...ys) - Math.min(...ys) + 2 * clear };
      return (
        routeHits(points, solid.filter((k) => hits(k, box))) === 0 &&
        nearBoxes(points, cards.filter((k) => others(l, k) && hits(k, box)), clear).length === 0
      );
    };
    // Pass 1: each trunk takes its lane, and holds its stub and its whole height, before any branch routes.
    // So no branch of one trunk runs along another trunk, and no trunk takes a lane that a branch holds.
    type Plan = { key: string; list: Line[]; x: number; sy: number; span: { lo: number; hi: number }; held: Run[] };
    const plans: Plan[] = [];
    for (const [key, list] of [...fans].sort(before)) {
      const { x: sx, y: sy } = list[0].start;
      const tree = isTree(list);
      // The trunk stands between its card and the nearest target on its right.
      // AMR-26: a tree trunk stays left of every target, also in the narrow gap after the root.
      const ahead = list.filter((l) => l.to === "left" && l.end.x - sx >= (tree ? END_RUN : o)).map((l) => l.end.x - END_RUN);
      const nearest = ahead.length > 0 ? Math.min(...ahead) : sx + 3 * o;
      // AMR-27: the trunk stands 26 right of its card, so the turn of its stem has room to curve.
      // A narrow gap (the scoped map, a row, a ring) keeps the old stand of o/2, and never puts the trunk in a card.
      const first = tree ? Math.min(sx + TRUNK_OFF * u, Math.max(nearest, sx + 4)) : Math.max(sx + o / 2, Math.min(sx + TRUNK_OFF * u, nearest));
      // Two dispatch trunks never take one lane. A tree trunk shares an x only with a trunk that stands wholly
      // above or below it, so no two trunks run beside each other in one lane.
      const ends = [sy, ...list.map((l) => l.end.y)];
      const reach = { lo: Math.min(...ends), hi: Math.max(...ends) };
      const used = (x: number) =>
        taken.some((t) => Math.abs(t.x - x) < lane - 0.01 && ((!tree && !t.tree) || (reach.lo < t.hi + 2 * lane && reach.hi > t.lo - 2 * lane)));
      const xs: number[] = [];
      const step = Math.max(lane, (nearest - first) / FAN_TRIES);
      for (let x = first; x <= nearest + 0.01; x += step) xs.push(x);
      if (xs.length === 0) xs.push(first);
      let best = xs[0];
      let bestScore = Infinity;
      for (const x of xs) {
        let score = (x - sx) / 1000 + routeHits([list[0].start, { x, y: sy }], solid) * 100;
        if (used(x)) score += 1e4;
        for (const l of list) {
          if (score >= bestScore) break;
          if (!level(l, x)) continue;
          const points = shape(l, x);
          score += open(l, points) ? 0 : 100;
        }
        if (score < bestScore) {
          best = x;
          bestScore = score;
        }
      }
      // No free lane near: the next lane to the right.
      while (used(best)) best += lane;
      taken.push({ x: best, ...reach, tree });
      // The part of the trunk that goes through no box.
      const span = { lo: -1e9, hi: 1e9 };
      for (const k of solid) {
        if (best <= k.x - 0.5 || best >= k.x + k.w + 0.5) continue;
        if (k.y + k.h <= sy) span.lo = Math.max(span.lo, k.y + k.h + 1);
        else if (k.y >= sy) span.hi = Math.min(span.hi, k.y - 1);
      }
      const ys = [sy, ...list.map((l) => Math.min(span.hi, Math.max(span.lo, l.end.y)))];
      const held = [
        ...routeRuns([list[0].start, { x: best, y: sy }], key),
        ...routeRuns([{ x: best, y: Math.min(...ys) }, { x: best, y: Math.max(...ys) }], key),
      ];
      plans.push({ key, list, x: best, sy, span, held });
    }
    // Pass 2: the branches. A branch sees the routes of the trunks before it, and the held lanes of the trunks after it.
    plans.forEach(({ key, list, x: best, sy, span }, at) => {
      const later = plans.slice(at + 1).flatMap((q) => q.held);
      // The level branches first, near ones first. The others then keep off them.
      const order = [...list].sort((a, b) => Number(!level(a, best)) - Number(!level(b, best)) || Math.abs(a.end.y - sy) - Math.abs(b.end.y - sy));
      for (const l of order) {
        const foreign = [...runs.filter((r) => r.group !== key), ...later];
        let points: Pt[] | null = null;
        let leave = l.end.y;
        if (level(l, best) && l.end.y >= span.lo && l.end.y <= span.hi) {
          const direct = shape(l, best);
          if (open(l, direct) && closeRuns(direct, foreign, key, lane) === 0) points = direct;
        }
        if (!points) {
          const input = {
            trunk: { x: best, y: sy },
            span,
            end: l.end,
            side: l.to,
            endRun: l.joined ? ROUTE.radius * u : END_RUN,
            clear,
            lane,
            solid,
            cards: cards.filter((k) => others(l, k)),
            runs: foreign,
          };
          // A near search first. A way through a box asks for the wide one.
          let branch = branchRoute(input, 4 * o);
          if (!branch || routeHits(branch, solid) > 0) branch = branchRoute(input, 16 * o) ?? branch;
          if (branch) {
            leave = branch[0].y;
            points = cleanPoints([l.start, { x: best, y: sy }, ...branch]);
          } else points = shape(l, best);
        }
        l.dot = { x: best, y: leave };
        l.edge.route = { from: l.from, to: l.to, points, fan: key, dot: l.dot };
        runs.push(...routeRuns(points, key));
      }
    });
  };
  let wasLooped = new Set<Line>();
  const routeAll = (ordered: readonly Line[]): { faults: number; bad: Line[] } => {
    for (const l of lines) l.looped = wasLooped.has(l);
    const runs: Run[] = [];
    routeFans(runs);
    for (const l of ordered) {
      if (l.fan && l.edge.route) continue;
      let near = nearBlocks(l.s, l.t);
      const group = groupOf(l);
      // A target at the left: under the cards. A line of one column that loops keeps to the gap.
      const opts = { below: l.to === "left" && l.from === "left" && !l.looped, unit: u, runs: runsNear(l, runs), group, quick: lines.length > RETRY_LINES, strict: l.edge.kind === "dispatch" };
      // A joined line runs to a point just out of the card, then in, so the lines share one head.
      const out = ROUTE.offset * u;
      const e = l.end;
      const join: Pt = l.to === "left" ? { x: e.x - out, y: e.y } : l.to === "right" ? { x: e.x + out, y: e.y } : l.to === "top" ? { x: e.x, y: e.y - out } : { x: e.x, y: e.y + out };
      const ends = { source: l.s, target: l.t };
      const route = (blocksNear: readonly Block[]) =>
        l.joined
          ? [...routeLine({ at: l.start, side: l.from }, { at: join, side: l.to }, ends, blocksNear, { ...opts, endRun: ROUTE.radius * u }), e]
          : routeLine({ at: l.start, side: l.from }, { at: e, side: l.to }, ends, blocksNear, opts);
      let points = route(near);
      // AMR-20d: a route that runs out of the box of its two cards routes again, with the cards it passes.
      // AMR-23: the new route can run out again, beyond the cards it saw. It routes once more with every box of the map, unless it crosses none.
      for (let pass = 0; pass < 2; pass++) {
        const seen = pass === 0 ? [...new Set([...near, ...routeBlocks(l.s, l.t, points)])] : blocks;
        if (seen.length === near.length) break;
        if (pass === 1 && routeHits(points, blocks.filter((k) => k.weight >= 10)) === 0) break;
        near = seen;
        points = route(near);
      }
      // AMR-25: a dispatch line ON another line, or a line through a node or a frame head, asks the grid search
      // of the trunks for a way. It may turn as often as it needs, so it finds the way round that the few shapes
      // of routeLine miss. A tree line asks only when it goes through a box: a search for each tree line, on each
      // try, cost more than it gained.
      {
        const dispatch = l.edge.kind === "dispatch";
        const foreign = opts.runs.filter((r) => r.group !== group);
        const others = blocks.filter((k) => !(k.x === l.s.x && k.y === l.s.y) && !(k.x === l.t.x && k.y === l.t.y)).map((k) => ({ ...k, weight: 10 }));
        const solidOf = (p: readonly Pt[]) => routeHits(p, others);
        const badness = (p: readonly Pt[]) => solidOf(p) * 1000 + (dispatch ? closeRuns(p, foreign, group, 2) * 100 : 0);
        const was = badness(points);
        if (was > 0) {
          const input = {
            trunk: l.start,
            span: { lo: -1e9, hi: 1e9 },
            end: l.joined ? join : e,
            side: l.to,
            endRun: l.joined ? ROUTE.radius * u : END_RUN,
            clear: CLEAR * u,
            lane: LANE * u,
            solid: blocks,
            cards: blocks.filter((k) => k.card && !(k.x === l.s.x && k.y === l.s.y) && !(k.x === l.t.x && k.y === l.t.y)),
            runs: foreign,
            out: l.from,
          };
          const o = ROUTE.offset * u;
          let grid = branchRoute(input, 4 * o);
          if (!grid || badness(grid) > 0) grid = branchRoute(input, 16 * o) ?? grid;
          if (grid) {
            const next = cleanPoints(l.joined ? [...grid, e] : grid);
            if (badness(next) < was) points = next;
          }
        }
      }
      l.edge.route = { from: l.from, to: l.to, points, ...(l.fan ? { fan: l.fan } : {}) };
      runs.push(...routeRuns(points, group));
      // A line of one column that crosses a card goes through the gap at the left.
      const bearing = bearingOf(l.s, l.t);
      // AMR-24: and a line that crosses the head band of a team frame goes through the gap too.
      const crosses = routeHits(points, near) > 0;
      if (!l.looped && isCard(l.s) && (bearing === "below" || bearing === "above") && crosses) l.looped = true;
    }
    const all = lines.flatMap((l) => routeRuns(l.edge.route!.points, groupOf(l)));
    const bad = lines.filter((l) => faultsOf(l, runsNear(l, all).filter((r) => r.group !== groupOf(l))) > 0);
    // AMR-25: a line through a node is worse than any count of near faults. The try with the fewest such lines wins.
    const solidHits = lines.filter((l) => routeHits(l.edge.route!.points, nearBlocks(l.s, l.t).filter((k) => k.weight >= 10 && !(k.x === l.s.x && k.y === l.s.y) && !(k.x === l.t.x && k.y === l.t.y))) > 0).length;
    return { faults: bad.length + 1000 * solidHits, bad };
  };
  if (solve()) {
    wasLooped = new Set(lines.filter((l) => l.looped));
    solve();
  }
}

/**
 * AMR-8. The label of each line of a SW-115 kind, in a free spot near the card
 * at its end: above the card for a line from the head of a row, else in the gap
 * left of the card. Then above or under the card. A spot on any node or on
 * another label is not free. A line with no free spot draws no label.
 *
 * A labelled line between two cards of one column runs left edge to left edge
 * (`loop`), so it and its label stay in the gap, clear of the sub-agent rows.
 */
function placeLabels(graph: Graph, u: number): void {
  // The head of each frame holds its chip and its count: no label goes there.
  const taken: Box[] = (graph.frames ?? []).map((f) => ({ x: f.x, y: f.y, w: f.w, h: (f.nested ? NEST_HEAD : TEAM_HEAD) * u }));
  // AMR-12: no label covers the head of a routed line.
  for (const e of graph.edges) if (e.route) taken.push(headBox(e.route.points[e.route.points.length - 1], e.route.to));
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  // AMR-12: the routed lines of one kind into one side of one card draw ONE label, "reviews ×4".
  const groupOf = (e: GraphEdge) => `${e.to}|${e.route?.to}|${kindKey(e)}`;
  const members = new Map<string, GraphEdge[]>();
  for (const e of graph.edges) if (e.route && lineLabel(e.line)) members.set(groupOf(e), [...(members.get(groupOf(e)) ?? []), e]);
  // A label lies on no run of another line. The pad keeps it off the stroke.
  const pad = 2 * u;
  const legsOf = (e: GraphEdge): Box[] =>
    cleanRuns(e.route!.points).map(([a, b]) => ({ x: Math.min(a.x, b.x) - pad, y: Math.min(a.y, b.y) - pad, w: Math.abs(a.x - b.x) + 2 * pad, h: Math.abs(a.y - b.y) + 2 * pad }));
  const runBoxes = graph.edges.filter((e) => e.route).map((e) => ({ edge: e, boxes: legsOf(e) }));
  const done = new Set<string>();
  for (const edge of graph.edges) {
    const kind = lineLabel(edge.line);
    const from = byId.get(edge.from);
    const to = byId.get(edge.to);
    if (!kind || !from || !to) continue;
    const group = edge.route ? (members.get(groupOf(edge)) ?? [edge]) : [edge];
    if (edge.route) {
      if (done.has(groupOf(edge))) continue;
      done.add(groupOf(edge));
    } else if (edge.side && !edge.down && Math.abs(from.x - to.x) < 1) edge.loop = true;
    const n = group.length;
    const text = n > 1 ? `${kind} ×${n}` : kind;
    const w = labelWidth(text) * u;
    const h = LABEL_H * u;
    const gap = 6 * u;
    const at = (cx: number, cy: number): Box => ({ x: Math.round(cx - w / 2), y: Math.round(cy - h / 2), w, h });
    const above = at(to.x + to.w / 2, to.y - gap - h / 2);
    const left = at(to.x - gap - w / 2, to.y + to.h / 2);
    const under = at(to.x + to.w / 2, to.y + to.h + gap + h / 2);
    // AMR-24: then spots on the legs of its own route, nearest the head first, so a crowded gap still has a free spot.
    const onLegs = edge.route ? legSpots(edge.route.points, w, h) : [];
    const spots = edge.route ? [...groupSpots(group, w, h, u), left, above, under, ...onLegs] : edge.down ? [above, left, under] : [left, above, under];
    const own = new Set(group);
    // Only the runs of lines near the spots can lie under the label. AMR-25: a
    // spot can stand on any leg of a route, so the reach covers the whole route.
    const xs = [to.x, to.x + to.w, ...(edge.route?.points.map((p) => p.x) ?? [])];
    const ys = [to.y, to.y + to.h, ...(edge.route?.points.map((p) => p.y) ?? [])];
    const reach = { x: Math.min(...xs) - 300 * u, y: Math.min(...ys) - 300 * u, w: Math.max(...xs) - Math.min(...xs) + 600 * u, h: Math.max(...ys) - Math.min(...ys) + 600 * u };
    const nearRuns = edge.route ? runBoxes.filter((r) => !own.has(r.edge) && r.boxes.some((k) => hits(reach, k))) : [];
    const onRun = (b: Box) => nearRuns.some((r) => r.boxes.some((k) => hits(b, k)));
    // A spot on no run of another line first. Else a spot on such a run: a label drawn is better than none.
    const open = (b: Box) => !graph.nodes.some((n) => hits(b, n)) && !taken.some((t) => hits(b, t));
    const free = spots.find((b) => open(b) && !(edge.route && onRun(b))) ?? spots.find(open);
    if (!free) continue;
    taken.push(free);
    edge.label = { text, ...free };
  }
}

/**
 * AMR-24. The spots for a label on the legs of one route, the leg nearest the
 * head first: at the middle of the leg, then at a quarter and three quarters of it.
 * A leg that is shorter than the label gives no spot.
 */
function legSpots(points: readonly Pt[], w: number, h: number): Box[] {
  const out: Box[] = [];
  const legs = cleanRuns(points).reverse();
  for (const [a, b] of legs) {
    const level = Math.abs(a.y - b.y) < 0.01;
    const len = level ? Math.abs(a.x - b.x) : Math.abs(a.y - b.y);
    if (len < (level ? w : h) + 8) continue;
    for (const f of [0.5, 0.25, 0.75, 0.35, 0.65, 0.15, 0.85, 0.05, 0.95, 0.4, 0.6, 0.2, 0.8, 0.3, 0.7, 0.1, 0.9]) {
      const cx = a.x + (b.x - a.x) * f;
      const cy = a.y + (b.y - a.y) * f;
      out.push({ x: Math.round(cx - w / 2), y: Math.round(cy - h / 2), w, h });
      // Beside the leg, clear of its stroke: right or left of an upright leg, above or under a level one.
      if (level) out.push({ x: Math.round(cx - w / 2), y: Math.round(cy - h - 3), w, h }, { x: Math.round(cx - w / 2), y: Math.round(cy + 3), w, h });
      else out.push({ x: Math.round(cx + 4), y: Math.round(cy - h / 2), w, h }, { x: Math.round(cx - w - 4), y: Math.round(cy - h / 2), w, h });
    }
  }
  return out;
}

/** AMR-12: the legs of a route, as pairs of points. */
function cleanRuns(points: readonly Pt[]): Array<[Pt, Pt]> {
  return points.slice(1).map((b, i) => [points[i], b] as [Pt, Pt]);
}

/**
 * AMR-12. The spots of the one label of a group of lines of one kind into one
 * side of a card. Joined lines: just before the join, where the lines meet.
 * Lines with their own ends: on their runs just behind the heads, at the
 * middle of the band. One line: on its run just behind the head first, then
 * beside that run, clear of the head.
 */
function groupSpots(group: readonly GraphEdge[], w: number, h: number, u: number): Box[] {
  const route = group[0].route!;
  const ends = group.map((e) => e.route!.points[e.route!.points.length - 1]);
  const end = ends[0];
  const box = (x: number, y: number): Box => ({ x: Math.round(x), y: Math.round(y), w, h });
  const joined = group.length > 1 && ends.every((p) => Math.abs(p.x - end.x) < 0.01 && Math.abs(p.y - end.y) < 0.01);
  const side = route.to;
  if (joined) {
    // The join stands one offset out of the card. The label stands just before it.
    // Else it stands beside the one shared run, clear of the head.
    const out = ROUTE.offset * u + 2 * u;
    const clear = HEAD.across / 2 + 2 * u;
    const near = 2 * u;
    if (side === "left") return [box(end.x - out - w, end.y - h / 2), box(end.x - near - w, end.y - clear - h), box(end.x - near - w, end.y + clear)];
    if (side === "right") return [box(end.x + out, end.y - h / 2), box(end.x + near, end.y - clear - h), box(end.x + near, end.y + clear)];
    if (side === "top") return [box(end.x - w / 2, end.y - out - h), box(end.x + clear, end.y - near - h), box(end.x - clear - w, end.y - near - h)];
    return [box(end.x - w / 2, end.y + out), box(end.x + clear, end.y + near), box(end.x - clear - w, end.y + near)];
  }
  const back = HEAD.along + 2 * u;
  if (group.length > 1) {
    const mx = ends.reduce((sum, p) => sum + p.x, 0) / ends.length;
    const my = ends.reduce((sum, p) => sum + p.y, 0) / ends.length;
    if (side === "left") return [box(end.x - back - w, my - h / 2)];
    if (side === "right") return [box(end.x + back, my - h / 2)];
    if (side === "top") return [box(mx - w / 2, end.y - back - h)];
    return [box(mx - w / 2, end.y + back)];
  }
  const clear = HEAD.across / 2 + 2 * u;
  const gap = 6 * u;
  if (side === "left") return [box(end.x - back - w, end.y - h / 2), box(end.x - gap - w, end.y - clear - h), box(end.x - gap - w, end.y + clear)];
  if (side === "right") return [box(end.x + back, end.y - h / 2), box(end.x + gap, end.y - clear - h), box(end.x + gap, end.y + clear)];
  if (side === "top") return [box(end.x - w / 2, end.y - back - h), box(end.x + clear, end.y - gap - h), box(end.x - clear - w, end.y - gap - h)];
  return [box(end.x - w / 2, end.y + back), box(end.x + clear, end.y + gap), box(end.x - clear - w, end.y + gap)];
}

/**
 * AMR-9. The rail at its fixed rows, the People station under it, and one
 * baton line from each own card to its holder. A holder that draws no node
 * (another agent off the map, a sub-agent) draws no line.
 */
function placeRail(
  graph: Graph,
  model: LensModel,
  rail: RailInput,
  at: {
    u: number;
    rep: ReadonlyMap<string, string>;
    own: ReadonlySet<string>;
    placed: ReadonlySet<string>;
    reach: ReadonlySet<string>;
    /** The column of the rail: right of the sub-agent column of the map. */
    x: number;
    /**
     * AMR-7: on the whole map, the node that a baton to a station or a People
     * row starts from: the last sub-agent row of the card, when its rows draw.
     */
    batonFrom?: ReadonlyMap<string, string>;
  },
): void {
  const { nodes, edges } = graph;
  const { u } = at;
  const x = at.x * u;
  const w = GRAPH_W.station * u;
  rail.board.stations.forEach((row, i) => {
    const y = i * (GRAPH_H.station + GAP) * u;
    nodes.push({ id: stationNodeId(row.key), kind: "station", row, picked: rail.picked === row.key, x, y, w, h: GRAPH_H.station * u });
  });
  let y = STATION_ORDER.length * (GRAPH_H.station + GAP) * u + (PERSON_GAP - GAP) * u;
  const rowH = GRAPH_H.row * u;
  nodes.push({ id: PEOPLE_STATION_ID, kind: "people", count: rail.board.people.length, x, y, w, h: rowH });
  for (const row of rail.board.people) {
    y += rowH + GAP * u;
    nodes.push({ id: personRowId(row.person), kind: "personrow", row, x, y, w, h: rowH });
  }
  const has = new Set(nodes.map((n) => n.id));
  const seen = new Set(edges.map((e) => e.id));
  const line = (from: string, to: string, kind: "baton" | "trunk", tone: BatonTone) => {
    const id = `${from}>${to}`;
    if (from === to || seen.has(id) || !has.has(from) || !has.has(to)) return;
    seen.add(id);
    edges.push({ id, from, to, kind, side: false, tone });
  };
  const into = new Map<string, Array<{ from: string; tone: BatonTone }>>();
  for (const id of at.own) {
    const baton = rail.board.batons.get(id);
    if (!baton) continue;
    const card = sessionNodeId(id);
    const h = baton.holder;
    if (h.kind === "agent") {
      const from = card;
      // The same rule as the card words: `waitedAgent` over what this map draws.
      const session = model.byId.get(id);
      const end = session ? waitedAgent(session, at.reach) : null;
      const to = end?.sessionId ? at.rep.get(end.sessionId) : end?.contextId && at.placed.has(end.contextId) ? contextNodeId(end.contextId) : undefined;
      if (to) batonToAgent(graph, from, to, baton.tone, line);
      continue;
    }
    const target = h.kind === "station" ? stationNodeId(h.station) : h.kind === "person" ? personRowId(h.person) : null;
    if (!target || !has.has(target)) continue;
    // One baton for each card. It leaves from the right edge of its sub-agent column, when that draws.
    const from = at.batonFrom?.get(id) ?? card;
    into.set(target, [...(into.get(target) ?? []), { from, tone: baton.tone }]);
  }
  for (const [target, list] of into) {
    if (list.length === 1) {
      line(list[0].from, target, "baton", list[0].tone);
      continue;
    }
    const end = nodes.find((n) => n.id === target)!;
    const tone = list.map((l) => l.tone).reduce(worse);
    const id = trunkNodeId(target);
    const th = GRAPH_H.trunk * u;
    nodes.push({
      id,
      kind: "trunk",
      count: list.length,
      tone,
      target,
      x: x - (GRAPH_W.trunk + TRUNK_GAP) * u,
      y: end.y + end.h / 2 - th / 2,
      w: GRAPH_W.trunk * u,
      h: th,
    });
    has.add(id);
    for (const l of list) line(l.from, id, "baton", l.tone);
    line(id, target, "trunk", tone);
  }
}

/**
 * AMR-9. The baton of a card to another agent node. When a line already joins
 * that node to the card (the card's own dispatcher, or what stands for it), the
 * line takes the baton style and no second line draws. Any other agent node
 * gets its own baton line from the card. Fence: `agentBaton.test.ts`.
 */
export function batonToAgent(
  graph: Pick<Graph, "edges">,
  from: string,
  to: string,
  tone: BatonTone,
  line: (from: string, to: string, kind: "baton", tone: BatonTone) => void,
): void {
  const joined = graph.edges.find((e) => e.from === to && e.to === from && (e.kind === "dispatch" || e.kind === "tree"));
  if (joined) {
    joined.waits = true;
    joined.tone = tone;
    return;
  }
  line(from, to, "baton", tone);
}

/**
 * The chain that a hover lights: the node, everything above it and everything
 * under it or dispatched by it.
 */
export function relatedNodes(graph: Graph, id: string): Set<string> {
  const lit = new Set<string>([id]);
  const walk = (at: string, direction: "up" | "down") => {
    for (const edge of graph.edges) {
      const [near, far] = direction === "up" ? [edge.to, edge.from] : [edge.from, edge.to];
      if (near === at && !lit.has(far)) {
        lit.add(far);
        walk(far, direction);
      }
    }
  };
  walk(id, "up");
  walk(id, "down");
  return lit;
}
