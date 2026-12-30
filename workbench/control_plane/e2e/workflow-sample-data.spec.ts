/**
 * The sample data of a step (FO-61b, workflows_app.md §16.5).
 *
 * A builder types the sample data of a step, saves, opens the draft again and
 * still sees it. A safe test says which step gave it. The server is a stub that
 * stores each save, so the round trip of the draft is real.
 *
 * Mutations this file catches (R7):
 * - `flowFromGraph` or `toGraph` drops `data.pin`;
 * - a wrong text is saved, or it is lost when another step opens;
 * - a save goes on with a wrong text, and the button then says "Saved";
 * - an answer of the Copilot takes the box of the canvas away (`keepSampleText`);
 * - an undo loses the text of a step that the answer removed;
 * - a refused save shows only in the toolbar, which cuts its words;
 * - the console reads a mark in the data of the member (`safeStep`).
 *
 * `CAPTURE_DIR=<folder>` writes the captures.
 */
import { expect, test, type Page } from "@playwright/test";

type Data = { label: string; config: object; pin?: unknown };
type GraphNode = { id: string; type: string; position: { x: number; y: number }; data: Data };

const NODES: GraphNode[] = ([
  ["start", "trigger", "Booking asked", {}],
  ["agent", "agent", "Read the request", { agent: "orchestrator", message: "Read it" }],
  ["send", "tool", "Send the reminder", { action: "whatsapp.send" }],
  ["check", "condition", "Is it urgent?", { left: "{{agent.result}}", op: "not_empty" }],
] as const).map(([id, type, label, config], i) => ({ id, type, position: { x: 0, y: i * 180 }, data: { label, config } }));

const TYPES = ["agent", "approval", "tool", "wait"];
const frame = (e: object) => `data: ${JSON.stringify(e)}\n\n`;

interface Server { graph: { nodes: GraphNode[]; edges: object[] }; saves: number; tests: number; refuse?: [number, string]; drop?: string; }

async function open(page: Page): Promise<Server> {
  const server: Server = {
    saves: 0, tests: 0,
    graph: {
      nodes: structuredClone(NODES),
      edges: [["start", "agent"], ["agent", "send"], ["send", "check"]].map(([source, target], i) => ({ id: `e${i}`, source, target })),
    },
  };
  const workflow = () => ({
    id: "wf1", name: "Clinic booking", description: "", owner_email: "you@example.com",
    status: "draft", latest_version: null, variables: {}, triggers: [], versions: [], graph: server.graph,
  });
  const results = () => Object.fromEntries(server.graph.nodes.map((n) => [n.id, {
    status: "ok", duration_ms: 1,
    ...("pin" in n.data ? { output: n.data.pin, sample_data: true }
      : TYPES.includes(n.type) ? { output: { test_stub: true } } : { output: { result: true } }),
  }]));
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/workflows/wf1") {
      if (req.method() === "PUT") {
        if (server.refuse) return route.fulfill({ status: server.refuse[0], json: { detail: server.refuse[1] } });
        server.saves += 1;
        server.graph = req.postDataJSON().graph;
      }
      return route.fulfill({ json: workflow() });
    }
    if (path === "/api/workflows/wf1/safe-test") {
      server.tests += 1;
      return route.fulfill({ status: 202, json: { run_id: "run-1", status: "running", version: 0 } });
    }
    if (path === "/api/workflows/runs/run-1/stream") {
      return route.fulfill({
        contentType: "text/event-stream",
        body: Object.entries(results()).map(([node_id, r]) => frame({ event: "node", node_id, ...r })).join("") + frame({ event: "run", status: "succeeded" }),
      });
    }
    if (path === "/api/workflows/runs/run-1") {
      return route.fulfill({ json: { ...workflow(), id: "run-1", run_mode: "safe", status: "succeeded", node_results: results() } });
    }
    if (path === "/api/workflows/wf1/copilot") {
      const nodes = structuredClone(server.graph.nodes.filter((n) => n.id !== server.drop));
      nodes[1].data.label = server.drop ? "Send it" : "Read each request";
      return route.fulfill({ json: { reply: "Renamed.", graph: { ...server.graph, nodes }, created_modules: [], issues: [], problems: [], shortlist: [] } });
    }
    if (path === "/api/workflows/catalog") {
      return route.fulfill({ json: { agents: [], modules: [], integrations: [], tools: [], step_timeouts: { agent: 600, tool: 120 }, sample_data_types: TYPES } });
    }
    // The member may publish, so the Publish button is open.
    if (path === "/api/auth/me") return route.fulfill({ json: { capabilities: ["workflows:publish"] } });
    if (/^\/api\/(notes|chat|agent|apps)\//.test(path)) return route.fulfill({ json: [] });
    return route.fulfill({ json: { rows: [], items: [], total: 0 } });
  });
  await load(page);
  return server;
}

