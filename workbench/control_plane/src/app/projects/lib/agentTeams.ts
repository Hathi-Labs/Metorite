/**
 * The Agents view · teams on the map (WS-MCP AMR-8, task 4209,
 * `agent_coordination.md` §3.12.16).
 *
 * The agents that work together on one piece of work draw inside ONE frame on
 * the whole map. A team is an orchestrator (or a judge) and its lanes of the
 * same person, with their verifiers and reviewers. A lane with no orchestrator
 * is a team of one when its sub-agents verify or review, or when it holds a
 * topology record.
 *
 * The topology comes from the SW-115 record first (`set_run_plan`). With no
 * record, this file infers it from the SW-59a roles and the lines, and the
 * chip says "(inferred)". The record and the inference are display data. They
 * grant nothing and change no access (D140.2).
 *
 * This file draws nothing and reads nothing, so a vitest proves each rule
 * (fence: `agentTeams.test.ts`). `layoutGraph` places the frames.
 */
import { type LineKind, type RunRole, type Topology } from "./agentMap";
import { type LensSession, DEFAULT_STATES, LENS_STATES, STOPPED_WORD, countStates, lensWord } from "./agentLenses";

/** The fold id of a team on the whole map. The card ids stay `s:<id>`. */
export const teamNodeId = (headId: string): string => `t:${headId}`;

/** The chip of each topology (§3.12.10). */
export const TOPOLOGY_WORDS: Record<Topology, string> = {
  pipeline: "Pipeline",
  router: "Router",
  fan_out: "Fan-out",
  orchestrator_workers: "Orchestrator and workers",
  creator_critic: "Creator and critic",
  hierarchical: "Hierarchical",
  swarm: "Swarm",
  debate: "Debate",
};

/** The words of a count of the scale group: "1 pipeline", "2 fan-outs". */
export const TOPOLOGY_COUNT_WORDS: Record<Topology, readonly [string, string]> = {
  pipeline: ["pipeline", "pipelines"],
  router: ["router", "routers"],
  fan_out: ["fan-out", "fan-outs"],
  orchestrator_workers: ["orchestrator and workers", "orchestrators and workers"],
  creator_critic: ["creator and critic", "creators and critics"],
  hierarchical: ["hierarchy", "hierarchies"],
  swarm: ["swarm", "swarms"],
  debate: ["debate", "debates"],
};

export const INFERRED_WORD = "inferred";

/** The words of a line of each SW-115 kind. A `dispatched_by` line draws no label. */
export const LINE_KIND_WORDS: Record<LineKind, string> = {
  dispatched_by: "dispatched",
  hands_off_to: "hands off to",
  verifies: "verifies",
  reviews: "reviews",
  merges: "merges",
};

/** The label of a line on the map, or `null` for a line with no kind beyond "dispatched". */
export function lineLabel(kind: LineKind | null | undefined): string | null {
  return kind && kind !== "dispatched_by" ? LINE_KIND_WORDS[kind] : null;
}

/**
 * How the frame places its members.
 * - `column`: the head left, the lanes in a column (Orchestrator and workers,
 *   Router, Fan-out with the merger last, Hierarchical, Creator and critic).
 * - `row`: the head above, the lanes in a row under it (Pipeline, in the order
 *   builder, verifier, reviewer, merger. Debate, with the judge centred).
 * - `ring`: every member on a ring (Swarm of three or more).
 */
export type TeamLayout = "column" | "row" | "ring";

/** Hierarchical: one sub-orchestrator and the lanes under it, drawn in a nested frame. */
export interface SubTeam {
  id: string;
  head: LensSession;
  /** The sub-orchestrator first, then the lanes under it, in the order of the column. */
  members: LensSession[];
  topology: Topology;
  inferred: boolean;
  reviewers: number;
  verifiers: number;
}

export interface Team {
  /** `teamNodeId` of the head. */
  id: string;
  /** The orchestrator, the judge, or the one session of a team of one. */
  head: LensSession;
  /** The other members, in the order that the layout draws them. */
  lanes: LensSession[];
  /** The head, then the lanes. */
  members: LensSession[];
  topology: Topology;
  /** True when no record names the topology, so the chip says "(inferred)". */
  inferred: boolean;
  layout: TeamLayout;
  /** The lanes of the role `reviewer` and the sub-agents of the kind `reviews`. */
  reviewers: number;
  /** The lanes of the role `verifier` and the sub-agents of the kind `verifies`. */
  verifiers: number;
  /** Hierarchical only: a nested frame for each sub-orchestrator under the head. */
  subTeams: SubTeam[];
}

type Member = Pick<LensSession, "id" | "role" | "dispatched" | "dispatchers" | "checks" | "topology">;

const isBuilder = (s: Pick<LensSession, "role">): boolean => s.role === "builder" || s.role === null;

/**
 * The parent of each lane inside the team: its first dispatcher that is a
 * member, else the head. The lines hold no loop (`dispatchGraph`), so each
 * walk ends.
 */
