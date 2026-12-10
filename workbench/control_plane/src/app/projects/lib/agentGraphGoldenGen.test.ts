import { writeFileSync } from "node:fs";
import { it } from "vitest";
import { layoutGraph } from "./agentGraph";
import { buildLensModel } from "./agentLenses";
import { GOLDEN_CASES, goldenOptions } from "./agentGraphGoldenCases";
it("gen", () => {
  const out: Record<string, unknown> = {};
  for (const name of Object.keys(GOLDEN_CASES)) for (const byMachine of [true, false]) {
    const g = layoutGraph(buildLensModel(GOLDEN_CASES[name], new Map(), { email: "ana@x.test" }), goldenOptions(byMachine));
    out[`${name} | ${byMachine}`] = { nodes: g.nodes.map((n) => [n.id, n.x, n.y]), edges: g.edges.map((e) => [e.id, e.route ? e.route.points.map((p) => [p.x, p.y]) : null]) };
  }
  writeFileSync("src/app/projects/lib/agentGraphGolden.json", JSON.stringify(out));
});
