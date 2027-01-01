/**
 * The Agents view · the whole map (WS-MCP AMR-7, task 4208,
 * `agent_coordination.md` §3.12.13).
 *
 * With Active or All set to All, the map draws every level open: the person,
 * the orchestrator, the agent and its sub-agents. A click on a
 * node never changes the scope. Each parent node folds in place with its
 * chevron, and a folded node keeps its place and shows its rollup. This file
 * holds the pure rules: the tree, the folds, the rollups, the scale counts and
 * the find path. It draws nothing and it reads nothing, so a vitest proves
 * each rule (fence: `agentTree.test.ts`). `layoutGraph` places the tree.
 *
 * AMR-20 (task 4374): with `byMachine` absent or false, the tree has no
 * machine level. The host chip on each card names its machine. With
 * `byMachine`, the machine level stands between the person and the
 * orchestrator. AMR-20d (task 4597, owner, 2026-11-30): the view passes the
 * choice of the member, which is ON by default (`DEFAULT_BY_MACHINE` in
 * `agentMapLayout.ts`). So the map shows the machine level by default. The
 * owner amended it the same day: each agent stands under the machine of its
 * OWN host (`hostUnits`), and a team spanning machines draws no frame
 * (`unitFramed`).
 *
 * ⚠️ The machine level reuses THE machine grouping (`groupMachines` in
 * `agentMap.ts`), the one of "Group by machine". It adds no second grouping.
 *
 * AMR-20c (task 4418): here one machine is one host name (`BY_HOST_NAME`), so
 * a name has one node, one count and one card. A machine count is not a count
 * of machine nodes. It is the distinct named hosts of the sessions
 * (`namedMachines`), so a lane on another host counts too. The strip, its
 * Health line, the person rollup, the phone outline row and the details of a
 * person all read that one helper.
 */
import { type DownRow, type JobRow, DOWN_ROWS_MAX, capRows, isJobRow, jobWords } from "./agentDownstream";
import { BY_HOST_NAME, NO_MACHINE_KEY, TOPOLOGIES, type Topology, groupMachines, hostNameKey, namePlace } from "./agentMap";
import { type Place, hostKindIcon } from "./agentPlace";
import {
  type LensModel,
  type LensSession,
  type SubRow,
  countStates,
  stoppedCount,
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
/**
 * AMR-20d (task 4597). How to fix "Machine not named", in plain words, for
 * `agents` agents. The tip and the spoken label of its node, its machine card,
 * its outline row and the host chip of one card show it. The MCP takes `host` on `claim_task` and `start_agent_run` today
 * (`_CLAIM_INPUT` and `_START_INPUT` in `agent_edge/tools.py`).
 */
export function noMachineHint(agents: number): string {
  return agents === 1
    ? "This agent sent no machine name. To fix it, the agent sends its machine name as host when it calls claim_task."
    : "These agents sent no machine name. To fix it, each agent sends its machine name as host when it calls claim_task.";
}
/** AMR-20d. The hint for more than one agent (`noMachineHint`). */
export const NO_MACHINE_HINT = noMachineHint(2);

/** AMR-20d. True for the machine of the sessions that sent no host name ("Machine not named"). */
export const machineUnnamed = (place: { host?: string | null }): boolean => !(place.host ?? "").trim();

export const machineNodeId = (person: string, key: string): string => `m:${person}|${key}`;
/** The fold of the sub-agent and job rows of one session (AMR-6). The card id stays `s:<id>`. */
export const subsNodeId = (sessionId: string): string => `u:${sessionId}`;

/** One orchestrator and its lanes, or one lane with no orchestrator. */
export type TreeUnit =
  /**
   * AMR-8: `all` is the whole group before the filters, so a filter never changes its topology.
   * AMR-20d: with "Group by machine", `lanes` are the lanes on the host of the
   * orchestrator, and `apart` the drawn lanes of the group that stand under
   * another machine node. A group with `apart` draws no team frame.
   */
  | { kind: "group"; orch: LensSession; lanes: LensSession[]; all?: LensSession[]; apart?: LensSession[] }
  /** AMR-20d: `of` is the orchestrator of a lane that stands apart from it, under the machine of its own host. */
  | { kind: "lane"; session: LensSession; of?: LensSession };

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
  /** The machines of "Group by machine": one for each machine that a unit of the person stands on. */
  machines: TreeMachine[];
  /** AMR-20: the units in the order of the map, for the tree with no machine level. */
  units: TreeUnit[];
  sessions: LensSession[];
}

