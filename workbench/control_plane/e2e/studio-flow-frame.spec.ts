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

import { build } from "esbuild";
import { expect, test, type Frame, type Page } from "@playwright/test";

import {
  buildScreenCompileWorker,
  buildScreenRuntime,
  buildScreenTailwind,
  buildScreenVendors,
  kitClassNames,
  screenTailwindInput,
} from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { FRAME_CSP } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3992";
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

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { makeSampleDoor } from "@/lib/studio/sampleDoor";
import { __setStudioCodeFirstForTests } from "@/lib/shell/shellPrefs";

const H = window.__harness;
__setStudioCodeFirstForTests(true);
const door = makeSampleDoor(undefined, undefined, 5);
const navigate = () => undefined;
function Page() {
  return h("div", { className: "p-3", style: { maxWidth: 1000 } },
    h("section", { id: "c-flow", className: "rounded-xl border border-border bg-card p-3" },
      h(ScreenCellBoundary, null, h(CustomScreen, { screenId: "flow", files: H.files, door, onNavigate: navigate, author: true }))));
}
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: H.mode, forcedTheme: H.mode, enableSystem: false }, h(Page)),
);
`;

let harness = "";
const assets: Record<string, { body: Buffer | string; type: string }> = {};
const files = new Map<string, string>();

test.describe.configure({ mode: "serial" });

test.beforeAll(async () => {
  test.setTimeout(300_000);
  const [runtime, worker, vendors, tailwindLib, host] = await Promise.all([
    buildScreenRuntime(ROOT),
    buildScreenCompileWorker(ROOT),
    buildScreenVendors(ROOT, ["@dnd-kit/core", "@dnd-kit/sortable", "@dnd-kit/utilities", "@xyflow/react", "@dagrejs/dagre"]),
    buildScreenTailwind(ROOT),
    build({
      stdin: { contents: HARNESS, resolveDir: path.join(ROOT, "src"), loader: "tsx", sourcefile: "harness.tsx" },
      bundle: true,
      write: false,
      format: "iife",
      platform: "browser",
      jsx: "automatic",
      alias: { "@": path.join(ROOT, "src") },
      define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
      logLevel: "silent",
    }),
  ]);
  harness = host.outputFiles[0].text;
  const manifest = { version: runtime.version, runtime: "runtime.js", css: "kit.css", mainCss: "kit-main.css" };
  assets["/studio/screen/manifest.json"] = { body: JSON.stringify(manifest), type: "application/json" };
  assets["/studio/screen/runtime.js"] = { body: runtime.js, type: "text/javascript" };
  assets["/studio/screen/kit.css"] = { body: runtime.css, type: "text/css" };
  assets["/studio/screen/kit-main.css"] = { body: runtime.mainCss, type: "text/css" };
  assets["/studio/screen/compile-worker.js"] = { body: worker, type: "text/javascript" };
  assets["/studio/screen/esbuild.wasm"] = { body: fs.readFileSync(path.join(ROOT, "node_modules/esbuild-wasm/esbuild.wasm")), type: "application/wasm" };
  assets["/studio/screen/screen-tailwind.js"] = { body: tailwindLib, type: "text/javascript" };
  assets["/studio/screen/screen-tailwind.css"] = { body: screenTailwindInput(ROOT), type: "text/css" };
  assets["/studio/screen/kit-classes.json"] = { body: JSON.stringify(kitClassNames(runtime.css)), type: "application/json" };
  const vendorManifest: { vendors: Record<string, { file: string; version: string; sha256: string; bytes: number }> } = { vendors: {} };
  for (const v of vendors) {
    const file = `${v.spec.replace(/^@/, "").replace(/\//g, "__")}.js`;
    assets[`/studio/screen/vendor/${file}`] = { body: v.js, type: "text/javascript" };
    vendorManifest.vendors[v.spec] = { file, version: v.version, sha256: v.sha256, bytes: Buffer.byteLength(v.js) };
    files.set(file, v.spec);
  }
  assets["/studio/screen/vendor/manifest.json"] = { body: JSON.stringify(vendorManifest), type: "application/json" };
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
});

interface Run {
  /** Each console error and page error of the page and of its frames. */
  errors: string[];
  /** Each console warning, for the report of a run. */
  warnings: string[];
  /** The libraries whose vendor file the page asked for. */
  vendors: string[];
  /** Each request that left the one origin. */
  outside: string[];
}

async function open(page: Page, screen: Record<string, string>, mode: "light" | "dark"): Promise<{ run: Run; frame: Frame }> {
  const run: Run = { errors: [], warnings: [], vendors: [], outside: [] };
  page.on("pageerror", (e) => run.errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") run.errors.push(m.text());
    if (m.type() === "warning") run.warnings.push(m.text());
  });
  // Each document, the frame too, keeps what its CSP refuses, from its first script.
  await page.addInitScript(() => {
    const w = window as unknown as { __csp: string[] };
    w.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => w.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
  });
  await page.setViewportSize({ width: 1100, height: 1000 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const u = new URL(route.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ files: screen, mode }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="${mode}"><head><meta charset="utf-8">` +
        `<link rel="icon" href="data:,">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:${mode};\n${appTokenCss(THEME, mode, "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div>` +
        `<script>window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    const file = u.pathname.split("/studio/screen/vendor/")[1];
    if (file && file !== "manifest.json") run.vendors.push(files.get(file) ?? file);
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !/^(about|data|blob):/.test(u.href), (route) => {
    run.outside.push(route.request().url());
    return route.abort();
  });
  await page.goto(`${ORIGIN}/`);
  const handle = await page.locator("#c-flow iframe").elementHandle({ timeout: 90_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame");
  return { run, frame };
}

async function clean(page: Page, frame: Frame, run: Run): Promise<void> {
  const srcdoc = await page.locator("#c-flow iframe").getAttribute("srcdoc");
  expect(srcdoc).toContain(`content="${FRAME_CSP}"`);
  expect(await frame.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(run.errors).toEqual([]);
  expect(run.outside).toEqual([]);
  if (run.warnings.length) console.log(`console warnings:\n${run.warnings.join("\n")}`);
}

const style = (frame: Frame, selector: string, prop: string) =>
  frame.locator(selector).first().evaluate((el, p) => getComputedStyle(el).getPropertyValue(p), prop);

async function centre(frame: Frame, selector: string): Promise<{ x: number; y: number }> {
  const box = await frame.locator(selector).first().boundingBox();
  if (!box) throw new Error(`no box for ${selector}`);
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }): Promise<void> {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 12 });
  await page.mouse.up();
}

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
