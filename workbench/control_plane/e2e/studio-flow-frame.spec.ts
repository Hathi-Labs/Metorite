/**
 * React Flow, dagre and dnd-kit in the sealed frame of a screen, in a real browser (STU-LIB-1, task 7366).
 *
 * It uses the stubbed harness of `e2e/studio-screen-frame.spec.ts`: no dev server, and `page.route` serves one origin.
 * The host page bundles the REAL `CustomScreen`. The runtime, the compile worker, the Tailwind files and EVERY vendor
 * file come from `frameBuild.ts`, as the build step writes them.
 *
 * 1. A screen draws nodes and lines. A member drags a node, connects two nodes, pans and zooms. A custom node and a
 *    custom edge draw. The CSP is `FRAME_CSP`, the browser refuses nothing, and the console holds no error.
 * 2. The colours of the diagram are the app tokens in light and in dark, and a utility class of the screen wins.
 * 3. A screen that imports no library asks for no vendor file. A screen that imports one gets it and what it needs.
 *
 * Set `STUDIO_FLOW_SHOTS=<dir>` to write the captures (light and dark).
 */
import fs from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { buildAll, centre, clean, drag, open, style } from "./studioLibraryFrame";

const SHOTS = process.env.STUDIO_FLOW_SHOTS;

const FLOW_SCREEN = {
  "index.tsx": [
    'import { useCallback } from "react";',
    "import {",
    "  addEdge, Background, BaseEdge, Controls, EdgeLabelRenderer, getBezierPath, Handle, MiniMap, Position,",
    "  ReactFlow, useEdgesState, useNodesState,",
    '} from "@xyflow/react";',
    'import dagre from "@dagrejs/dagre";',
    'import { DndContext } from "@dnd-kit/core";',
    'import { SortableContext, useSortable } from "@dnd-kit/sortable";',
    'import { CSS } from "@dnd-kit/utilities";',
    "",
    'const STEPS = ["order", "pick", "pack", "ship"];',
    "const FIRST = [",
    '  { id: "order-pick", source: "order", target: "pick", type: "named", data: { label: "then" } },',
    '  { id: "pick-pack", source: "pick", target: "pack" },',
    "];",
    "",
    "function layout() {",
    "  const g = new dagre.graphlib.Graph();",
    "  g.setDefaultEdgeLabel(() => ({}));",
    '  g.setGraph({ rankdir: "LR", nodesep: 40, ranksep: 80 });',
    "  for (const id of STEPS) g.setNode(id, { width: 150, height: 48 });",
    "  for (const e of FIRST) g.setEdge(e.source, e.target);",
    "  dagre.layout(g);",
    "  return STEPS.map((id) => {",
    "    const at = g.node(id);",
    '    return { id, type: id === "order" ? "step" : "default", position: { x: at.x - 60, y: at.y - 24 }, sourcePosition: Position.Right, targetPosition: Position.Left, data: { label: id } };',
    "  });",
    "}",
    "",
    "function Step({ data }) {",
    "  return (",
    '    <div data-custom-node="" className="w-32 rounded-lg border border-primary bg-card p-3 text-xs text-card-foreground">',
    "      {data.label}",
    '      <Handle type="source" position={Position.Right} className="bg-success" />',
    "    </div>",
    "  );",
    "}",
    "",
    "function Named({ id, data, ...p }) {",
    "  const [line, x, y] = getBezierPath(p);",
    "  return (",
    "    <>",
    "      <BaseEdge id={id} path={line} />",
    "      <EdgeLabelRenderer>",
    '        <span data-edge-label="" className="absolute rounded bg-primary px-1 text-xs text-primary-foreground"',
    "          style={{ transform: `translate(-50%, -50%) translate(${x}px, ${y}px)` }}>{data.label}</span>",
    "      </EdgeLabelRenderer>",
    "    </>",
    "  );",
    "}",
    "",
    "const nodeTypes = { step: Step };",
    "const edgeTypes = { named: Named };",
    "",
    "function Row({ id }) {",
    "  const { setNodeRef, transform, transition, attributes, listeners } = useSortable({ id });",
    "  return (",
    '    <li data-row="" ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }} {...attributes} {...listeners}>',
    "      {id}",
    "    </li>",
    "  );",
    "}",
    "",
    "export default function Flow() {",
    "  const [nodes, , onNodesChange] = useNodesState(layout());",
    "  const [edges, setEdges, onEdgesChange] = useEdgesState(FIRST);",
    "  const onConnect = useCallback((c) => setEdges((all) => addEdge(c, all)), [setEdges]);",
    "  return (",
    '    <div className="flex flex-col gap-2 p-3">',
    '      <div data-token="card" className="h-2 w-8 bg-card" />',
    '      <div data-token="success" className="h-2 w-8 bg-success" />',
    '      <div data-token="muted" className="h-2 w-8 text-muted-foreground" />',
    '      <div className="h-96 rounded-lg border border-border">',
    "        <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}",
    "          onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect} fitView>",
    "          <Background />",
    "          <Controls />",
    '          <MiniMap style={{ width: 100, height: 70 }} />',
    "        </ReactFlow>",
    "      </div>",
    "      <DndContext>",
    "        <SortableContext items={STEPS}>",
    '          <ul className="text-xs text-foreground">{STEPS.map((id) => <Row key={id} id={id} />)}</ul>',
    "        </SortableContext>",
    "      </DndContext>",
    "    </div>",
    "  );",
    "}",
    "",
  ].join("\n"),
};

const PLAIN_SCREEN = {
  "index.tsx": 'export default function Plain() { return <p data-plain="" className="p-3 text-foreground">Plain</p>; }\n',
};