export interface WholeTree {
  people: TreePerson[];
  /** Every session of the tree, in the order of the tree. */
  sessions: LensSession[];
  /** AMR-20: "Group by machine" is on, so a machine node stands under each person. */
  byMachine: boolean;
}

/**
 * AMR-20. One level under a person: a machine node with "Group by machine", or
 * else one branch with no node (`id` and `machine` are `null`).
 */
export interface TreeBranch {
  id: string | null;
  machine: TreeMachine | null;
  units: TreeUnit[];
  sessions: LensSession[];
}

/** AMR-20. The branches under one person: its machines with "Group by machine", else one branch with no node. */
export function branchesOf(tree: Pick<WholeTree, "byMachine">, p: TreePerson): TreeBranch[] {
  if (tree.byMachine) return p.machines.map((m) => ({ id: m.id, machine: m, units: m.units, sessions: m.sessions }));
  return [{ id: null, machine: null, units: p.units, sessions: p.sessions }];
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
  /**
   * AMR-20: "Group by machine". Absent or false: the tree has no machine level.
   * AMR-20d: the view passes the member's choice, ON by default.
   */
  byMachine?: boolean;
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
  if (unit.kind === "lane") return unit.of ? null : teamOf(unit.session, []);
  const lanes = unit.apart?.length ? [...unit.lanes, ...unit.apart] : unit.lanes;
  return teamOf(unit.orch, lanes, unit.all ?? lanes);
}

/**
 * AMR-20d (task 4597). True when a unit draws a team frame: a team whose
 * members all stand under one machine node. A team that spans machines draws
 * no frame, because a frame must never enclose a card of another machine nor
 * claim a member that it does not enclose. Its lines and its chips stay.
 */
export function unitFramed(unit: TreeUnit): boolean {
  return unit.kind === "group" ? !unit.apart?.length : !unit.of;
}

/** AMR-20d. A team whose lanes stand under more than one machine node, and so draws no frame. */
export interface TeamSpread {
  team: Team;
  /** The members under the machine node of its orchestrator, the orchestrator too. So `here` and `elsewhere` add up to the team. */
  here: number;
  /** The lanes under other machine nodes. */
  elsewhere: number;
}

/** AMR-20d. The spread of the team that `orchId` leads, with "Group by machine". `null` when it draws its frame or is no team. */
export function teamSpread(tree: WholeTree, orchId: string): TeamSpread | null {
  if (!tree.byMachine) return null;
  for (const p of tree.people) {
    for (const m of p.machines) {
      for (const u of m.units) {
        if (u.kind !== "group" || u.orch.id !== orchId || !u.apart?.length) continue;
        const team = unitTeam(u);
        return team ? { team, here: u.lanes.length + 1, elsewhere: u.apart.length } : null;
      }
    }
  }
  return null;
}

/**
 * AMR-20d (task 4597, owner, 2026-11-30). The units of one person with "Group
 * by machine": each session stands under the machine of its OWN host. An
 * orchestrator keeps the lanes on its host. A lane on another host, or with no
 * host name, leaves the group and becomes a lane unit with `of`. It keeps its
 * place in the order of the map, right after its group.
 */
function hostUnits(units: readonly TreeUnit[]): TreeUnit[] {
  const out: TreeUnit[] = [];
  for (const unit of units) {
    if (unit.kind === "lane") {
      out.push(unit);
      continue;
    }
    const home = hostNameKey(unit.orch.host);
    const lanes = unit.lanes.filter((s) => hostNameKey(s.host) === home);
    const apart = unit.lanes.filter((s) => hostNameKey(s.host) !== home);
    out.push(apart.length > 0 ? { ...unit, lanes, apart } : unit);
    for (const s of apart) out.push({ kind: "lane", session: s, of: unit.orch });
  }
  return out;
}

