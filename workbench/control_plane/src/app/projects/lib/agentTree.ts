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
import { type DownRow, type JobRow, DOWN_ROWS_MAX, capRows, isJobRow, jobWords } from "./agentDownstream";
import { NO_MACHINE_KEY, TOPOLOGIES, type Topology, groupMachines } from "./agentMap";
import { type Place } from "./agentPlace";
import {
  type LensModel,
  type LensSession,
  type SubRow,
  countStates,
  hasDown,
  jobTally,
  matchesFind,
} from "./agentLenses";
import { type EndedFold, orderGroups, peopleOrder, personNodeId, sessionNodeId } from "./agentScale";
import { type Team, teamOf } from "./agentTeams";

/** The id of the root node. The same id as `ROOT_ID` of `agentGraph.ts`. */
export const TREE_ROOT_ID = "root";
/** Past this many nodes, the done sessions stay folded (AMR-7 rule 7). */
export const WHOLE_NODES_MAX = 1500;
/** The words of a machine with no name. */
export const NO_MACHINE_WORD = "Machine not named";

export const machineNodeId = (person: string, key: string): string => `m:${person}|${key}`;
/** The fold of the sub-agent and job rows of one session (AMR-6). The card id stays `s:<id>`. */
export const subsNodeId = (sessionId: string): string => `u:${sessionId}`;

/** One orchestrator and its lanes, or one lane with no orchestrator. */
export type TreeUnit =
  /** AMR-8: `all` is the whole group before the filters, so a filter never changes its topology. */
  | { kind: "group"; orch: LensSession; lanes: LensSession[]; all?: LensSession[] }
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
 * AMR-8 (task 4209). The team of one unit of the tree: an orchestrator and its
 * lanes, or a team of one (`teamOf`). `null` when the unit is no team.
 */
export function unitTeam(unit: TreeUnit): Team | null {
  return unit.kind === "group" ? teamOf(unit.orch, unit.lanes, unit.all ?? unit.lanes) : teamOf(unit.session, []);
}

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
      if (group.orch && (lanes.length > 0 || keep(group.orch))) units.push({ kind: "group", orch: group.orch, lanes, all: group.sessions });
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
  // Delete first, so a fold made again moves to the end: the newest come last.
  flip.delete(id);
  if (differs) flip.add(id);
}