function parents(head: Member, lanes: readonly Member[]): Map<string, string> {
  const ids = new Set([head.id, ...lanes.map((l) => l.id)]);
  const out = new Map<string, string>();
  for (const l of lanes) out.set(l.id, l.dispatchers.find((d) => d !== l.id && ids.has(d)) ?? head.id);
  return out;
}

/**
 * The topology that the roles and the lines suggest, or `null` for a session
 * that is no team. The order of the rules:
 *
 * 1. No lane: a sub-agent that verifies makes a Pipeline, and a sub-agent that
 *    only reviews makes Creator and critic. Else no team.
 * 2. A lane that dispatched another lane of the team: Hierarchical when that
 *    lane is an orchestrator, else Swarm (peers hand work to each other).
 * 3. An orchestrator with two or more lanes that all review: Debate.
 * 4. A merger and two or more builders: Fan-out.
 * 5. A verifier lane: Pipeline.
 * 6. One builder and one reviewer lane: Creator and critic.
 * 7. A builder and a reviewer lane: Pipeline.
 * 8. Else: Orchestrator and workers. A Router reads only from a record.
 */
export function inferTopology(head: Member, lanes: readonly Member[]): Topology | null {
  if (lanes.length === 0) {
    if (head.checks.verifies > 0) return "pipeline";
    if (head.checks.reviews > 0) return "creator_critic";
    return null;
  }
  const parent = parents(head, lanes);
  const leads = lanes.filter((l) => lanes.some((x) => parent.get(x.id) === l.id));
  if (leads.some((l) => l.role === "orchestrator")) return "hierarchical";
  if (leads.length > 0) return "swarm";
  const roles = (r: RunRole) => lanes.filter((l) => l.role === r).length;
  if (head.role === "orchestrator" && lanes.length >= 2 && roles("reviewer") === lanes.length) return "debate";
  const builders = lanes.filter(isBuilder).length + (head.role === "builder" ? 1 : 0);
  if (roles("merger") > 0 && builders >= 2) return "fan_out";
  if (roles("verifier") > 0) return "pipeline";
  if (roles("reviewer") === 1 && builders === 1 && lanes.length + (head.role === "builder" ? 1 : 0) === 2) return "creator_critic";
  if (roles("reviewer") > 0 && builders > 0) return "pipeline";
  return "orchestrator_workers";
}

/** The order of a role in a Pipeline: builder, then verifier, reviewer and merger. */
const PIPE_RANK: Record<string, number> = { builder: 0, none: 1, verifier: 2, reviewer: 3, merger: 4, orchestrator: 5 };
const pipeRank = (s: Pick<LensSession, "role">): number => PIPE_RANK[s.role ?? "none"];

/** The lanes of a hierarchy in the order of a walk from the head, so each sub-team is one block. */
function walkOrder<S extends Member>(head: S, lanes: readonly S[]): S[] {
  const parent = parents(head, lanes);
  const kids = new Map<string, S[]>();
  for (const l of lanes) {
    const p = parent.get(l.id)!;
    kids.set(p, [...(kids.get(p) ?? []), l]);
  }
  const out: S[] = [];
  const seen = new Set<string>([head.id]);
  const visit = (id: string) => {
    for (const k of kids.get(id) ?? []) {
      if (seen.has(k.id)) continue;
      seen.add(k.id);
      out.push(k);
      visit(k.id);
    }
  };
  visit(head.id);
  for (const l of lanes) if (!seen.has(l.id)) out.push(l);
  return out;
}

/**
 * The team of one unit of the whole tree: the head and its lanes. `null` when
 * the unit is no team: a lone session with no record and no sub-agent that
 * verifies or reviews.
 *
 * `all` is the whole group before any filter: the station filter, "working
 * now", a topology count and the ended fold. The topology and the order come
 * from `all`, so a filter never changes them. `lanes` are the lanes that draw.
 */
export function teamOf(head: LensSession, lanes: readonly LensSession[], all: readonly LensSession[] = lanes): Team | null {
  const topology = head.topology ?? inferTopology(head, all);
  if (!topology) return null;
  let full = [...all];
  if (topology === "hierarchical" || topology === "swarm") full = walkOrder(head, all);
  if (topology === "pipeline") full = full.map((l, i) => ({ l, i })).sort((a, b) => pipeRank(a.l) - pipeRank(b.l) || a.i - b.i).map((x) => x.l);
  if (topology === "fan_out") full = [...full.filter((l) => l.role !== "merger"), ...full.filter((l) => l.role === "merger")];
  const drawn = new Set(lanes.map((l) => l.id));
  const ordered = full.filter((l) => drawn.has(l.id));
  // A lane that draws but is not in `all` (a caller that gives no `all`) goes last.
  for (const l of lanes) if (!ordered.includes(l)) ordered.push(l);
  const members = [head, ...ordered];
  const layout: TeamLayout =
    ordered.length === 0
      ? "column"
      : topology === "pipeline" || topology === "debate"
        ? "row"
        : topology === "swarm" && members.length >= 3
          ? "ring"
          : "column";
  return {
    id: teamNodeId(head.id),
    head,
    lanes: ordered,
    members,
    topology,
    inferred: head.topology === null,
    layout,
    ...checkCounts(members),
    subTeams: topology === "hierarchical" ? subTeamsOf(head, full, drawn) : [],
  };
}