/**
 * The whole tree: each person, the orchestrators and the lanes. AMR-20: by
 * default an orchestrator and a lane with no orchestrator hang from the person,
 * and each card names its own machine with its host chip. With "Group by
 * machine", the machines of each person stand between. AMR-20d: every session
 * stands under the machine of its OWN host (`hostUnits`). An orchestrator holds
 * the lanes on its host. A lane on another host stands under that machine, and
 * a lane with no host name under the one "Machine not named" node of the
 * person. Its dispatch line still joins it to its orchestrator. The people and
 * the groups keep the order of the map (decision G4).
 */
export function wholeTree(model: LensModel, options: TreeOptions): WholeTree {
  const only = options.only ?? null;
  const ended = options.ended ?? null;
  const keep = (s: LensSession): boolean =>
    s.id === options.pin || ((!only || only.has(s.id)) && !(ended && !ended.open && ended.ids.has(s.id)));
  const people: TreePerson[] = [];
  // AMR-20c: the kind and the source of a machine read every session of its name
  // on the map, as the machine card does. So no node reads "checked" while one
  // of them only reports the name.
  const places = new Map(namedMachines(model.sessions).named.map((m) => [m.key, m.place]));
  for (const p of peopleOrder(model, options.me ?? "")) {
    if (options.person && p.person !== options.person) continue;
    const units: TreeUnit[] = [];
    for (const group of orderGroups(p.groups, options.starts)) {
      const lanes = group.sessions.filter(keep);
      if (group.orch && (lanes.length > 0 || keep(group.orch))) units.push({ kind: "group", orch: group.orch, lanes, all: group.sessions });
      else for (const s of lanes) units.push({ kind: "lane", session: s });
    }
    if (units.length === 0) continue;
    // AMR-20d: each session stands under the machine of its own host.
    const machines = groupMachines(hostUnits(units), unitPlace, undefined, BY_HOST_NAME).map((g): TreeMachine => ({
      id: machineNodeId(p.person, g.key),
      key: g.key,
      // The unnamed group has no entry: its place says nothing.
      place: places.get(g.key) ?? g.place,
      units: g.items,
      sessions: g.items.flatMap(unitSessions),
    }));
    const byMachine = options.byMachine === true;
    const sessions = byMachine ? machines.flatMap((m) => m.sessions) : units.flatMap(unitSessions);
    people.push({ id: personNodeId(p.person), person: p.person, machines, units, sessions });
  }
  return { people, sessions: people.flatMap((p) => p.sessions), byMachine: options.byMachine === true };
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
  const ofBranch = (b: TreeBranch): string[] => [...(b.id ? [b.id] : []), ...b.units.flatMap(ofUnit)];
  const ofPerson = (p: TreePerson): string[] => [p.id, ...branchesOf(tree, p).flatMap(ofBranch)];
  if (id === TREE_ROOT_ID) return [TREE_ROOT_ID, ...tree.people.flatMap(ofPerson)];
  for (const p of tree.people) {
    if (p.id === id) return ofPerson(p);
    for (const m of branchesOf(tree, p)) {
      if (m.id === id) return ofBranch(m);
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
    for (const m of branchesOf(tree, p)) {
      if (m.id !== null && m.id === id) return new Set(m.sessions.map((s) => s.id));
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
    counts.stopped ? stoppedCount(counts.stopped) : "",
  ].filter(Boolean);
}

/**
 * AMR-22 (task 4781). The words at the foot of a folded person card of the
 * whole map: "2 machines" and "250 subagents". The lines above already say the
 * agents, who needs you and who works, so the foot does not repeat them and no
 * cut hides a part. The title of the foot holds the full rollup.
 */
export function personFootParts(sessions: readonly LensSession[], opts: { machines?: number } = {}): string[] {
  const subs = sessions.reduce((n, s) => n + s.subs.total, 0);
  const machines = opts.machines ?? 0;
  return [machines > 0 ? plural(machines, "machine", "machines") : "", plural(subs, "subagent", "subagents")].filter(Boolean);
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

/** AMR-20c. The place fields of a session that name its machine. */
type OnMachine = Pick<LensSession, "host" | "hostKind" | "hostSource">;

const placeOfSession = (s: OnMachine) => ({ host: s.host, kind: s.hostKind, source: s.hostSource });

/** AMR-20c. The kind and the source of the machine that `sessions` name (`namePlace`). */
export function machinePlace(sessions: readonly OnMachine[]): Place {
  return namePlace(sessions.map(placeOfSession));
}

/** AMR-20c. One named machine, and the sessions on it. */
export interface NamedMachine<S> {
  /** The key of its name (`hostNameKey`). */
  key: string;
  host: string;
  place: Place;
  sessions: S[];
}

/**
 * AMR-20c (task 4418, a delegated decision of metorite-78, 2026-11-30). THE
 * machines of a set of sessions: one for each distinct host name, trimmed and
 * in any case. The kind and the source only choose the icon and the tip. A
 * session with no host name is on no machine, also when it reports a kind: it
 * goes in `unnamed`.
 */
export function namedMachines<S extends OnMachine>(sessions: readonly S[]): { named: NamedMachine<S>[]; unnamed: S[] } {
  const groups = groupMachines(sessions, placeOfSession, undefined, BY_HOST_NAME);
  const named = groups.flatMap((g): NamedMachine<S>[] =>
    g.place.host ? [{ key: g.key, host: g.place.host, place: g.place, sessions: g.items }] : [],
  );
  return { named, unnamed: groups.find((g) => g.key === NO_MACHINE_KEY)?.items ?? [] };
}

/**
 * THE count of machines, for the scale strip and the person rollup alike
 * (§3.12.13 rules 3 and 5): the distinct named hosts (`namedMachines`).
 * `unnamed` counts the agents with no machine named. They are on no machine.
 */
export function machineCount(sessions: readonly OnMachine[]): { machines: number; unnamed: number } {
  const { named, unnamed } = namedMachines(sessions);
  return { machines: named.length, unnamed: unnamed.length };
}

/** AMR-20. The words of the tip of a machine count when some agents have no machine named. */
export const UNNAMED_TIP_WORDS = "and agents with no machine named";

/**
 * AMR-20. The tip of the machine part of a person rollup: "3 machines, and
 * agents with no machine named". `undefined` when each agent names its machine.
 */
export function machinesTip(count: { machines: number; unnamed: number }): string | undefined {
  return count.unnamed > 0 ? `${plural(count.machines, "machine", "machines")}, ${UNNAMED_TIP_WORDS}` : undefined;
}

/** The counts of the scale strip. */
export interface ScaleCounts {
  people: number;
  /** AMR-20c: the distinct named hosts of the sessions. A host of two people counts once. */
  machines: number;
  /** The agents with no machine named. They are on no machine. */
  unnamed: number;
  orchestrators: number;
  agents: number;
  subagents: number;
  working: number;
}

/** The counts of the scale strip, of the tree as the member scoped it: what the canvas draws. */
export function scaleCounts(tree: WholeTree): ScaleCounts {
  // AMR-20c: the hosts of the sessions, so "Group by machine" changes no count.
  const { machines, unnamed } = machineCount(tree.sessions);
  return {
    people: tree.people.length,
    machines,
    unnamed,
    orchestrators: tree.people.reduce((k, p) => k + p.units.filter((u) => u.kind === "group").length, 0),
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
  for (const unit of tree.people.flatMap((p) => p.units)) {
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
  for (const unit of tree.people.flatMap((p) => p.units)) {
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
 * its rollup: the view turns "Group by machine" on first (AMR-20), so `tree`
 * has its machine level. "Subagents" opens every level.
 */
export function foldsToLevel(tree: WholeTree, level: ScaleLevel): TreeFolds {
  if (level === "subagents") return OPEN_TREE;
  const fold = new Set<string>();
  for (const p of tree.people) {
    if (level === "people") fold.add(p.id);
    for (const m of branchesOf(tree, p)) {
      if (level === "machines" && m.id) fold.add(m.id);
      for (const u of m.units) {
        if (u.kind === "group" && level === "orchestrators") fold.add(sessionNodeId(u.orch.id));
        for (const s of unitSessions(u)) if (hasDown(s)) fold.add(subsNodeId(s.id));
      }
    }
  }
  return { base: "open", flip: fold };
}

/**
 * AMR-20 (task 4374). What a level number of the scale group does: "N
 * machines" turns "Group by machine" on, so the machine level that it opens to
 * draws. Every other level keeps the switch as it is. Returns the switch, the
 * tree under it, and the folds that open the map down to the level.
 */
export function openToLevel(
  model: LensModel,
  options: TreeOptions,
  level: ScaleLevel,
): { byMachine: boolean; tree: WholeTree; folds: TreeFolds } {
  const byMachine = level === "machines" ? true : options.byMachine === true;
  const tree = wholeTree(model, { ...options, byMachine });
  return { byMachine, tree, folds: foldsToLevel(tree, level) };
}

/**
 * How many nodes the tree draws with every level open: the root, the people,
 * the machines (with "Group by machine" only), the sessions and the child rows (`subs`, or the count of the
 * read). AMR-6: a card draws at most `DOWN_ROWS_MAX` rows and one "+N more".
 * Past `WHOLE_NODES_MAX` the done sessions stay folded.
 */
export function treeNodeCount(tree: WholeTree, subs?: ReadonlyMap<string, readonly DownRow[]> | null): number {
  let n = 1;
  for (const p of tree.people) n += 1 + (tree.byMachine ? p.machines.length : 0);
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
    for (const m of branchesOf(tree, p)) {
      for (const u of m.units) {
        for (const s of unitSessions(u)) {
          if (!matchesFind(s, find, nameOf(s.person))) continue;
          matches.add(s.id);
          open.add(TREE_ROOT_ID).add(p.id);
          if (m.id) open.add(m.id);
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

/** The fold ids on the way to one session: the root, its person, its machine (when grouped) and its orchestrator. */
export function pathTo(tree: WholeTree, sessionId: string): string[] {
  for (const p of tree.people) {
    for (const m of branchesOf(tree, p)) {
      const way = [TREE_ROOT_ID, p.id, ...(m.id ? [m.id] : [])];
      for (const u of m.units) {
        if (u.kind === "lane" && u.session.id === sessionId) return way;
        if (u.kind !== "group") continue;
        if (u.orch.id === sessionId) return way;
        if (u.lanes.some((s) => s.id === sessionId)) return [...way, sessionNodeId(u.orch.id)];
      }
    }
  }
  return [];
}

/**
 * AMR-20d. True when a session draws an agent card, or its folded orchestrator
 * card stands for it: the root, its person and its machine are open on the map.
 */
export function drawnUnder(tree: WholeTree, folds: TreeFolds, path: FindPath | null, sessionId: string): boolean {
  const way = pathTo(tree, sessionId);
  return way.length > 0 && way.filter((id) => !id.startsWith("s:")).every((id) => !foldedOnMap(folds, path, id));
}

/**
 * AMR-21b (task 4744). The folded rows that hold a selected session. For each
 * selected node id (`s:<session>`), the nearest folded row on its way hides it,
 * and that row gets the count. A selected session whose way is open adds none.
 * It reads the folds and changes none: the saved folds of the member stay.
 * The root is no row of the outline, so a folded root holds nothing here.
 */
export function selectionHolders(
  tree: WholeTree,
  folds: TreeFolds,
  selected: ReadonlySet<string>,
  path: FindPath | null = null,
): ReadonlyMap<string, number> {
  const out = new Map<string, number>();
  if (selected.size === 0) return out;
  for (const s of tree.sessions) {
    if (!selected.has(sessionNodeId(s.id))) continue;
    const holder = pathTo(tree, s.id).find((id) => id !== TREE_ROOT_ID && foldedOnMap(folds, path, id));
    if (holder) out.set(holder, (out.get(holder) ?? 0) + 1);
  }
  return out;
}

/** Opens each node of `ids`, and keeps every other fold. */
export function openAll(folds: TreeFolds, ids: readonly string[]): TreeFolds {
  const flip = new Set(folds.flip);
  for (const id of ids) setFold(flip, folds.base, id, false);
  return { base: folds.base, flip };
}

/* ── The phone outline (§3.12.13 item 10) ───────────────────────────────── */

/**
 * One row of the phone outline. `depth` 0 is a person. A sub-agent or a job is
 * at depth 3, or at depth 4 with "Group by machine" (AMR-20).
 */
export type OutlineRow = {
  /** The fold id of the row, or the row id of a sub-agent. */
  id: string;
  depth: number;
  /** `quiet` for an idle or done agent, `miss` for a row that a find dims. */
  fade?: "quiet" | "miss";
} & (
  /**
   * `machines`: the distinct named hosts of the person, and `unnamed` its agents
   * with no machine named (`machineCount`), so its rollup reads as on the canvas.
   */
  | { kind: "person"; person: string; sessions: LensSession[]; machines: number; unnamed: number; folded: boolean }
  | { kind: "machine"; label: string; place: Place; sessions: LensSession[]; folded: boolean }
  /**
   * The chevron folds its lanes. Its own sub-agents are a count on the row; its sheet lists them.
   * AMR-8: `team` is the team that it leads. The row is the level of the team and shows its chip.
   */
  | { kind: "orch"; session: LensSession; lanes: LensSession[]; folded: boolean; team?: Team }
  /**
   * `folded`: its sub-agent rows. `null` when it has none, so it has no chevron. AMR-8: `team`, a team of one.
   * AMR-20d: `of`, the orchestrator of a lane that stands under another machine than it.
   */
  | { kind: "agent"; session: LensSession; folded: boolean | null; team?: Team; of?: LensSession }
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
 * orchestrator, agent, sub-agent, and the machine with "Group by machine"
 * only, AMR-20), the same folds (`TreeFolds`) and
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
  const agentRows = (s: LensSession, depth: number, team: Team | null = null, of: LensSession | null = null) => {
    const sid = subsNodeId(s.id);
    const subsFolded = hasDown(s) ? folded(sid) : null;
    out.push(
      withFade(
        { id: sessionNodeId(s.id), depth, kind: "agent", session: s, folded: subsFolded, ...(team ? { team } : {}), ...(of ? { of } : {}) },
        fadeOf(s),
      ),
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
      withFade({ id: p.id, depth: 0, kind: "person", person: p.person, sessions: p.sessions, ...machineCount(p.sessions), folded: pFolded }, miss(p.id)),
    );
    if (pFolded) continue;
    for (const m of branchesOf(tree, p)) {
      // AMR-20: with no machine level, the orchestrators stand one level higher.
      const base = m.machine ? 2 : 1;
      if (m.id && m.machine) {
        const mFolded = folded(m.id);
        out.push(
          withFade({ id: m.id, depth: 1, kind: "machine", label: machineLabel(m.machine), place: m.machine.place, sessions: m.sessions, folded: mFolded }, miss(m.id)),
        );
        if (mFolded) continue;
      }
      for (const u of m.units) {
        // AMR-8: a team is one level, with its topology chip, and its lanes in the order of its frame.
        const team = unitTeam(u);
        if (u.kind === "lane") {
          agentRows(u.session, base, team, u.of ?? null);
          continue;
        }
        const oid = sessionNodeId(u.orch.id);
        const oFolded = u.lanes.length > 0 && folded(oid);
        out.push(
          withFade(
            { id: oid, depth: base, kind: "orch", session: u.orch, lanes: u.lanes, folded: oFolded, ...(team ? { team } : {}) },
            fadeOf(u.orch),
          ),
        );
        if (oFolded) continue;
        // AMR-20d: only the lanes on its machine stand under it. A lane apart has its own row.
        const here = new Set(u.lanes.map((s) => s.id));
        for (const s of team ? team.lanes.filter((l) => here.has(l.id)) : u.lanes) agentRows(s, base + 1);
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
    for (const m of branchesOf(tree, p)) {
      if (m.id && folded(m.id)) continue;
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

/**
 * Every fold id of the whole tree of a model, whatever the scope, the ended
 * fold and "Group by machine". AMR-20: the machine folds count too, so a fold
 * made with the switch on stays when the member turns it off and on again.
 */
export function treeFoldIds(model: LensModel): ReadonlySet<string> {
  return new Set(branchIds(wholeTree(model, { person: "", ended: { ids: new Set(), open: true }, byMachine: true }), TREE_ROOT_ID));
}

/* ── The host chip (AMR-20) ─────────────────────────────────────────────── */

/** AMR-20. The machine of one card: the key of its host name (`hostNameKey`), its words and its kind icon. */
export interface MachineChip {
  key: string;
  label: string;
  icon: string;
}

/** AMR-20. The host chip of a card: the host, or "Machine not named", with the icon of its kind. */
export function machineChip(s: OnMachine): MachineChip {
  const key = hostNameKey(s.host);
  return { key, label: key === NO_MACHINE_KEY ? NO_MACHINE_WORD : (s.host as string), icon: hostKindIcon(s.hostKind) };
}


/* ── The Machines panel (MCAP-3) ─────────────────────────────────────────── */

/**
 * MCAP-3 (task 4490, rule B6). THE match of a run's `agent_host` to the
 * `host_label` of a machine record: equal after a trim and a case fold, on both
 * sides. It is display data. It grants no access and it changes no visibility.
 * A missing or empty side never matches.
 */
export function hostLabelMatches(host: string | null | undefined, label: string | null | undefined): boolean {
  const a = (host ?? "").trim().toLowerCase();
  const b = (label ?? "").trim().toLowerCase();
  return a !== "" && a === b;
}

/** MCAP-3. The machine of a record: the member and the label that the sessions match. */
export interface MachineRef {
  member_email: string;
  host_label?: string | null;
}

/**
 * MCAP-3. The sessions of one machine record: the same member and the same
 * label (`hostLabelMatches`). The match reads the host of the session, so a
 * machine with no `host_label` has none.
 */
export function sessionsOfMachine<T extends Pick<LensSession, "person" | "host">>(
  sessions: readonly T[],
  machine: MachineRef,
): T[] {
  const member = machine.member_email.trim().toLowerCase();
  return sessions.filter((s) => s.person.trim().toLowerCase() === member && hostLabelMatches(s.host, machine.host_label));
}

/**
 * MCAP-2 (task 4398). The sessions of the machine of one host chip: the agents
 * of *person* on the chip's machine (`machineChip(s).key`). A named machine
 * goes through THE match, `sessionsOfMachine` (member and folded label, B6),
 * so the dock card, the hover card and a row of the Machines panel count the
 * same agents. "Machine not named" holds the sessions of *person* with no host.
 */
export function sessionsOfChip<T extends Pick<LensSession, "person" | "host">>(
  sessions: readonly T[],
  person: string,
  key: string,
): T[] {
  if (key === NO_MACHINE_KEY) {
    const member = person.trim().toLowerCase();
    return sessions.filter((s) => s.person.trim().toLowerCase() === member && hostNameKey(s.host) === NO_MACHINE_KEY);
  }
  const host = sessions.find((s) => hostNameKey(s.host) === key)?.host ?? null;
  return host === null ? [] : sessionsOfMachine(sessions, { member_email: person, host_label: host });
}

/** The tone of one load figure. */
export type MachineTone = "ok" | "warning" | "critical";

/** B5 and B10. The warning starts here, in percent. */
export const MACHINE_WARN_PCT = 70;
/** B5 and B10. The critical tone starts here, in percent. */
export const MACHINE_CRITICAL_PCT = 90;

/**
 * MCAP-3 (rules B5 and B10). THE threshold rule of the machine tones: warning
 * at 70 percent or more, critical at 90 percent or more. A figure that the box
 * does not report has the tone "ok", because the bar draws no fill for it.
 * MCAP-2 builds the chip tone on this function and adds no second threshold.
 */
export function machineTone(pct: number | null | undefined): MachineTone {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return "ok";
  if (pct >= MACHINE_CRITICAL_PCT) return "critical";
  return pct >= MACHINE_WARN_PCT ? "warning" : "ok";
}

/** MCAP-2. The words of the machine record that the chip tone reads. */
export interface MachineHealth {
  offline: boolean;
  quota_state?: string | null;
  room_for?: number | null;
  room_limit?: string | null;
}

/**
 * MCAP-2 (task 4398, §3.12.19 MCAP-2 rule 4). The tone of a host chip: the
 * warning tone when the machine is offline, when its quota is near or out, or
 * when the server says that a busy disk or the RAM reserve leaves no room
 * (`room_for` 0 with `room_limit` "disk" or "ram", MCAP-4). The map copies no
 * threshold of the server: it reads the server's words only. No record: "ok".
 */
export function machineChipTone(m: MachineHealth | null | undefined): MachineTone {
  if (!m) return "ok";
  if (m.offline) return "warning";
  if (m.quota_state === "near_limit" || m.quota_state === "limited") return "warning";
  if (m.room_for === 0 && (m.room_limit === "disk" || m.room_limit === "ram")) return "warning";
  return "ok";
}