/** The fold ids of the parent nodes of the tree under `id`, `id` first. */
export function branchIds(tree: WholeTree, id: string): string[] {
  const ofSession = (s: LensSession): string[] => (hasDown(s) ? [subsNodeId(s.id)] : []);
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
 * The parts of the rollup of a folded node, in order: "1 needs you" first, so
 * no cut ever hides it, then "2 machines", "12 agents", "20 subagents" and "3
 * working". A part with no count is left out, except the agents. `machines` is
 * given for a person only.
 */
export function rollupParts(sessions: readonly LensSession[], opts: { machines?: number } = {}): string[] {
  const subs = sessions.reduce((n, s) => n + s.subs.total, 0);
  const counts = countStates(sessions);
  const machines = opts.machines ?? 0;
  return [
    counts.you > 0 ? needsYouPart(counts.you) : "",
    machines > 0 ? plural(machines, "machine", "machines") : "",
    plural(sessions.length, "agent", "agents"),
    subs > 0 ? plural(subs, "subagent", "subagents") : "",
    counts.working > 0 ? `${counts.working} working` : "",
  ].filter(Boolean);
}

/** "1 needs you", "3 need you": the part of a rollup that a view draws in the warning tone. */
export function needsYouPart(n: number): string {
  return `${n} ${n === 1 ? "needs" : "need"} you`;
}

/** True when a part of a rollup is the "needs you" part. */
export const isNeedsYou = (part: string): boolean => / needs? you$/.test(part);

/** The rollup of a folded node: "1 needs you · 2 machines · 12 agents · 20 subagents · 3 working". */
export function rollupText(sessions: readonly LensSession[], opts: { machines?: number } = {}): string {
  return rollupParts(sessions, opts).join(" · ");
}

/**
 * The rollup of an agent whose sub-agent rows are folded: "20 subagents · 3
 * working · 1 failed". Its parts with no count are left out. AMR-6: the jobs
 * follow, "1 job running · 1 failed", and an agent with jobs and no sub-agent
 * leaves out "0 subagents".
 */
export function agentRollupParts(s: Pick<LensSession, "subs"> & Partial<Pick<LensSession, "jobs" | "jobRows">>): string[] {
  const { total, working, failed } = s.subs;
  const jobs = jobWords(jobTally({ jobs: s.jobs ?? null, jobRows: s.jobRows ?? [] }));
  return [
    total > 0 || !jobs ? plural(total, "subagent", "subagents") : "",
    working > 0 ? `${working} working` : "",
    failed > 0 ? `${failed} failed` : "",
    jobs,
  ].filter(Boolean);
}

/** The words of a machine: its name, or "Machine not named". */
export function machineLabel(m: Pick<TreeMachine, "key" | "place">): string {
  return m.key === NO_MACHINE_KEY || !m.place.host ? NO_MACHINE_WORD : m.place.host;
}

/** The counts of the scale strip. */
export interface ScaleCounts {
  people: number;
  /** One for each machine node that the canvas draws, one for each (person, machine). Never "Machine not named". */
  machines: number;
  /** The "Machine not named" groups, one for each person who has one. They are not machines. */
  unnamed: number;
  orchestrators: number;
  agents: number;
  subagents: number;
  working: number;
}

/** The counts of the scale strip, of the tree as the member scoped it: what the canvas draws. */
export function scaleCounts(tree: WholeTree): ScaleCounts {
  const groups = tree.people.flatMap((p) => p.machines);
  return {
    people: tree.people.length,
    machines: groups.filter((m) => m.key !== NO_MACHINE_KEY).length,
    unnamed: groups.filter((m) => m.key === NO_MACHINE_KEY).length,
    orchestrators: groups.reduce((k, m) => k + m.units.filter((u) => u.kind === "group").length, 0),
    agents: tree.sessions.length,
    subagents: tree.sessions.reduce((n, s) => n + s.subs.total, 0),
    working: tree.sessions.filter((s) => s.state === "working").length,
  };
}

/** AMR-8. How many teams of one topology the tree holds, and how many of them the map inferred. */
export interface TopologyCount {
  topology: Topology;
  teams: number;
  inferred: number;
}

/**
 * AMR-8 (task 4209). The teams of the tree by topology, in the order of
 * `TOPOLOGIES`. A topology with no team is left out. A nested sub-team of a
 * hierarchy is part of its team, so it counts no team of its own.
 */
export function topologyCounts(tree: WholeTree): TopologyCount[] {
  const by = new Map<Topology, TopologyCount>();
  for (const unit of tree.people.flatMap((p) => p.machines).flatMap((m) => m.units)) {
    const team = unitTeam(unit);
    if (!team) continue;
    const c = by.get(team.topology) ?? { topology: team.topology, teams: 0, inferred: 0 };
    c.teams += 1;
    if (team.inferred) c.inferred += 1;
    by.set(team.topology, c);
  }
  return TOPOLOGIES.flatMap((t) => (by.has(t) ? [by.get(t)!] : []));
}

/**
 * AMR-8. The topology counts of the scale group. They read the tree of the
 * scope and the ended fold, before the station filter, "working now" and a
 * topology count narrow it. So each count stays on the strip, and a member
 * can pick another topology while one is on.
 */
export function scopeTopologyCounts(model: LensModel, options: Omit<TreeOptions, "only">): TopologyCount[] {
  return topologyCounts(wholeTree(model, { ...options, only: null }));
}

/** AMR-8. The sessions of the teams of one topology: a count of the scale group narrows the map to them. */
export function topologySessions(tree: WholeTree, topology: Topology): ReadonlySet<string> {
  const out = new Set<string>();
  for (const unit of tree.people.flatMap((p) => p.machines).flatMap((m) => m.units)) {
    const team = unitTeam(unit);
    if (team?.topology === topology) for (const s of team.members) out.add(s.id);
  }
  return out;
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
        for (const s of unitSessions(u)) if (hasDown(s)) fold.add(subsNodeId(s.id));
      }
    }
  }
  return { base: "open", flip: fold };
}

/**
 * How many nodes the tree draws with every level open: the root, the people,
 * the machines, the sessions and the child rows (`subs`, or the count of the
 * read). AMR-6: a card draws at most `DOWN_ROWS_MAX` rows and one "+N more".
 * Past `WHOLE_NODES_MAX` the done sessions stay folded.
 */