/**
 * The reviewers and the verifiers of a team: the members past the head of
 * the role `reviewer` or `verifier`, and the sub-agents of each member of the
 * kind `reviews` or `verifies`.
 */
function checkCounts(members: readonly LensSession[]): Pick<Team, "reviewers" | "verifiers"> {
  const lanes = members.slice(1);
  return {
    reviewers: members.reduce((n, s) => n + s.checks.reviews, 0) + lanes.filter((l) => l.role === "reviewer").length,
    verifiers: members.reduce((n, s) => n + s.checks.verifies, 0) + lanes.filter((l) => l.role === "verifier").length,
  };
}

/**
 * Hierarchical: each lane under the head that leads lanes, with the block
 * under it. The topology of a block reads the whole group. Its members are
 * the ones that draw (`drawn`).
 */
function subTeamsOf(head: LensSession, ordered: readonly LensSession[], drawn: ReadonlySet<string>): SubTeam[] {
  const parent = parents(head, ordered);
  const under = (id: string, s: LensSession): boolean => {
    let at = parent.get(s.id);
    const seen = new Set<string>();
    while (at && at !== head.id && !seen.has(at)) {
      if (at === id) return true;
      seen.add(at);
      at = parent.get(at);
    }
    return false;
  };
  const out: SubTeam[] = [];
  for (const lead of ordered) {
    if (parent.get(lead.id) !== head.id || !drawn.has(lead.id)) continue;
    const block = ordered.filter((s) => under(lead.id, s));
    const shown = block.filter((s) => drawn.has(s.id));
    if (block.length === 0 || shown.length === 0) continue;
    const inferred = inferTopology(lead, block) ?? "orchestrator_workers";
    out.push({
      id: `${teamNodeId(head.id)}:${lead.id}`,
      head: lead,
      members: [lead, ...shown],
      topology: lead.topology ?? inferred,
      inferred: lead.topology === null,
      ...checkCounts([lead, ...shown]),
    });
  }
  return out;
}

/** "Pipeline", or "Pipeline (inferred)" when no record names it. */
export function topologyChip(t: Pick<Team, "topology" | "inferred">): string {
  return `${TOPOLOGY_WORDS[t.topology]}${t.inferred ? ` (${INFERRED_WORD})` : ""}`;
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

/** "4 agents · 2 reviewers · 1 verifier". A part with no count is left out, except the agents. */
export function teamCountWords(t: Pick<Team, "members" | "reviewers" | "verifiers">): string {
  return [
    plural(t.members.length, "agent", "agents"),
    t.reviewers > 0 ? plural(t.reviewers, "reviewer", "reviewers") : "",
    t.verifiers > 0 ? plural(t.verifiers, "verifier", "verifiers") : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/**
 * The rollup of a team that the chevron rolled into one node: "Pipeline · 3
 * agents · working". The last part is the most urgent state of a member. A
 * member that needs the viewer gives "1 needs you" after the chip, as each
 * rollup of AMR-7 does, so no cut hides it.
 */
export function teamRollupParts(
  t: Pick<Team, "members" | "topology" | "inferred">,
  /** AMR-20d: a team across machines says its parts here and elsewhere in place of its agent count. */
  spread?: readonly string[],
): string[] {
  const counts = countStates(t.members);
  const live = DEFAULT_STATES.find((s) => s !== "you" && counts[s] > 0);
  const quiet = LENS_STATES.find((s) => counts[s] > 0);
  // MCAP-6d: "stopped" comes after the live states and before Idle and Done.
  const last = live ? lensWord(live) : counts.stopped ? STOPPED_WORD : quiet && quiet !== "you" ? lensWord(quiet) : "";
  return [
    topologyChip(t),
    counts.you > 0 ? `${counts.you} ${counts.you === 1 ? "needs" : "need"} you` : "",
    ...(spread ?? [plural(t.members.length, "agent", "agents")]),
    last.toLowerCase(),
  ].filter(Boolean);
}

/** AMR-20d. "5 elsewhere": the short words of `elsewhereWords` on a head card. Its title holds the whole words. */
export function elsewhereShort(n: number): string {
  return `${n} elsewhere`;
}

/** AMR-20d. "1 on another machine", "5 on other machines": the lanes of a team under other machine nodes. */
export function elsewhereWords(n: number): string {
  return n === 1 ? "1 on another machine" : `${n} on other machines`;
}

/** The tip of a topology count: how many of its teams the map inferred. */
export function inferredTitle(n: number): string {
  return `${n} inferred from the roles and the lines`;
}