const DND_SCREEN = {
  "index.tsx":
    'import { DndContext } from "@dnd-kit/core";\n' +
    'export default function Drag() { return <DndContext><p data-plain="" className="p-3 text-foreground">Drag</p></DndContext>; }\n',
};

test.describe.configure({ mode: "serial" });

test.beforeAll(async () => {
  test.setTimeout(300_000);
  await buildAll(["@dnd-kit/core", "@dnd-kit/sortable", "@dnd-kit/utilities", "@xyflow/react", "@dagrejs/dagre"]);
});

const node = (id: string) => `.react-flow__node[data-id="${id}"]`;

for (const mode of ["light", "dark"] as const) {
  test(`a diagram works in the sealed frame, with the app tokens (${mode})`, async ({ page }) => {
    test.setTimeout(180_000);
    const { run, frame } = await open(page, FLOW_SCREEN, mode);

    // It draws: four nodes of dagre, two lines, the custom node, the label of the custom edge, the list of dnd-kit.
    await expect(frame.locator(".react-flow__node")).toHaveCount(4, { timeout: 60_000 });
    await expect(frame.locator(".react-flow__edge")).toHaveCount(2);
    await expect(frame.locator("[data-custom-node]")).toBeVisible();
    await expect(frame.locator("[data-edge-label]")).toHaveText("then");
    await expect(frame.locator("[data-row]")).toHaveCount(4);
    await expect(frame.locator(".react-flow__minimap")).toBeVisible();
    await page.locator("#c-flow iframe").scrollIntoViewIfNeeded();

    // The sheet of the package applies, so a node is placed by it.
    expect(await style(frame, node("pick"), "position")).toBe("absolute");
    // The bridge: a node reads the card token, and a line reads the muted ink. Light and dark differ.
    const card = await style(frame, '[data-token="card"]', "background-color");
    const muted = await style(frame, '[data-token="muted"]', "color");
    expect(await style(frame, node("pick"), "background-color")).toBe(card);
    expect(await style(frame, ".react-flow__edge-path", "stroke")).not.toBe("none");
    expect(await style(frame, '[data-id="pick-pack"] .react-flow__edge-path', "stroke")).toBe(muted);
    expect(await style(frame, ".react-flow__controls-button", "background-color")).toBe(card);
    // A utility class of the screen wins over the sheet of the package (the `components` layer).
    expect(await style(frame, `${node("order")} .react-flow__handle`, "background-color")).toBe(
      await style(frame, '[data-token="success"]', "background-color"),
    );
    if (SHOTS) {
      fs.mkdirSync(SHOTS, { recursive: true });
      await page.locator("#c-flow").screenshot({ path: path.join(SHOTS, `flow-${mode}.png`) });
    }

    // Drag a node.
    const before = await frame.locator(node("ship")).boundingBox();
    const at = await centre(frame, node("ship"));
    await drag(page, at, { x: at.x, y: at.y + 60 });
    const after = await frame.locator(node("ship")).boundingBox();
    expect((after?.y ?? 0) - (before?.y ?? 0)).toBeGreaterThan(30);

    // Connect two nodes: a third line.
    await drag(page, await centre(frame, `${node("pack")} .react-flow__handle.source`), await centre(frame, `${node("ship")} .react-flow__handle.target`));
    await expect(frame.locator(".react-flow__edge")).toHaveCount(3);

    // Pan: the drag of an empty part of the pane moves the viewport.
    const view = () => style(frame, ".react-flow__viewport", "transform");
    const pane = await frame.locator(".react-flow__pane").boundingBox();
    if (!pane) throw new Error("no pane");
    const empty = { x: pane.x + pane.width / 2, y: pane.y + 30 };
    const start = await view();
    await drag(page, empty, { x: empty.x + 80, y: empty.y + 40 });
    await expect.poll(view).not.toBe(start);

    // Zoom: the wheel, then the button of Controls.
    const scale = async () => Number(/matrix\(([^,]+)/.exec(await view())?.[1] ?? "1");
    const s0 = await scale();
    await page.mouse.move(empty.x, empty.y);
    await page.mouse.wheel(0, 240);
    await expect.poll(scale).toBeLessThan(s0);
    const s1 = await scale();
    await frame.locator(".react-flow__controls-zoomin").click();
    await expect.poll(scale).toBeGreaterThan(s1);

    if (SHOTS) await page.locator("#c-flow").screenshot({ path: path.join(SHOTS, `flow-${mode}-after.png`) });
    expect([...run.vendors].sort()).toEqual(["@dagrejs/dagre", "@dnd-kit/core", "@dnd-kit/sortable", "@dnd-kit/utilities", "@xyflow/react"]);
    await clean(page, frame, run);
  });
}

test("a screen with no library asks for no vendor file", async ({ page }) => {
  test.setTimeout(120_000);
  const { run, frame } = await open(page, PLAIN_SCREEN, "light");
  await expect(frame.locator("[data-plain]")).toHaveText("Plain", { timeout: 60_000 });
  expect(run.vendors).toEqual([]);
  await clean(page, frame, run);
});

test("a screen with @dnd-kit/core gets the utilities that it needs, and nothing more", async ({ page }) => {
  test.setTimeout(120_000);
  const { run, frame } = await open(page, DND_SCREEN, "light");
  await expect(frame.locator("[data-plain]")).toHaveText("Drag", { timeout: 60_000 });
  expect([...run.vendors].sort()).toEqual(["@dnd-kit/core", "@dnd-kit/utilities"]);
  await clean(page, frame, run);
});
