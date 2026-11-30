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
import { type LineKind } from "./agentMap";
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
  crossedBoxes,
  curvePoints,
  endsFit,
  headBox,
  cleanPoints,
  nearBoxes,
  routeHits,
  routeLine,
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
  findPath,
  branchesOf,
  foldedOnMap,
  machineCount,
  machineLabel,
  subsNodeId,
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
      /** AMR-7: on the whole map, the named machines of the person, for the rollup of its folded card. */
      machines?: number;
      /** AMR-20: its groups of "Machine not named", which the rollup names in its tip only. */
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
   *
   * `trunk` (AMR-5c): the line is one branch of a dispatch trunk. The lines of
   * one `key` leave their source at one point and share one upright run at `x`.
   * `points` is the whole path of the branch. `draw` is the part that it draws
   * at rest, so the lines of a trunk never stack on the shared run.
   */
  route?: { from: Side; to: Side; points: Pt[]; trunk?: { key: string; x: number; draw?: Pt[] } };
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
  /**
   * AMR-5c: false lays out the whole map with no trunk, as it drew before
   * AMR-5c. The fence compares each map with this layout. Absent: true.
   */
  trunks?: boolean;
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
 */
export const TREE_X_BY_MACHINE = { root: 0, person: 166, machine: 388, orch: 612, session: 920, sub: 1216, rail: 1568 } as const;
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
export const GRAPH_H = {
  root: 96,
  person: 72,
  card: 130,
  orch: 96,
  context: 72,
  machine: 62,
  session: 82,
  row: 40,
  sub: 30,
  station: 48,
  trunk: 22,
} as const;
export const ROOT_ID = "root";
/** The space between the agents and the next column. */
export const COLUMN_GAP = 32;
/** How far below the top of what it holds a node may sit, so the first view holds it. */
const ROOT_LOWEST = 140;
const GAP = 10;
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
    if (foldedOnMap(options.whole.folds, findPath(tree, options.find, options.nameOf), ROOT_ID)) return new Set();
    const inTree = new Set(tree.sessions.map((s) => s.id));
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
  const subX = (sessionX + GRAPH_W.session + COLUMN_GAP) * u;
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
function placeWhole(model: LensModel, options: GraphOptions, input: WholeInput, inScope: readonly LensSession[]): Graph {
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
  const X = treeColumns(tree.byMachine);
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
  const fadeOf = (s: LensSession) => miss(sessionNodeId(s.id), path?.matches.has(s.id) ?? false) ?? (isActive(s) ? undefined : "quiet");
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
  const placeGroup = (orch: LensSession, lanes: readonly LensSession[], holder: string, team: Team | null, inFrame: boolean): number => {
    const oid = sessionNodeId(orch.id);
    const oFolded = folded(oid);
    const tall = GRAPH_H.orch * u;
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
          ...(fade ? { fade } : {}),
        },
        x,
        GRAPH_W.orch,
        GRAPH_H.orch,
        top,
      );
      own.add(orch.id);
      rep.set(orch.id, oid);
      link(holder, oid, "tree");
    };
    const layout = inFrame && team ? team.layout : "column";
    const inTeam = new Set([orch.id, ...lanes.map((s) => s.id)]);
    if (layout === "row") {
      // The head above, the lanes in rows of at most ROW_MAX under it, each with its rows under its card.
      const step = GRAPH_W.session + COLUMN_GAP;
      const perLine = Math.min(lanes.length, ROW_MAX);
      const xs = lanes.map((_, k) => X.orch + (k % ROW_MAX) * step);
      const headX =
        team?.topology === "debate" && lanes.length > 0
          ? Math.round((xs[0] + xs[perLine - 1] + GRAPH_W.session) / 2 - GRAPH_W.orch / 2)
          : X.orch;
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
      const at = (i: number) => ({ x: X.orch + spots[i].x - minX, y: top + (spots[i].y - minY) * u });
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
            if (!team || folded(oid)) {
              mKids.push(placeGroup(unit.orch, unit.lanes, holder, team, false));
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
        const tall = GRAPH_H.machine * u;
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
            ...(fade ? { fade } : {}),
          },
          TREE_X_BY_MACHINE.machine,
          GRAPH_W.machine,
          GRAPH_H.machine,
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
        ...machineCount(p.machines),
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
  const contexts = rootFolded ? [] : model.contexts.filter((c) => c.lanes.some((id) => rep.has(id)));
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
  for (const s of tree.sessions) {
    const to = rep.get(s.id);
    if (!to) continue;
    for (const d of s.dispatchers) {
      const from = rep.get(d);
      // AMR-8: a line between two cards says its SW-115 kind.
      if (from && from !== to) link(from, to, "dispatch", own.has(s.id) && own.has(d) ? { line: lineOf(d, s.id) } : {});
    }
  }
  for (const c of contexts) {
    for (const lane of c.lanes) {
      const to = rep.get(lane);
      if (to) link(contextNodeId(c.id), to, "dispatch");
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
  routeAndLabel(graph, u, options.trunks !== false);
  return graph;
}

type Box = { x: number; y: number; w: number; h: number };
const hits = (a: Box, b: Box): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** AMR-12: the key of the kind of a line. Lines of one kind into one card share one label. */
const kindKey = (edge: GraphEdge): string => lineLabel(edge.line) ?? `:${edge.kind}`;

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
 * edge, through the gap. A tree line into a card keeps the curve of React
 * Flow, unless that curve passes closer than `CLEAR` to another card. A line
 * to the rail keeps the line of React Flow.
 *
 * AMR-5c (task 4162): the lines of one kind from one orchestrator card to its
 * idle and done agents at its right draw as ONE trunk with short branches
 * (`markTrunks`). They leave at one point, share one upright run just before
 * those agents, and turn in to each card. Each other line routes around them.
 */
/** AMR-12: a map with at most this many routed lines tries the order of the routes again. */
const RETRY_LINES = 120;

function routeCards(graph: Graph, u: number, banned: ReadonlySet<string> | null, dry = false): TrunkMark[] {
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
  const tops = (graph.frames ?? []).filter((f) => !f.nested);
  const within = (n: Box, f: Box) => n.x >= f.x && n.y >= f.y && n.x + n.w <= f.x + f.w && n.y + n.h <= f.y + f.h;
  const frameAt = (n: Box) => tops.find((f) => within(n, f));
  type Line = { edge: GraphEdge; s: GraphNode; t: GraphNode; from: Side; to: Side; start: Pt; end: Pt; joined: boolean; looped: boolean; trunk?: { key: string; x: number } };
  const lines: Line[] = [];
  for (const edge of graph.edges) {
    const s = byId.get(edge.from);
    const t = byId.get(edge.to);
    // AMR-20: a tree line into a context card routes by the same rule as a line into an agent card.
    if (!s || !t || !(t.kind === "session" || t.kind === "orch" || (t.kind === "context" && edge.kind === "tree"))) continue;
    // AMR-20 review: a dispatch line from a context card always routes, clear of every card.
    const fromContext = s.kind === "context" && edge.kind === "dispatch" && isCard(t);
    if (s.kind !== "session" && s.kind !== "orch" && !fromContext) {
      if (edge.kind !== "tree" || edge.side || edge.down) continue;
      const curve = curvePoints({ x: s.x + s.w, y: s.y + s.h / 2 }, { x: t.x, y: t.y + t.h / 2 });
      // AMR-20: a tree line whose curve crosses a node that it does not join gets a route,
      // for example the line from the root to a context card past the person cards.
      const crossed = graph.nodes
        .filter((n) => n.id !== s.id && n.id !== t.id)
        .map((n) => ({ id: n.id, x: n.x, y: n.y, w: n.w, h: n.h }));
      const crosses = nearBoxes(curve, crossed, 0.01).length > 0;
      // A tree line into a card of a team: route it also when its curve runs too close to another card of that team.
      const frame = frameAt(t);
      const others = frame
        ? graph.nodes.filter((n) => isCard(n) && n.id !== t.id && frameAt(n) === frame).map((n) => ({ id: n.id, x: n.x, y: n.y, w: n.w, h: n.h }))
        : [];
      if (!crosses && nearBoxes(curve, others, CLEAR * u).length === 0) continue;
    }
    const zero = { x: 0, y: 0 };
    lines.push({ edge, s, t, from: "right", to: "left", start: zero, end: zero, joined: false, looped: false });
  }
  if (lines.length === 0) return [];
  const marks = banned ? markTrunks(lines, nearBlocks, u, banned) : [];
  // AMR-5c: a dry call only says which trunks would form.
  if (dry) return marks;
  const solve = () => {
    for (const l of lines) {
      if (l.looped) ({ from: l.from, to: l.to } = { from: "left", to: "left" });
      else if (l.edge.down) ({ from: l.from, to: l.to } = { from: "bottom", to: "top" });
      else ({ from: l.from, to: l.to } = sidesOf(bearingOf(l.s, l.t)));
      l.joined = false;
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
      pin(l.s, l.from, { line: l, out: true, other: l.t });
      pin(l.t, l.to, { line: l, out: false, other: l.s });
    }
    for (const { card, side, list } of pins.values()) {
      const across = side === "left" || side === "right";
      const along = across ? card.h : card.w;
      const order = (p: Pin) => (across ? p.other.y + p.other.h / 2 : p.other.x + p.other.w / 2);
      list.sort((a, b) => order(a) - order(b) || Number(a.out) - Number(b.out) || a.line.edge.id.localeCompare(b.line.edge.id));
      /** One slot for each pin. The pins of one `key` share a slot. */
      const slotted = (key: (p: Pin) => string | null): Pin[][] => {
        const held = new Map<string, Pin[]>();
        const out: Pin[][] = [];
        for (const p of list) {
          const k = key(p);
          const group = k === null ? undefined : held.get(k);
          if (group) group.push(p);
          else {
            const fresh = [p];
            if (k !== null) held.set(k, fresh);
            out.push(fresh);
          }
        }
        return out;
      };
      // AMR-5c: the branches of one trunk leave from ONE point.
      const trunkOf = (p: Pin) => (p.out && p.line.trunk ? `trunk:${p.line.trunk.key}` : null);
      let slots = slotted(trunkOf);
      // The lines of one kind into this side join, and share one slot.
      if (!endsFit(slots.length, along)) slots = slotted((p) => (p.out ? trunkOf(p) : kindKey(p.line.edge)));
      const mean = (g: Pin[]) => g.reduce((sum, p) => sum + order(p), 0) / g.length;
      slots.sort((a, b) => mean(a) - mean(b));
      const fractions = spreadFractions(slots.length, along);
      slots.forEach((slot, i) => {
        const at = sidePoint(card, side, fractions[i]);
        for (const p of slot) {
          if (p.out) p.line.start = at;
          else {
            p.line.end = at;
            p.line.joined = slot.length > 1;
          }
        }
      });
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
    shareTrunks(lines.filter((l) => l.trunk).map((l) => l.edge), u);
    const changed = lines.some((l) => best!.looped.has(l) && !wasLooped.has(l));
    for (const l of lines) l.looped = best!.looped.has(l);
    return changed;
  };
  const groupOf = (l: Line) => (l.trunk ? `trunk:${l.trunk.key}` : l.joined ? `join:${l.end.x},${l.end.y}` : l.edge.id);
  /** The faults of one line: a card it crosses, a run beside another line, a card closer than CLEAR. */
  /** The runs that stand near the two cards of a line. A run far away cannot lie beside it. */
  const runsNear = (l: Line, runs: readonly Run[]) => {
    const near = nearBox(l.s, l.t);
    return runs.filter((r) => Math.max(r.a.x, r.b.x) >= near.x && Math.min(r.a.x, r.b.x) <= near.x + near.w && Math.max(r.a.y, r.b.y) >= near.y && Math.min(r.a.y, r.b.y) <= near.y + near.h);
  };
  const faultsOf = (l: Line, runs: readonly Run[]) => {
    const points = l.edge.route!.points;
    const cards = nearBlocks(l.s, l.t)
      .filter((k) => k.card && !(k.x === l.s.x && k.y === l.s.y) && !(k.x === l.t.x && k.y === l.t.y))
      .map((k, i) => ({ ...k, id: String(i) }));
    return closeRuns(points, runs, groupOf(l), LANE * u) + nearBoxes(points, cards, CLEAR * u).length;
  };
  let wasLooped = new Set<Line>();
  const routeAll = (ordered: readonly Line[]): { faults: number; bad: Line[] } => {
    for (const l of lines) l.looped = wasLooped.has(l);
    const runs: Run[] = [];
    // AMR-5c: the shape of a trunk is fixed, so it goes first and each other line routes around it.
    for (const l of ordered) {
      if (!l.trunk) continue;
      l.edge.route = { from: l.from, to: l.to, points: trunkPoints(l.start, l.trunk.x, l.end), trunk: l.trunk };
      const own = routeRuns(l.edge.route.points, groupOf(l));
      // A copy of the upright run on each side, so another line keeps the berth on both sides of the trunk.
      const berth = (TRUNK_BERTH - LANE) * u;
      const upright = own.filter((r) => Math.abs(r.a.x - r.b.x) < 0.01);
      const beside = [-berth, berth].flatMap((dx) => upright.map((r) => ({ ...r, a: { x: r.a.x + dx, y: r.a.y }, b: { x: r.b.x + dx, y: r.b.y } })));
      runs.push(...own, ...beside);
    }
    for (const l of ordered) {
      if (l.trunk) continue;
      const near = nearBlocks(l.s, l.t);
      const group = groupOf(l);
      // A target at the left: under the cards. A line of one column that loops keeps to the gap.
      const opts = { below: l.to === "left" && l.from === "left" && !l.looped, unit: u, runs: runsNear(l, runs), group, quick: lines.length > RETRY_LINES };
      // A joined line runs to a point just out of the card, then in, so the lines share one head.
      const out = ROUTE.offset * u;
      const e = l.end;
      const join: Pt = l.to === "left" ? { x: e.x - out, y: e.y } : l.to === "right" ? { x: e.x + out, y: e.y } : l.to === "top" ? { x: e.x, y: e.y - out } : { x: e.x, y: e.y + out };
      const ends = { source: l.s, target: l.t };
      const points = l.joined
        ? [...routeLine({ at: l.start, side: l.from }, { at: join, side: l.to }, ends, near, { ...opts, endRun: ROUTE.radius * u }), e]
        : routeLine({ at: l.start, side: l.from }, { at: e, side: l.to }, ends, near, opts);
      l.edge.route = { from: l.from, to: l.to, points };
      runs.push(...routeRuns(points, group));
      // A line of one column that crosses a card goes through the gap at the left.
      const bearing = bearingOf(l.s, l.t);
      const crosses = routeHits(points, near.filter((k) => k.weight >= 10)) > 0;
      if (!l.looped && isCard(l.s) && (bearing === "below" || bearing === "above") && crosses) l.looped = true;
    }
    const all = lines.flatMap((l) => routeRuns(l.edge.route!.points, groupOf(l)));
    const bad = lines.filter((l) => faultsOf(l, runsNear(l, all).filter((r) => r.group !== groupOf(l))) > 0);
    return { faults: bad.length, bad };
  };
  if (solve()) {
    wasLooped = new Set(lines.filter((l) => l.looped));
    solve();
  }
  return marks;
}

/**
 * AMR-5c: the room that each other upright run keeps on both sides of a trunk,
 * so it never reads as part of the trunk. In the router it is a cost, not a
 * wall. `trunkFaults` makes it a wall: a trunk with another upright run inside
 * its berth does not form.
 */
export const TRUNK_BERTH = 3 * LANE;

/** AMR-5c: a trunk that `markTrunks` formed: its source card, its upright run, and its lines. */
interface TrunkMark {
  from: string;
  x: number;
  top: number;
  bottom: number;
  ids: ReadonlySet<string>;
}

/** AMR-5c: the most layouts that `routeAndLabel` tries before it draws no trunk. */
const TRUNK_ROUNDS = 6;

/**
 * AMR-5c (task 4162). Routes the lines and places the labels, with a trunk
 * only where it is clean. It lays out the map with no trunk, as the map drew
 * it before AMR-5c. It lays out the map with every trunk that can form, and
 * `trunkFaults` names each source card whose trunks are not clean. Those cards
 * draw no trunk in the next layout. When a layout has no fault, it is the map.
 * After `TRUNK_ROUNDS` layouts with a fault, the map is the layout with no
 * trunk. So a trunk never costs the map a label, a berth or a card crossing.
 * A first guess from the layout with no trunk removes the trunks that cannot
 * be clean before the second layout, so a busy map lays out twice, not three
 * times. `trunks` false: the layout with no trunk, which the fence compares
 * against.
 */
function routeAndLabel(graph: Graph, u: number, trunks: boolean): void {
  const start = graph.edges.map((e) => ({ ...e }));
  const layout = (banned: ReadonlySet<string> | null): GraphEdge[] => {
    graph.edges = start.map((e) => ({ ...e }));
    routeCards(graph, u, banned);
    placeLabels(graph, u);
    return graph.edges;
  };
  if (!trunks) {
    layout(null);
    return;
  }
  const banned = new Set<string>();
  // A dry call names the trunks that can form, with no route.
  const marks = routeCards({ ...graph, edges: start }, u, banned, true);
  const plain = layout(null);
  if (marks.length === 0) return;
  const base = mapFacts({ ...graph, edges: plain }, u);
  // A first guess, from the layout with no trunk. The other upright runs of a
  // source that cross the height of its trunk must stand left of its berth,
  // one LANE apart. When more of them stand there than that room holds, the
  // trunk cannot be clean, so it does not form.
  const inTrunk = new Set(marks.flatMap((m) => [...m.ids]));
  const fromOf = new Map(plain.map((e) => [e.id, e.from]));
  const uprights = uprightsOf(pathsOf({ ...graph, edges: plain })).filter((r) => !inTrunk.has(r.id));
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  for (const m of marks) {
    const s = byId.get(m.from)!;
    const room = Math.floor((m.x - TRUNK_BERTH * u - (s.x + s.w + ROUTE.offset * u)) / (LANE * u)) + 1;
    const own = new Set(uprights.filter((r) => fromOf.get(r.id) === m.from && Math.min(r.y1, m.bottom) - Math.max(r.y0, m.top) > 1).map((r) => r.id));
    if (own.size > Math.max(0, room)) banned.add(m.from);
  }
  for (let round = 0; round < TRUNK_ROUNDS; round++) {
    if (marks.every((m) => banned.has(m.from))) break;
    const edges = layout(banned);
    const bad = trunkFaults({ ...graph, edges }, base, u);
    if (bad.size === 0) {
      graph.edges = edges;
      return;
    }
    for (const id of bad) banned.add(id);
  }
  graph.edges = plain;
}

/** AMR-5c. The facts of a map that a trunk must not make worse. */
interface MapFacts {
  /** Each line that a label names, by edge id, with the box of that label. */
  named: Map<string, Box>;
  /** The lines whose label lies on a line that it does not name. */
  onLine: Set<string>;
  /** By card id: how many lines that do not join the card cross it. */
  crossed: Map<string, number>;
}

/**
 * AMR-5c. Each line that a label names, with the box of that label. A label
 * on a routed line names each line of its group ("reviews ×4"). A trunk label
 * names each trunk of its source whose text it holds, so one combined label
 * names the lines of each of those trunks.
 */
export function namedLines(graph: Pick<Graph, "edges">): Map<string, Box> {
  const groupOf = (e: GraphEdge) => `${e.to}|${e.route?.to}|${kindKey(e)}`;
  const members = new Map<string, GraphEdge[]>();
  const trunks = new Map<string, GraphEdge[]>();
  for (const e of graph.edges) {
    if (e.route?.trunk) trunks.set(e.route.trunk.key, [...(trunks.get(e.route.trunk.key) ?? []), e]);
    else if (e.route && lineLabel(e.line)) members.set(groupOf(e), [...(members.get(groupOf(e)) ?? []), e]);
  }
  const out = new Map<string, Box>();
  for (const e of graph.edges) {
    if (!e.label) continue;
    const { x, y, w, h } = e.label;
    const box = { x, y, w, h };
    let list: GraphEdge[];
    if (e.route?.trunk) {
      const parts = new Set(e.label.text.split(", "));
      list = [...trunks.values()].filter((t) => t[0].from === e.from && parts.has(`${lineLabel(t[0].line)} ×${t.length}`)).flat();
    } else list = e.route ? (members.get(groupOf(e)) ?? [e]) : [e];
    for (const m of list) out.set(m.id, box);
  }
  return out;
}

const isCardNode = (n: GraphNode): boolean => n.kind === "session" || n.kind === "orch" || n.kind === "context";

/** AMR-5c. The path of each line of the map, as the view draws it. */
function pathsOf(graph: Graph): Map<GraphEdge, Pt[]> {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const out = new Map<GraphEdge, Pt[]>();
  for (const e of graph.edges) {
    const from = byId.get(e.from);
    const to = byId.get(e.to);
    if (from && to) out.set(e, linePath(e, from, to));
  }
  return out;
}

const boundsOf = (points: readonly Pt[]): Box => {
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
};

/** The boxes of the legs of a path, `pad` wider on each side. */
const legBoxes = (points: readonly Pt[], pad: number): Box[] =>
  cleanRuns(points).map(([a, b]) => ({ x: Math.min(a.x, b.x) - pad, y: Math.min(a.y, b.y) - pad, w: Math.abs(a.x - b.x) + 2 * pad, h: Math.abs(a.y - b.y) + 2 * pad }));

/** AMR-5c. The facts of a laid-out map: its named lines, the labels on a line, and the card crossings. */
function mapFacts(graph: Graph, u: number): MapFacts {
  const paths = pathsOf(graph);
  const named = namedLines(graph);
  const onLine = new Set<string>();
  const pad = 2 * u;
  const legs = [...paths].map(([e, p]) => ({ id: e.id, boxes: legBoxes(p, pad) }));
  for (const [box, ids] of labelsOf(named)) {
    const own = new Set(ids);
    if (legs.some((l) => !own.has(l.id) && l.boxes.some((k) => hits(box, k)))) for (const id of ids) onLine.add(id);
  }
  return { named, onLine, crossed: crossingsOf(graph, paths) };
}

/** By card id: how many lines that do not join the card cross it. */
function crossingsOf(graph: Graph, paths: ReadonlyMap<GraphEdge, Pt[]>): Map<string, number> {
  const cards = graph.nodes.filter(isCardNode);
  const crossed = new Map<string, number>();
  for (const [e, points] of paths) {
    const b = boundsOf(points);
    const near = cards.filter((n) => n.id !== e.from && n.id !== e.to && hits(b, n));
    for (const id of crossedBoxes(points, near)) crossed.set(id, (crossed.get(id) ?? 0) + 1);
  }
  return crossed;
}

/** The upright runs of the paths of a map, by edge id. */
function uprightsOf(paths: ReadonlyMap<GraphEdge, Pt[]>): Array<{ id: string; x: number; y0: number; y1: number }> {
  return [...paths].flatMap(([e, p]) =>
    cleanRuns(p)
      .filter(([a, b]) => Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) > 1)
      .map(([a, b]) => ({ id: e.id, x: a.x, y0: Math.min(a.y, b.y), y1: Math.max(a.y, b.y) })),
  );
}

/** Each label box of `named`, with the ids of the lines that it names. */
function labelsOf(named: ReadonlyMap<string, Box>): Map<Box, string[]> {
  const out = new Map<Box, string[]>();
  for (const [id, box] of named) out.set(box, [...(out.get(box) ?? []), id]);
  return out;
}

/** The point of a path nearest to `c`. */
function nearestOn(points: readonly Pt[], c: Pt): Pt {
  let best = points[0];
  let least = Infinity;
  for (const [a, b] of cleanRuns(points)) {
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = dx * dx + dy * dy;
    const t = len === 0 ? 0 : Math.max(0, Math.min(1, ((c.x - a.x) * dx + (c.y - a.y) * dy) / len));
    const p = { x: a.x + t * dx, y: a.y + t * dy };
    const d = (p.x - c.x) ** 2 + (p.y - c.y) ** 2;
    if (d < least) {
      least = d;
      best = p;
    }
  }
  return best;
}

/** True when the segment from `c` to `p` passes through the straight leg from `a` to `b`. */
function cutsLeg(c: Pt, p: Pt, a: Pt, b: Pt): boolean {
  const eps = 0.01;
  for (const [along, across] of [["x", "y"], ["y", "x"]] as const) {
    // A leg at one `across` value: upright for "x", level for "y".
    if (Math.abs(a[along] - b[along]) > eps) continue;
    const at = a[along];
    if ((c[along] - at) * (p[along] - at) >= 0) return false;
    const t = (at - c[along]) / (p[along] - c[along]);
    const v = c[across] + t * (p[across] - c[across]);
    return v > Math.min(a[across], b[across]) + eps && v < Math.max(a[across], b[across]) - eps;
  }
  return false;
}

/**
 * AMR-5c (task 4162). The source cards whose trunks are not clean, against
 * `base`, the facts of the layout with no trunk. A trunk is clean when:
 * - each trunk of a line kind has a label: its own, or one label for the trunks of its source;
 * - no upright run of another line lies within `TRUNK_BERTH` of it, on either side;
 * - each line that a label names in `base` has a label still;
 * - no label lies on it, and its label lies on no node, label or line;
 * - it stands between no label and the line that the label names;
 * - no label lies on a line where its label in `base` did not;
 * - no card has more lines across it than in `base`.
 * A fault that no trunk owns (a label lost far away, a card crossed by another
 * line) goes to the source whose trunks stand nearest to it.
 */
function trunkFaults(graph: Graph, base: MapFacts, u: number): Set<string> {
  const bad = new Set<string>();
  const paths = pathsOf(graph);
  const named = namedLines(graph);
  const pad = 2 * u;
  const trunks = new Map<string, GraphEdge[]>();
  for (const e of graph.edges) if (e.route?.trunk) trunks.set(e.route.trunk.key, [...(trunks.get(e.route.trunk.key) ?? []), e]);
  const keyOf = new Map(graph.edges.map((e) => [e.id, e.route?.trunk?.key ?? null]));
  const fromOf = new Map(graph.edges.map((e) => [e.id, e.from]));
  // The room of each source: its trunks and their labels.
  const room = new Map<string, Box>();
  const grow = (id: string, b: Box) => {
    const was = room.get(id);
    if (!was) {
      room.set(id, b);
      return;
    }
    const x = Math.min(was.x, b.x);
    const y = Math.min(was.y, b.y);
    room.set(id, { x, y, w: Math.max(was.x + was.w, b.x + b.w) - x, h: Math.max(was.y + was.h, b.y + b.h) - y });
  };
  for (const list of trunks.values()) for (const e of list) grow(e.from, boundsOf(e.route!.points));
  for (const e of graph.edges) if (e.route?.trunk && e.label) grow(e.from, e.label);
  const gapTo = (a: Box, b: Box) => Math.hypot(Math.max(0, a.x - b.x - b.w, b.x - a.x - a.w), Math.max(0, a.y - b.y - b.h, b.y - a.y - a.h));
  const nearest = (b: Box): string => {
    let best = "";
    let least = Infinity;
    for (const [id, r] of room) {
      const d = gapTo(b, r);
      if (d < least) {
        least = d;
        best = id;
      }
    }
    return best;
  };
  // 1. A trunk of a line kind with no label.
  for (const list of trunks.values()) if (lineLabel(list[0].line) && list.some((e) => !named.has(e.id))) bad.add(list[0].from);
  // 2. Another upright run within the berth, on either side.
  const uprights = uprightsOf(paths).map((r) => ({ ...r, key: keyOf.get(r.id) }));
  for (const [key, list] of trunks) {
    const { x } = list[0].route!.trunk!;
    const ys = list.flatMap((e) => e.route!.points.filter((p) => Math.abs(p.x - x) < 0.01).map((p) => p.y));
    const y0 = Math.min(...ys);
    const y1 = Math.max(...ys);
    const near = uprights.some((r) => r.key !== key && Math.abs(r.x - x) < TRUNK_BERTH * u - 0.01 && Math.min(r.y1, y1) - Math.max(r.y0, y0) > 1);
    if (near) bad.add(list[0].from);
  }
  // 3. A line that loses its label.
  for (const [id, box] of base.named) {
    if (named.has(id)) continue;
    bad.add(keyOf.get(id) ? fromOf.get(id)! : nearest(box));
  }
  // 4 to 6. The labels against the trunks.
  const trunkLegs = [...trunks].flatMap(([key, list]) => list.flatMap((e) => cleanRuns(e.route!.points).map(([a, b]) => ({ key, from: e.from, a, b }))));
  const legs = [...paths].map(([e, p]) => ({ id: e.id, boxes: legBoxes(p, pad) }));
  const boxes = [...labelsOf(named).keys()];
  for (const [box, ids] of labelsOf(named)) {
    const keys = new Set(ids.map((id) => keyOf.get(id)));
    const own = new Set(ids);
    const isTrunkLabel = ids.some((id) => keyOf.get(id));
    for (const t of trunkLegs) {
      if (keys.has(t.key)) continue;
      if (legBoxes([t.a, t.b], pad).some((k) => hits(box, k))) bad.add(t.from);
    }
    if (isTrunkLabel) {
      const lost = graph.nodes.some((n) => hits(box, n)) || boxes.some((o) => o !== box && hits(box, o)) || legs.some((l) => l.boxes.some((k) => hits(box, k)));
      if (lost) bad.add(fromOf.get(ids[0])!);
    } else if (ids.some((id) => !base.onLine.has(id)) && legs.some((l) => !own.has(l.id) && l.boxes.some((k) => hits(box, k)))) {
      bad.add(nearest(box));
    }
    // The nearest point of its lines: no trunk of another kind stands between.
    const c = { x: box.x + box.w / 2, y: box.y + box.h / 2 };
    let p: Pt | null = null;
    let least = Infinity;
    for (const e of graph.edges) {
      if (!own.has(e.id)) continue;
      const path = paths.get(e);
      if (!path) continue;
      const q = nearestOn(path, c);
      const d = (q.x - c.x) ** 2 + (q.y - c.y) ** 2;
      if (d < least) {
        least = d;
        p = q;
      }
    }
    if (p) for (const t of trunkLegs) if (!keys.has(t.key) && cutsLeg(c, p, t.a, t.b)) bad.add(t.from);
  }
  // 7. A card with more lines across it.
  const now = crossingsOf(graph, paths);
  for (const n of graph.nodes) {
    if ((now.get(n.id) ?? 0) <= (base.crossed.get(n.id) ?? 0)) continue;
    const by = [...trunks.values()].filter((list) => list.some((e) => e.from !== n.id && e.to !== n.id && crossedBoxes(e.route!.points, [n]).length > 0));
    if (by.length > 0) for (const list of by) bad.add(list[0].from);
    else bad.add(nearest(n));
  }
  bad.delete("");
  return bad;
}

/**
 * AMR-5c. Gives each branch of a trunk the part that it draws, so the shared
 * runs draw once. The farthest branch above the source draws its whole path,
 * with the run out of the source. The farthest below draws from the turn down.
 * Each other branch draws only its turn in to its card. With no branch above,
 * the farthest below draws the whole path.
 */
function shareTrunks(edges: readonly GraphEdge[], u: number): void {
  const trunks = new Map<string, GraphEdge[]>();
  for (const e of edges) {
    const key = e.route!.trunk!.key;
    trunks.set(key, [...(trunks.get(key) ?? []), e]);
  }
  for (const list of trunks.values()) {
    const start = list[0].route!.points[0];
    const { x } = list[0].route!.trunk!;
    const end = (e: GraphEdge) => e.route!.points[e.route!.points.length - 1];
    const sorted = [...list].sort((a, b) => end(a).y - end(b).y);
    const up = end(sorted[0]).y < start.y - 0.01 ? sorted[0] : null;
    const last = sorted[sorted.length - 1];
    const down = end(last).y > start.y + 0.01 ? last : null;
    const whole = up ?? down ?? sorted[0];
    for (const e of list) {
      const to = end(e);
      let draw: Pt[];
      if (e === whole) draw = e.route!.points;
      // The turn down starts a little back on the run out, so its corner is round too.
      else if (e === down) draw = cleanPoints([{ x: x - 2 * ROUTE.radius * u, y: start.y }, { x, y: start.y }, { x, y: to.y }, to]);
      else draw = [{ x, y: to.y }, to];
      e.route = { ...e.route!, trunk: { ...e.route!.trunk!, draw } };
    }
  }
}

/** AMR-5c: a branch of a trunk: out of the source, along the trunk at `x`, then in to the card. */
const trunkPoints = (start: Pt, x: number, end: Pt): Pt[] => cleanPoints([start, { x, y: start.y }, { x, y: end.y }, end]);

/**
 * AMR-5c (task 4162). Marks the lines that draw as a trunk: two or more lines
 * of one kind from one orchestrator card (or a context card) to idle or done
 * agents at its right. A line that waits keeps its own dashed route.
 *
 * The trunk stands one `ROUTE.offset` before the nearest of those cards, so the
 * branches are short. A second trunk over the same height stands one
 * `TRUNK_BERTH` to the left. A branch that would cross a card, or come within
 * `CLEAR` of one, leaves the trunk and routes on its own, as does a trunk of
 * one line. A source in `banned` forms no trunk (`routeAndLabel`).
 */
function markTrunks(
  lines: Array<{ edge: GraphEdge; s: GraphNode; t: GraphNode; trunk?: { key: string; x: number } }>,
  nearBlocks: (a: GraphNode, b: GraphNode) => Block[],
  u: number,
  banned: ReadonlySet<string>,
): TrunkMark[] {
  const marks: TrunkMark[] = [];
  type Branch = (typeof lines)[number];
  const found = new Map<string, Branch[]>();
  for (const l of lines) {
    if (l.s.kind !== "orch" && l.s.kind !== "context") continue;
    if (banned.has(l.s.id)) continue;
    if (l.t.kind !== "session" || isActive(l.t.session)) continue;
    if (l.edge.down || l.edge.waits || bearingOf(l.s, l.t) !== "right") continue;
    const key = `${l.s.id}|${kindKey(l.edge)}`;
    const group = found.get(key);
    if (group) group.push(l);
    else found.set(key, [l]);
  }
  const middle = (n: Box) => n.y + n.h / 2;
  const placed: Array<{ x: number; top: number; bottom: number }> = [];
  for (const [key, group] of found) {
    if (group.length < 2) continue;
    const ys = [middle(group[0].s), ...group.map((l) => middle(l.t))];
    const top = Math.min(...ys);
    const bottom = Math.max(...ys);
    let x = Math.min(...group.map((l) => l.t.x)) - ROUTE.offset * u;
    const step = TRUNK_BERTH * u;
    while (placed.some((o) => Math.abs(o.x - x) < step - 0.01 && top < o.bottom + LANE * u && o.top < bottom + LANE * u)) x -= step;
    if (x < group[0].s.x + group[0].s.w + ROUTE.offset * u) continue;
    const clear = group.filter((l) => {
      const points = trunkPoints({ x: l.s.x + l.s.w, y: middle(l.s) }, x, { x: l.t.x, y: middle(l.t) });
      const others = nearBlocks(l.s, l.t).filter((k) => k.weight >= 10 && !(k.x === l.s.x && k.y === l.s.y) && !(k.x === l.t.x && k.y === l.t.y));
      const cards = others.filter((k) => k.card).map((k, i) => ({ ...k, id: String(i) }));
      return routeHits(points, others) === 0 && nearBoxes(points, cards, CLEAR * u).length === 0;
    });
    if (clear.length < 2) continue;
    placed.push({ x, top, bottom });
    for (const l of clear) l.trunk = { key, x };
    marks.push({ from: group[0].s.id, x, top, bottom, ids: new Set(clear.map((l) => l.edge.id)) });
  }
  return marks;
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
  for (const e of graph.edges) if (e.route && !e.route.trunk && lineLabel(e.line)) members.set(groupOf(e), [...(members.get(groupOf(e)) ?? []), e]);
  // A label lies on no run of another line. The pad keeps it off the stroke.
  const pad = 2 * u;
  const legsOf = (e: GraphEdge): Box[] =>
    cleanRuns(e.route!.points).map(([a, b]) => ({ x: Math.min(a.x, b.x) - pad, y: Math.min(a.y, b.y) - pad, w: Math.abs(a.x - b.x) + 2 * pad, h: Math.abs(a.y - b.y) + 2 * pad }));
  const runBoxes = graph.edges.filter((e) => e.route).map((e) => ({ edge: e, boxes: legsOf(e) }));
  const done = new Set<string>();
  // AMR-5c: the labels of the trunks come first. No other label then lies on a trunk.
  placeTrunkLabels(graph, byId, taken, u);
  const trunkRuns = runBoxes.filter((r) => r.edge.route!.trunk).flatMap((r) => r.boxes);
  for (const edge of graph.edges) {
    if (edge.route?.trunk) continue;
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
    // AMR-5c: the last spot of a line beside a trunk is on its own run, left of every trunk of its source.
    const trunkX = Math.min(...graph.edges.flatMap((e) => (e.from === edge.from && e.route?.trunk ? [e.route.trunk.x] : [])));
    const beside = edge.route && Number.isFinite(trunkX) ? [at(trunkX - gap - w / 2, edge.route.points[edge.route.points.length - 1].y)] : [];
    const spots = edge.route ? [...groupSpots(group, w, h, u), left, above, under, ...beside] : edge.down ? [above, left, under] : [left, above, under];
    const own = new Set(group);
    // Only the runs of lines near this card can lie under its label.
    const reach = { x: to.x - 300 * u, y: to.y - 300 * u, w: to.w + 600 * u, h: to.h + 600 * u };
    const nearRuns = edge.route ? runBoxes.filter((r) => !own.has(r.edge) && r.boxes.some((k) => hits(reach, k))) : [];
    const onRun = (b: Box) => nearRuns.some((r) => r.boxes.some((k) => hits(b, k)));
    // A spot on no run of another line first. Else a spot on such a run: a label drawn is better than none.
    // AMR-5c: never on a trunk, where the label would name its lines.
    const open = (b: Box) => !graph.nodes.some((n) => hits(b, n)) && !taken.some((t) => hits(b, t)) && !trunkRuns.some((r) => hits(b, r));
    const free = spots.find((b) => open(b) && !(edge.route && onRun(b))) ?? spots.find(open);
    if (!free) continue;
    taken.push(free);
    edge.label = { text, ...free };
  }
}

/**
 * AMR-5c. The path of a line as the view draws it: its route, else the curve of
 * React Flow between the handles that `flowEdges` picks.
 */
export function linePath(edge: GraphEdge, from: Box, to: Box): Pt[] {
  if (edge.route) return edge.route.points;
  const left = (b: Box) => ({ x: b.x, y: b.y + b.h / 2 });
  const right = (b: Box) => ({ x: b.x + b.w, y: b.y + b.h / 2 });
  if (edge.down) return [{ x: from.x + (((edge.slot ?? 0) + 0.5) / DOWN_SLOTS) * from.w, y: from.y + from.h }, { x: to.x + to.w / 2, y: to.y }];
  if (edge.loop) return curvePoints(left(from), left(to));
  return curvePoints(right(from), edge.side ? right(to) : left(to));
}

/**
 * AMR-5c (task 4162). The labels of the trunks. A label stands left of the
 * upright run of its OWN trunk, beside it, on no card, no label and no line.
 * So it never stands on or between the lines of another trunk. When one trunk
 * of a source has no such spot, one label that is true for all of them, such as
 * "hands off to ×5, reviews ×4", stands left of every trunk of that source. With
 * no spot for that either, a trunk with no spot of its own has no label, so
 * `trunkFaults` names its source and the trunk does not form.
 */
function placeTrunkLabels(graph: Graph, byId: ReadonlyMap<string, GraphNode>, taken: Box[], u: number): void {
  const bySource = new Map<string, Map<string, GraphEdge[]>>();
  for (const e of graph.edges) {
    if (!e.route?.trunk) continue;
    const trunks = bySource.get(e.from) ?? new Map<string, GraphEdge[]>();
    trunks.set(e.route.trunk.key, [...(trunks.get(e.route.trunk.key) ?? []), e]);
    bySource.set(e.from, trunks);
  }
  if (bySource.size === 0) return;
  const pad = 2 * u;
  const strokes = graph.edges.flatMap((e) => {
    const from = byId.get(e.from);
    const to = byId.get(e.to);
    if (!from || !to) return [];
    return cleanRuns(linePath(e, from, to)).map(([a, b]) => ({ edge: e, x: Math.min(a.x, b.x) - pad, y: Math.min(a.y, b.y) - pad, w: Math.abs(a.x - b.x) + 2 * pad, h: Math.abs(a.y - b.y) + 2 * pad }));
  });
  const h = LABEL_H * u;
  /**
   * The strokes that a label of `list` keeps off. A line of another trunk of the
   * same source takes half a label of room above and below, so the label never
   * reads as the name of that line.
   */
  const kept = (list: readonly GraphEdge[]): Box[] => {
    const own = new Set(list.map((e) => e.route!.trunk!.key));
    return strokes.map((s) =>
      s.edge.route?.trunk && s.edge.from === list[0].from && !own.has(s.edge.route.trunk.key) ? { x: s.x, y: s.y - h / 2, w: s.w, h: s.h + h } : s,
    );
  };
  const textOf = (list: readonly GraphEdge[]) => `${lineLabel(list[0].line)} ×${list.length}`;
  /** The first free spot left of `x`, beside the runs of `list`: the nearest to the source first. */
  const spotFor = (list: readonly GraphEdge[], x: number, text: string): Box | undefined => {
    const w = labelWidth(text) * u;
    const left = Math.round(x - 6 * u - w);
    const startY = list[0].route!.points[0].y;
    const ys = list.flatMap((e) => e.route!.points.map((p) => p.y));
    const top = Math.min(...ys) - h;
    const bottom = Math.max(...ys) + h;
    // Only what shares the columns of the label can lie under it.
    const column = (k: Box) => k.x < left + w && left < k.x + k.w && k.y < bottom + h && top - h < k.y + k.h;
    const blocked = [...graph.nodes, ...taken, ...kept(list)].filter(column);
    const step = h / 2;
    const spots: number[] = [];
    for (let y = top; y <= bottom; y += step) spots.push(y);
    spots.sort((a, b) => Math.abs(a - startY) - Math.abs(b - startY) || a - b);
    // The room between the label and its trunk is clear too, so no line parts them.
    const reaches = (box: Box): Box => ({ ...box, w: x - pad - u - box.x });
    return spots.map((y) => ({ x: left, y: Math.round(y - h / 2), w, h })).find((box) => !blocked.some((k) => hits(reaches(box), k)));
  };
  const put = (edge: GraphEdge, text: string, box: Box) => {
    taken.push(box);
    edge.label = { text, ...box };
  };
  for (const trunks of bySource.values()) {
    const named = [...trunks.values()].filter((list) => lineLabel(list[0].line));
    if (named.length === 0) continue;
    const mark = taken.length;
    const lost = named.filter((list) => {
      const text = textOf(list);
      const box = spotFor(list, list[0].route!.trunk!.x, text);
      if (box) put(list[0], text, box);
      return !box;
    });
    if (lost.length === 0 || named.length < 2) continue;
    // One label for all of them, left of every trunk of the source. It takes the place of the single ones.
    const every = [...trunks.values()].flat();
    const text = named.map(textOf).join(", ");
    const singles = taken.splice(mark);
    const box = spotFor(every, Math.min(...every.map((e) => e.route!.trunk!.x)), text);
    if (!box) {
      taken.push(...singles);
      continue;
    }
    for (const list of named) delete list[0].label;
    put(named[0][0], text, box);
  }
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
