/** AMR-24. Small maps for the golden check of `agentGraphLines.test.ts`. Not a test file. */
import { type GraphOptions } from "./agentGraph";
import { run, session } from "./agentLensesFixtures";
import { type AgentMap, parseAgentMap } from "./agentMap";
import { NEW_VIEW } from "./agentScale";
import { OPEN_TREE } from "./agentTree";

const HOSTS = ["metorite-home", "aroh-dev-1", "VJ laptop"];
const PEOPLE = ["ana@x.test", "ben@x.test", "cy@x.test"];

function mapOf(count: number, lines: Array<[number, number, string]>): AgentMap {
  const sessions = Array.from({ length: count }, (_, i) =>
    session(`a${i}`, {
      name: `Agent ${i}`,
      person: PEOPLE[i % 3 === 2 ? 0 : i % 3],
      host: HOSTS[i % 3],
      host_kind: "server",
      host_source: "checked",
      model: "Sonnet 5.5",
      role: i === 0 && lines.length > 0 ? "orchestrator" : "builder",
    }),
  );
  const runs = sessions.map((s) => run(`r-${s.id}`, s.id));
  const links = lines.map(([a, b, kind]) => ({ from: `a${a}`, to: `a${b}`, kind }));
  return parseAgentMap({ sessions, runs, lines: links, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;
}

export const GOLDEN_CASES: Record<string, AgentMap> = {
  "zero lines, 3 agents": mapOf(3, []),
  "zero lines, 8 agents": mapOf(8, []),
  "2 agents": mapOf(2, []),
  "1 line": mapOf(2, [[0, 1, "dispatched_by"]]),
  "3 agents, 2 lines": mapOf(3, [[0, 1, "dispatched_by"], [0, 2, "verifies"]]),
};

export const goldenOptions = (byMachine: boolean): GraphOptions => ({
  ...NEW_VIEW,
  mode: "all",
  person: "",
  find: "",
  pin: null,
  unit: 1,
  nameOf: (e) => e,
  whole: { folds: OPEN_TREE, subs: new Map(), byMachine },
});
