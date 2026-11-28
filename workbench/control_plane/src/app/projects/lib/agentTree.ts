/**
 * The Agents view · the whole map (WS-MCP AMR-7, task 4208,
 * `agent_coordination.md` §3.12.13).
 *
 * With Active or All set to All, the map draws every level open: the person,
 * the machine, the orchestrator, the agent and its sub-agents. A click on a
 * node never changes the scope. Each parent node folds in place with its
 * chevron, and a folded node keeps its place and shows its rollup. This file
 * holds the pure rules: the tree, the folds, the rollups, the scale counts and
 * the find path. It draws nothing and it reads nothing, so a vitest proves
 * each rule (fence: `agentTree.test.ts`). `layoutGraph` places the tree.
 *
 * ⚠️ The machine level reuses THE machine grouping (`groupMachines` in
 * `agentMap.ts`), the one of "Group by machine". It adds no second grouping.
 */
import { NO_MACHINE_KEY, groupMachines } from "./agentMap";
import { type Place } from "./agentPlace";
import {
  type LensModel,
  type LensSession,
  type SubRow,
  countStates,
  matchesFind,
} from "./agentLenses";
import { type EndedFold, orderGroups, peopleOrder, personNodeId, sessionNodeId } from "./agentScale";

/** The id of the root node. The same id as `ROOT_ID` of `agentGraph.ts`. */
export const TREE_ROOT_ID = "root";
/** Past this many nodes, the done sessions stay folded (AMR-7 rule 7). */
export const WHOLE_NODES_MAX = 1500;
/** The words of a machine with no name. */
export const NO_MACHINE_WORD = "Machine not named";

export const machineNodeId = (person: string, key: string): string => `m:${person}|${key}`;
/** The fold of the sub-agent rows of one session. The card id stays `s:<id>`. */
export const subsNodeId = (sessionId: string): string => `u:${sessionId}`;

/** One orchestrator and its lanes, or one lane with no orchestrator. */
export type TreeUnit =
  | { kind: "group"; orch: LensSession; lanes: LensSession[] }
  | { kind: "lane"; session: LensSession };

export interface TreeMachine {
  id: string;
  key: string;
  place: Place;
  units: TreeUnit[];
  /** Every session under the machine, the orchestrators too. */
  sessions: LensSession[];
}

export interface TreePerson {
  id: string;
  person: string;
  machines: TreeMachine[];
  sessions: LensSession[];
}

export interface WholeTree {
  people: TreePerson[];
  /** Every session of the tree, in the order of the tree. */
  sessions: LensSession[];
}

export interface TreeOptions {
  /** One person, or "" for everyone. */
  person: string;
  /** AMR-9: the station filter. It narrows the tree, as it narrows the map. */
  only?: ReadonlySet<string> | null;
  /** AMR-10: the ended fold. Folded, an ended session is not in the tree. */
  ended?: EndedFold | null;
  /** The selected session. It is always in the tree. */
  pin?: string | null;
  starts?: ReadonlyMap<string, number>;
  me?: string;
}

const unitPlace = (unit: TreeUnit) => {
  const s = unit.kind === "group" ? unit.orch : unit.session;
  return { host: s.host, kind: s.hostKind, source: s.hostSource };
};

const unitSessions = (unit: TreeUnit): LensSession[] =>
  unit.kind === "group" ? [unit.orch, ...unit.lanes] : [unit.session];

/**
 * The whole tree: each person, their machines, the orchestrators and the lanes
 * on each machine. An orchestrator stands on its own machine, and its lanes
 * hang from it wherever they run: each lane card names its own machine. A
 * lane with no orchestrator stands on its own machine. The people and the
 * groups keep the order of the map (decision G4).
 */
export function wholeTree(model: LensModel, options: TreeOptions): WholeTree {
  const only = options.only ?? null;
  const ended = options.ended ?? null;
  const keep = (s: LensSession): boolean =>
    s.id === options.pin || ((!only || only.has(s.id)) && !(ended && !ended.open && ended.ids.has(s.id)));
  const people: TreePerson[] = [];
  for (const p of peopleOrder(model, options.me ?? "")) {
    if (options.person && p.person !== options.person) continue;
    const units: TreeUnit[] = [];
    for (const group of orderGroups(p.groups, options.starts)) {
      const lanes = group.sessions.filter(keep);
      if (group.orch && (lanes.length > 0 || keep(group.orch))) units.push({ kind: "group", orch: group.orch, lanes });
      else for (const s of lanes) units.push({ kind: "lane", session: s });
    }
    if (units.length === 0) continue;
    const machines = groupMachines(units, unitPlace).map((g): TreeMachine => ({
      id: machineNodeId(p.person, g.key),
      key: g.key,
      place: g.place,
      units: g.items,
      sessions: g.items.flatMap(unitSessions),
    }));
    people.push({ id: personNodeId(p.person), person: p.person, machines, sessions: machines.flatMap((m) => m.sessions) });
  }
  return { people, sessions: people.flatMap((p) => p.sessions) };
}