export function treeNodeCount(tree: WholeTree, subs?: ReadonlyMap<string, readonly DownRow[]> | null): number {
  let n = 1;
  for (const p of tree.people) n += 1 + p.machines.length;
  for (const s of tree.sessions) {
    const held = subs?.get(s.id)?.length ?? s.subs.total + s.jobRows.length;
    n += 1 + Math.min(held, DOWN_ROWS_MAX + 1);
  }
  return n;
}

/**
 * AMR-6 (task 4205). The rows that one card draws on the whole map, and the
 * count of "+N more": at most `DOWN_ROWS_MAX`, the most urgent first. "+N"
 * also counts the sub-agents that the caps of the read did not send. `rows`
 * is the entry of the read for the card, in the order of `downRows`.
 */
export function cardRows(s: Pick<LensSession, "subs">, rows: readonly DownRow[]): { shown: DownRow[]; more: number } {
  const sentSubs = rows.filter((r) => !isJobRow(r)).length;
  return capRows(rows, Math.max(s.subs.total - sentSubs, 0));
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
          if (hasDown(s)) open.add(subsNodeId(s.id));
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

/* ── The phone outline (§3.12.13 item 10) ───────────────────────────────── */

/** One row of the phone outline. `depth` 0 is a person, 4 is a sub-agent or a job. */
export type OutlineRow = {
  /** The fold id of the row, or the row id of a sub-agent. */
  id: string;
  depth: number;
  /** `quiet` for an idle or done agent, `miss` for a row that a find dims. */
  fade?: "quiet" | "miss";
} & (
  /** `machines`: the machines of the person, so its rollup reads as on the canvas. */
  | { kind: "person"; person: string; sessions: LensSession[]; machines: number; folded: boolean }
  | { kind: "machine"; label: string; place: Place; sessions: LensSession[]; folded: boolean }
  /**
   * The chevron folds its lanes. Its own sub-agents are a count on the row; its sheet lists them.
   * AMR-8: `team` is the team that it leads. The row is the level of the team and shows its chip.
   */
  | { kind: "orch"; session: LensSession; lanes: LensSession[]; folded: boolean; team?: Team }
  /** `folded`: its sub-agent rows. `null` when it has none, so it has no chevron. AMR-8: `team`, a team of one. */
  | { kind: "agent"; session: LensSession; folded: boolean | null; team?: Team }
  | { kind: "sub"; session: LensSession; row: SubRow }
  /** AMR-6: one external job of the agent, on one line. */
  | { kind: "job"; session: LensSession; row: JobRow }
  /**
   * The sub-agent rows that the read did not send: `count` of them past the
   * caps, `null` while the read loads. `failed`: the read did not load them.
   */
  | { kind: "subrest"; session: LensSession; count: number | null; failed?: boolean }
);

/**
 * The rows of the phone outline: the same levels as the whole map (person,
 * machine, orchestrator, agent, sub-agent), the same folds (`TreeFolds`) and
 * the same find path. A folded row keeps its place and hides what is under it.
 * A find opens the path to each match and dims the rest.
 */
export function outlineRows(
  tree: WholeTree,
  folds: TreeFolds,
  options: {
    find?: string;
    nameOf?: (email: string) => string;
    /**
     * The rows of a good tree read, sub-agents and jobs in the order of
     * `downRows`. A session with no entry got none from the caps. `null`: loading.
     */
    subs?: ReadonlyMap<string, readonly DownRow[]> | null;
    /** The answer is not a tree: the rows did not load. */
    failed?: boolean;
  } = {},
): OutlineRow[] {
  const path = findPath(tree, options.find ?? "", options.nameOf ?? ((e) => e));
  const folded = (id: string) => foldedOnMap(folds, path, id);
  const miss = (id: string) => (path && !path.open.has(id) && !path.matches.has(id) ? ("miss" as const) : undefined);
  const fadeOf = (s: LensSession) =>
    path ? (path.matches.has(s.id) ? undefined : ("miss" as const)) : s.state === "idle" || s.state === "done" ? ("quiet" as const) : undefined;
  const out: OutlineRow[] = [];
  const withFade = <R extends OutlineRow>(row: R, fade: OutlineRow["fade"]): R => (fade ? { ...row, fade } : row);
  const agentRows = (s: LensSession, depth: number, team: Team | null = null) => {
    const sid = subsNodeId(s.id);
    const subsFolded = hasDown(s) ? folded(sid) : null;
    out.push(
      withFade({ id: sessionNodeId(s.id), depth, kind: "agent", session: s, folded: subsFolded, ...(team ? { team } : {}) }, fadeOf(s)),
    );
    if (subsFolded !== false) return;
    if (options.failed || !options.subs) {
      out.push({ id: `u:${s.id}:rest`, depth: depth + 1, kind: "subrest", session: s, count: null, ...(options.failed ? { failed: true } : {}) });
      return;
    }
    // AMR-6: the rows of the canvas card, at most 8, then "+N more".
    const { shown, more } = cardRows(s, options.subs.get(s.id) ?? []);
    for (const r of shown) {
      const id = `u:${s.id}:${r.id}`;
      out.push(
        withFade(
          isJobRow(r)
            ? { id, depth: depth + 1, kind: "job", session: s, row: r }
            : { id, depth: depth + 1, kind: "sub", session: s, row: r },
          fadeOf(s),
        ),
      );
    }
    if (more > 0) out.push({ id: `u:${s.id}:rest`, depth: depth + 1, kind: "subrest", session: s, count: more });
  };
  for (const p of tree.people) {
    const pFolded = folded(p.id);
    out.push(
      withFade({ id: p.id, depth: 0, kind: "person", person: p.person, sessions: p.sessions, machines: p.machines.length, folded: pFolded }, miss(p.id)),
    );
    if (pFolded) continue;
    for (const m of p.machines) {
      const mFolded = folded(m.id);
      out.push(withFade({ id: m.id, depth: 1, kind: "machine", label: machineLabel(m), place: m.place, sessions: m.sessions, folded: mFolded }, miss(m.id)));
      if (mFolded) continue;
      for (const u of m.units) {
        // AMR-8: a team is one level, with its topology chip, and its lanes in the order of its frame.
        const team = unitTeam(u);
        if (u.kind === "lane") {
          agentRows(u.session, 2, team);
          continue;
        }
        const oid = sessionNodeId(u.orch.id);
        const oFolded = u.lanes.length > 0 && folded(oid);
        out.push(
          withFade(
            { id: oid, depth: 2, kind: "orch", session: u.orch, lanes: u.lanes, folded: oFolded, ...(team ? { team } : {}) },
            fadeOf(u.orch),
          ),
        );
        if (oFolded) continue;
        for (const s of team?.lanes ?? u.lanes) agentRows(s, 3);
      }
    }
  }
  return out;
}

/**
 * The sessions that draw a card under `folds`: each one whose way is open. The
 * one rule of the map (`foldedOnMap`): a find opens the way to each match.
 */
export function drawnSessionIds(tree: WholeTree, folds: TreeFolds, path: FindPath | null = null): ReadonlySet<string> {
  const out = new Set<string>();
  const folded = (id: string) => foldedOnMap(folds, path, id);
  if (folded(TREE_ROOT_ID)) return out;
  for (const p of tree.people) {
    if (folded(p.id)) continue;
    for (const m of p.machines) {
      if (folded(m.id)) continue;
      for (const u of m.units) {
        if (u.kind === "lane") {
          out.add(u.session.id);
          continue;
        }
        out.add(u.orch.id);
        if (!folded(sessionNodeId(u.orch.id))) for (const s of u.lanes) out.add(s.id);
      }
    }
  }
  return out;
}

/**
 * The folds to keep: only the ids of nodes that `valid` holds (the nodes of
 * the whole tree of the read), and at most `max` of them, the NEWEST first.
 * `flip` keeps the order in which the member made the folds.
 */
export function pruneFolds(folds: TreeFolds, valid: ReadonlySet<string> | null, max: number): TreeFolds {
  const kept = [...folds.flip].filter((id) => !valid || valid.has(id));
  return { base: folds.base, flip: new Set(kept.slice(Math.max(kept.length - max, 0))) };
}

/** Every fold id of the whole tree of a model, whatever the scope and the ended fold. */
export function treeFoldIds(model: LensModel): ReadonlySet<string> {
  return new Set(branchIds(wholeTree(model, { person: "", ended: { ids: new Set(), open: true } }), TREE_ROOT_ID));
}
