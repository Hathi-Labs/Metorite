/**
 * The safe test of the workflow editor (FO-61a, workflows_app.md §16.5).
 *
 * "Safe test" and "Run again safely" call the safe door only, and never `/run`,
 * which runs each step for real. The console says that nothing was sent, which
 * steps did not run, and which step had no data to read.
 *
 * Mutations this file catches (R7):
 * - "Safe test" calls `/run`;
 * - "Run again safely" sends the sample payload in place of the run id;
 * - the page does not read the run detail, so the "no data" words are lost.
 *
 * `SAFE_SHOTS=<folder>` writes the captures.
 */
import { expect, test, type Page } from "@playwright/test";

const NODES = [
  ["start", "trigger", "Booking asked", {}],
  ["agent", "agent", "Read the request", { agent: "orchestrator", message: "Read it" }],
  ["check", "condition", "Is it urgent?", { left: "{{agent.result}}", op: "not_empty" }],
] as const;

const WORKFLOW = {
  id: "wf1", name: "Clinic booking", description: "", owner_email: "you@example.com",
  status: "draft", latest_version: null, variables: {}, triggers: [], versions: [],
  graph: {
    nodes: NODES.map(([id, type, label, config], i) => ({
      id, type, position: { x: i * 280, y: 0 }, data: { label, config },
    })),
    edges: [
      { id: "e1", source: "start", target: "agent" },
      { id: "e2", source: "agent", target: "check" },
    ],
  },
};

const RUN = {
  id: "run-safe", workflow_id: "wf1", workflow_name: "Clinic booking", version: 0,
  trigger_kind: "manual", run_mode: "safe", status: "succeeded", error: null,
  started_by: "you@example.com", started_at: "2026-12-25T09:00:00Z",
  finished_at: "2026-12-25T09:00:01Z", trigger_payload: {}, output: null,
  node_results: {
    start: { status: "ok", output: { patient: "A" }, duration_ms: 1 },
    agent: { status: "ok", output: { test_stub: true }, duration_ms: 0 },
    check: { status: "ok", output: { result: true }, duration_ms: 0, no_data_from: ["agent"] },
  },
};
const PAST = {
  ...RUN, id: "run-past", run_mode: null, trigger_kind: "webhook", version: 1,
  node_results: {
    start: { status: "ok", output: { patient: "B" }, duration_ms: 1 },
    agent: { status: "ok", output: { result: "The tooth hurts since yesterday." }, duration_ms: 3900 },
    check: { status: "ok", output: { result: true }, duration_ms: 0 },
  },
};

const frame = (e: object) => `data: ${JSON.stringify(e)}\n\n`;

async function open(page: Page): Promise<{ path: string; body: unknown }[]> {
  const posts: { path: string; body: unknown }[] = [];
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/workflows/wf1/safe-test" || path === "/api/workflows/wf1/run") {
      posts.push({ path, body: req.postDataJSON() });
      return route.fulfill({ status: 202, json: { run_id: "run-safe", status: "running", version: 0 } });
    }
    if (path === "/api/workflows/runs/run-safe/stream") {
      return route.fulfill({
        contentType: "text/event-stream",
        body:
          NODES.map(([id]) => {
            const { no_data_from: _, ...r } = { no_data_from: [], ...RUN.node_results[id] };
            return frame({ event: "node", node_id: id, ...r });
          }).join("") + frame({ event: "run", status: "succeeded" }),
      });
    }
    if (path === "/api/workflows/runs/run-safe") return route.fulfill({ json: RUN });
    if (path === "/api/workflows/runs/run-past") return route.fulfill({ json: PAST });
    if (path === "/api/workflows/wf1/runs") return route.fulfill({ json: [RUN, PAST] });
    if (path === "/api/workflows/wf1") return route.fulfill({ json: WORKFLOW });
    if (path === "/api/workflows/catalog") {
      return route.fulfill({ json: { agents: [], modules: [], integrations: [], tools: [] } });
    }
    if (/^\/api\/(notes|chat|agent|apps)\//.test(path)) return route.fulfill({ json: [] });
    return route.fulfill({ json: { rows: [], items: [], total: 0 } });
  });
  await page.goto("/studio/workflows/wf1");
  return posts;
}

async function shoot(page: Page, name: string) {
  const dir = process.env.SAFE_SHOTS;
  if (!dir) return;
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(300);
    const shut = page.getByRole("button", { name: "Expand console" });
    if (await shut.count()) await shut.click();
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

test("a safe test calls the safe door, and says what did not run", async ({ page }) => {
  test.setTimeout(150_000);
  const posts = await open(page);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  await expect(page.getByText("did not run in this safe test")).toHaveCount(1);
  const step = page.locator('.react-flow__node[data-id="agent"]');
  await expect(step.getByText("skipped", { exact: true })).toBeVisible();
  await expect(step.getByText("done", { exact: true })).toHaveCount(0);
  await expect(page.getByText("no data from agent, so this result may differ in a real run")).toBeVisible();
  expect(posts).toEqual([{ path: "/api/workflows/wf1/safe-test", body: { payload: { body: "example" } } }]);
  await shoot(page, "done");
});

test("a past run goes again as a safe test, with its own input", async ({ page }) => {
  test.setTimeout(150_000);
  const posts = await open(page);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "History", exact: true }).click();
  const rows = page.getByTitle("Inspect this run", { exact: false });
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0).getByText("Safe test")).toBeVisible();
  await expect(rows.nth(1).getByText("Safe test")).toHaveCount(0);
  await shoot(page, "history");
  await rows.nth(1).click();
  await expect(page.getByText("run succeeded")).toBeVisible();
  await shoot(page, "past");
  await page.getByRole("button", { name: "Run again safely" }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  expect(posts).toEqual([{ path: "/api/workflows/wf1/safe-test", body: { from_run_id: "run-past" } }]);
});