/* ── The folds ──────────────────────────────────────────────────────────── */

/**
 * The folds of the whole map. `base` is the state of each parent node that the
 * member did not touch, and `flip` holds the nodes that differ from it. So
 * "Collapse all" and "Expand all" store no list of every node.
 */
export interface TreeFolds {
  base: "open" | "folded";
  flip: ReadonlySet<string>;
}

export const OPEN_TREE: TreeFolds = { base: "open", flip: new Set() };
/** "Collapse all": every person folds, so the map shows the people and their rollups. */
export const FOLDED_TREE: TreeFolds = { base: "folded", flip: new Set() };

/** True when the node is folded. The root never takes the base: only a click folds it. */
export function isFolded(folds: TreeFolds, id: string): boolean {
  if (id === TREE_ROOT_ID) return folds.flip.has(id);
  return (folds.base === "folded") !== folds.flip.has(id);
}

/** Sets one node to `folded`, and keeps `flip` as short as it can be. */
function setFold(flip: Set<string>, base: TreeFolds["base"], id: string, folded: boolean): void {
  const differs = id === TREE_ROOT_ID ? folded : (base === "folded") !== folded;
  if (differs) flip.add(id);
  else flip.delete(id);
}

/** The fold ids of the parent nodes of the tree under `id`, `id` first. */
export function branchIds(tree: WholeTree, id: string): string[] {
  const ofSession = (s: LensSession): string[] => (s.subs.total > 0 ? [subsNodeId(s.id)] : []);
  const ofUnit = (u: TreeUnit): string[] =>
    u.kind === "group" ? [sessionNodeId(u.orch.id), ...[u.orch, ...u.lanes].flatMap(ofSession)] : ofSession(u.session);
  const ofMachine = (m: TreeMachine): string[] => [m.id, ...m.units.flatMap(ofUnit)];
  const ofPerson = (p: TreePerson): string[] => [p.id, ...p.machines.flatMap(ofMachine)];
  if (id === TREE_ROOT_ID) return [TREE_ROOT_ID, ...tree.people.flatMap(ofPerson)];
  for (const p of tree.people) {
    if (p.id === id) return ofPerson(p);
    for (const m of p.machines) {
      if (m.id === id) return ofMachine(m);
      for (const u of m.units) {
        if (u.kind === "group" && sessionNodeId(u.orch.id) === id) return ofUnit(u);
      }
    }
  }
  return [id];
}

/**
 * The chevron of a node. A click folds or opens that node only. Shift and a
 * click (`deep`) sets the node and every parent node under it the same way.
 */
export function toggleFold(folds: TreeFolds, tree: WholeTree, id: string, deep: boolean): TreeFolds {
  const folded = !isFolded(folds, id);
  const flip = new Set(folds.flip);
  for (const at of deep ? branchIds(tree, id) : [id]) setFold(flip, folds.base, at, folded);
  return { base: folds.base, flip };
}

/** The sessions that a fold of `id` hides: the details of one of them close. */
export function hiddenBy(tree: WholeTree, id: string): ReadonlySet<string> {
  if (id === TREE_ROOT_ID) return new Set(tree.sessions.map((s) => s.id));
  for (const p of tree.people) {
    if (p.id === id) return new Set(p.sessions.map((s) => s.id));
    for (const m of p.machines) {
      if (m.id === id) return new Set(m.sessions.map((s) => s.id));
      for (const u of m.units) {
        if (u.kind === "group" && sessionNodeId(u.orch.id) === id) return new Set(u.lanes.map((s) => s.id));
      }
    }
  }
  return new Set();
}

/* ── The rollups and the counts ─────────────────────────────────────────── */

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

/**
 * The rollup of a folded node: "6 agents · 14 subagents · 1 needs you". A
 * part with no count is left out, except the agents.
 */