async function load(page: Page) {
  await page.goto("/studio/workflows/wf1");
  await expect(page.locator(".react-flow__node")).toHaveCount(4, { timeout: 90_000 });
}

const box = (page: Page) => page.getByLabel("Sample data for a safe test");
const card = (page: Page, id: string) => page.locator(`.react-flow__node[data-id="${id}"]`);
const save = (page: Page) => page.getByRole("button", { name: "Save", exact: true });
const pick = (page: Page, id: string) => card(page, id).click({ position: { x: 60, y: 20 } });

async function shoot(page: Page, name: string, phoneTab?: string) {
  const dir = process.env.CAPTURE_DIR;
  if (!dir) return;
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(500);
    if (width === 390 && phoneTab) {
      await page.getByRole("tab", { name: phoneTab }).or(page.getByRole("button", { name: phoneTab, exact: true })).first().click();
      if (await box(page).count()) await box(page).scrollIntoViewIfNeeded();
    }
    for (const mode of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: mode });
      await page.evaluate((m) => {
        document.documentElement.classList.toggle("dark", m === "dark");
        document.documentElement.classList.toggle("light", m === "light");
      }, mode);
      await page.waitForTimeout(400);
      await page.screenshot({ path: `${dir}/${name}-${width}-${mode}.png` });
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test("the sample data of a step is still there when the draft opens again", async ({ page }) => {
  test.setTimeout(200_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const server = await open(page);
  await pick(page, "start");
  await expect(page.getByText("Trigger kinds")).toBeVisible();
  await expect(box(page)).toHaveCount(0);
  await pick(page, "agent");
  await box(page).fill('{"result": "A new patient", "test_stub": true}');
  await expect(card(page, "agent").getByText("sample data")).toBeVisible();
  await shoot(page, "typed", "Step");
  await save(page).click();
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeDisabled();
  expect(server.graph.nodes[1].data).toEqual({
    label: "Read the request", config: { agent: "orchestrator", message: "Read it" },
    pin: { result: "A new patient", test_stub: true },
  });
  expect(server.graph.nodes.filter((n) => "pin" in n.data)).toHaveLength(1);

  await load(page);
  await expect(card(page, "agent").getByText("sample data")).toBeVisible();
  await pick(page, "agent");
  await expect(box(page)).toHaveValue('{\n  "result": "A new patient",\n  "test_stub": true\n}');

  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  await expect(page.getByText("did not run in this safe test, and gave its sample data")).toHaveCount(1);
  await expect(page.getByText('→ {"result":"A new patient","test_stub":true}')).toBeVisible();
  await expect(page.getByText("did not run in this safe test", { exact: true })).toHaveCount(1);
  await expect(card(page, "agent").getByText("skipped", { exact: true })).toBeVisible();
  await shoot(page, "safe-test");

  await page.getByRole("button", { name: "Clear the sample data" }).click();
  await expect(box(page)).toHaveValue("");
  await expect(card(page, "agent").getByText("sample data")).toHaveCount(0);
  await save(page).click();
  await expect.poll(() => server.graph.nodes.some((n) => "pin" in n.data)).toBe(false);
});

test("a null is sample data too", async ({ page }) => {
  test.setTimeout(150_000);
  const server = await open(page);
  await pick(page, "send");
  await box(page).fill("null");
  await save(page).click();
  await expect.poll(() => server.saves).toBe(1);
  expect(server.graph.nodes[2].data).toHaveProperty("pin", null);
  await load(page);
  await pick(page, "send");
  await expect(box(page)).toHaveValue("null");
});

test("a wrong text stays in the box, and nothing is saved while it is there", async ({ page }) => {
  test.setTimeout(150_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const server = await open(page);
  await pick(page, "agent");
  await box(page).fill('{"result": "A new');
  await expect(box(page)).toHaveAttribute("aria-invalid", "true");
  await pick(page, "send");
  await expect(box(page)).toHaveValue("");
  await save(page).click();
  const words = page.getByRole("status").getByText('Nothing is saved. The sample data of the step "Read the request" needs a change.');
  await expect(words).toBeVisible();
  await expect(save(page)).toBeEnabled();
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(words).toBeVisible();
  await pick(page, "agent");
  await expect(box(page)).toHaveValue('{"result": "A new');
  await shoot(page, "wrong", "Step");
  expect([server.saves, server.tests]).toEqual([0, 0]);
  await box(page).fill('{"result": "A new patient"}');
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  expect([server.saves, server.tests]).toEqual([1, 1]);
});

test("an answer of the Copilot keeps the box of the canvas", async ({ page }) => {
  test.setTimeout(150_000);
  const server = await open(page);
  await pick(page, "agent");
  await box(page).fill('"not saved yet"');
  await page.getByPlaceholder("Describe an automation to generate", { exact: false }).fill("Rename the first step");
  await page.getByRole("button", { name: "Generate" }).click();
  await expect(card(page, "agent").getByText("Read each request")).toBeVisible();
  await pick(page, "agent");
  await expect(box(page)).toHaveValue('"not saved yet"');
  await save(page).click();
  await expect.poll(() => server.graph.nodes[1].data.pin).toBe("not saved yet");
});

test("an undo of the Copilot gives back the wrong text of a removed step", async ({ page }) => {
  test.setTimeout(150_000);
  const server = await open(page);
  server.drop = "agent";
  await pick(page, "agent");
  await box(page).fill('{"result": "half');
  await page.getByPlaceholder("Describe an automation to generate", { exact: false }).fill("Remove the first step");
  await page.getByRole("button", { name: "Generate" }).click();
  await expect(card(page, "agent")).toHaveCount(0);
  await page.getByRole("button", { name: /undo/i }).first().click();
  await expect(card(page, "agent")).toHaveCount(1);
  await pick(page, "agent");
  await expect(box(page)).toHaveValue('{"result": "half');
  await save(page).click();
  await expect(page.getByRole("status").getByText("Nothing is saved.", { exact: false })).toBeVisible();
  expect(server.saves).toBe(0);
});

test("each button that saves first shows the full words of a refused save", async ({ page }) => {
  test.setTimeout(200_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const server = await open(page);
  const refusals: Record<string, [number, string]> = {
    Save: [422, 'The sample data of the step "Read the request" has too many levels. The limit is 40.'],
    Validate: [422, "The words of a refused check, in full."],
    Test: [413, "Graph too large"],
    "Safe test": [422, "The words of a refused safe test, in full."],
    Publish: [413, "The words of a refused publish, in full."],
  };
  await pick(page, "agent");
  await box(page).fill("1");
  for (const [name, refuse] of Object.entries(refusals)) {
    server.refuse = refuse;
    await page.getByRole("button", { name, exact: true }).first().click();
    await expect(page.getByRole("status").getByText(refuse[1])).toBeVisible();
    if (name === "Save") await shoot(page, "refused");
  }
  expect([server.saves, server.tests]).toEqual([0, 0]);
});