export function rollupText(sessions: readonly LensSession[]): string {
  const subs = sessions.reduce((n, s) => n + s.subs.total, 0);
  const need = countStates(sessions).you;
  return [
    plural(sessions.length, "agent", "agents"),
    subs > 0 ? plural(subs, "subagent", "subagents") : "",
    need > 0 ? `${need} ${need === 1 ? "needs" : "need"} you` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The words of a machine: its name, or "Machine not named". */
export function machineLabel(m: Pick<TreeMachine, "key" | "place">): string {
  return m.key === NO_MACHINE_KEY || !m.place.host ? NO_MACHINE_WORD : m.place.host;
}

/** The six counts of the scale strip. */
export interface ScaleCounts {
  people: number;
  machines: number;
  orchestrators: number;
  agents: number;
  subagents: number;
  working: number;
}

/** The counts of the scale strip, of the tree as the member scoped it. */
export function scaleCounts(tree: WholeTree): ScaleCounts {
  const machines = new Set(tree.people.flatMap((p) => p.machines.map((m) => m.key)));
  return {
    people: tree.people.length,
    machines: machines.size,
    orchestrators: tree.people.reduce(
      (n, p) => n + p.machines.reduce((k, m) => k + m.units.filter((u) => u.kind === "group").length, 0),
      0,
    ),
    agents: tree.sessions.length,
    subagents: tree.sessions.reduce((n, s) => n + s.subs.total, 0),
    working: tree.sessions.filter((s) => s.state === "working").length,
  };
}

/** The level that a number of the scale strip opens the map to. */
export type ScaleLevel = "people" | "machines" | "orchestrators" | "agents" | "subagents";

/**
 * The folds that open the map down to one level and fold what is under it. A
 * click on "4 machines" shows the people and their machines, each folded with
 * its rollup. "Subagents" opens every level.
 */
export function foldsToLevel(tree: WholeTree, level: ScaleLevel): TreeFolds {
  if (level === "subagents") return OPEN_TREE;
  const fold = new Set<string>();
  for (const p of tree.people) {
    if (level === "people") fold.add(p.id);
    for (const m of p.machines) {
      if (level === "machines") fold.add(m.id);
      for (const u of m.units) {
        if (u.kind === "group" && level === "orchestrators") fold.add(sessionNodeId(u.orch.id));
        for (const s of unitSessions(u)) if (s.subs.total > 0) fold.add(subsNodeId(s.id));
      }
    }
  }
  return { base: "open", flip: fold };
}

/**
 * How many nodes the tree draws with every level open: the root, the people,
 * the machines, the sessions and the sub-agent rows (`subs`, or the count of
 * the read). Past `WHOLE_NODES_MAX` the done sessions stay folded.
 */
export function treeNodeCount(tree: WholeTree, subs?: ReadonlyMap<string, readonly SubRow[]> | null): number {
  let n = 1;
  for (const p of tree.people) n += 1 + p.machines.length;
  for (const s of tree.sessions) n += 1 + (subs?.get(s.id)?.length ?? s.subs.total);
  return n;
}

/* ── Find ───────────────────────────────────────────────────────────────── */

export interface FindPath {
  /** The sessions that match. */
  matches: ReadonlySet<string>;
  /** The fold ids on the way to each match: each opens, whatever the folds. */
  open: ReadonlySet<string>;
}

/**
 * Find on the whole map opens the path to each match and dims the rest. It
 * removes no node. A session that matches by a sub-agent name opens its rows.
 */
export function findPath(tree: WholeTree, find: string, nameOf: (email: string) => string): FindPath | null {
  if (!find.trim()) return null;
  const matches = new Set<string>();
  const open = new Set<string>();
  for (const p of tree.people) {
    for (const m of p.machines) {
      for (const u of m.units) {
        for (const s of unitSessions(u)) {
          if (!matchesFind(s, find, nameOf(s.person))) continue;
          matches.add(s.id);
          open.add(TREE_ROOT_ID).add(p.id).add(m.id);
          if (u.kind === "group" && s.id !== u.orch.id) open.add(sessionNodeId(u.orch.id));
          if (s.subs.total > 0) open.add(subsNodeId(s.id));
        }
      }
    }
  }
  return { matches, open };
}

/** True when the node is folded on the map: by the member, unless a find opens it. */
export function foldedOnMap(folds: TreeFolds, path: FindPath | null, id: string): boolean {
  return isFolded(folds, id) && !(path?.open.has(id) ?? false);
}

/** The fold ids on the way to one session: the root, its person, its machine and its orchestrator. */
export function pathTo(tree: WholeTree, sessionId: string): string[] {
  for (const p of tree.people) {
    for (const m of p.machines) {
      for (const u of m.units) {
        if (u.kind === "lane" && u.session.id === sessionId) return [TREE_ROOT_ID, p.id, m.id];
        if (u.kind !== "group") continue;
        if (u.orch.id === sessionId) return [TREE_ROOT_ID, p.id, m.id];
        if (u.lanes.some((s) => s.id === sessionId)) return [TREE_ROOT_ID, p.id, m.id, sessionNodeId(u.orch.id)];
      }
    }
  }
  return [];
}

/** Opens each node of `ids`, and keeps every other fold. */
export function openAll(folds: TreeFolds, ids: readonly string[]): TreeFolds {
  const flip = new Set(folds.flip);
  for (const id of ids) setFold(flip, folds.base, id, false);
  return { base: folds.base, flip };
}
