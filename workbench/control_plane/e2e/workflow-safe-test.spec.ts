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
 * - the page does not read the run detail, so the "no data" words are lost;
 * - a late detail of an older test changes a newer one (`testSeq`);
 * - a second press starts a second run (`testLock`, `canRunAgain`);
 * - the phone menu offers "Safe test" while a test starts;
 * - a failed save leaves the buttons dead (the unlock in `finally`);
 * - a past real run reads "Nothing was sent" after a safe test;
 * - a safe test saves a trigger, which goes live at once (`save("draft")`);
 * - a late answer of the history covers a real run (`inspectSeq`);
 * - a stream that breaks says nothing (`es.onerror`).
 *
 * `CAPTURE_DIR=<folder>` writes the captures.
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

const REAL_NODES = NODES.map(([id]) => ({ event: "node", node_id: id, status: "ok", output: { real: id } }));

const frame = (e: object) => `data: ${JSON.stringify(e)}\n\n`;

/** What a test makes slow or broken. Each one is off at the start. */
interface Faults {
  save?: Promise<void>; saveFails?: boolean; detail?: Promise<void>; detailFails?: boolean;
  streamBreaks?: boolean; saves?: Record<string, unknown>[];
}

async function open(page: Page, faults: Faults = {}): Promise<{ path: string; body: unknown }[]> {
  const posts: { path: string; body: unknown }[] = [];
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/workflows/wf1/safe-test" || path === "/api/workflows/wf1/run") {
      posts.push({ path, body: req.postDataJSON() });
      const run_id = path.endsWith("/run") ? "run-real" : "run-safe";
      return route.fulfill({ status: 202, json: { run_id, status: "running", version: 0 } });
    }
    if (path === "/api/workflows/runs/run-real/stream") {
      return route.fulfill({
        contentType: "text/event-stream",
        body: REAL_NODES.map(frame).join("") + frame({ event: "run", status: "succeeded" }),
      });
    }
    if (path === "/api/workflows/runs/run-safe/stream") {
      if (faults.streamBreaks) {
        return route.fulfill({ contentType: "text/event-stream", body: frame({ event: "node", node_id: "start", status: "ok" }) });
      }
      return route.fulfill({
        contentType: "text/event-stream",
        body:
          NODES.map(([id]) => {
            // The stream carries no "no data" mark, as on the server.
            return frame({ event: "node", node_id: id, ...RUN.node_results[id], no_data_from: undefined });
          }).join("") + frame({ event: "run", status: "succeeded" }),
      });
    }
    if (path === "/api/workflows/runs/run-safe") {
      await faults.detail;
      return faults.detailFails ? route.fulfill({ status: 500, json: {} }) : route.fulfill({ json: RUN });
    }
    if (path === "/api/workflows/runs/run-past") return route.fulfill({ json: PAST });
    if (path === "/api/workflows/wf1/runs") return route.fulfill({ json: [RUN, PAST] });
    if (path === "/api/workflows/wf1") {
      if (req.method() !== "GET") faults.saves?.push(req.postDataJSON());
      if (req.method() !== "GET") await faults.save;
      if (req.method() !== "GET" && faults.saveFails) return route.fulfill({ status: 500, json: {} });
      return route.fulfill({ json: WORKFLOW });
    }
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
  const dir = process.env.CAPTURE_DIR;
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
  await expect(page.getByText("no data from Read the request, so this result may differ in a real run")).toBeVisible();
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

test("a late answer of a safe test never changes a newer real run", async ({ page }) => {
  test.setTimeout(150_000);
  let release = () => {};
  const faults: Faults = { detail: new Promise<void>((r) => (release = r)) };
  const posts = await open(page, faults);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await expect(page.getByText("run succeeded")).toBeVisible();
  const answered = page.waitForResponse("**/api/workflows/runs/run-safe");
  release();
  await answered;
  await page.waitForTimeout(300);
  await expect(page.getByText("Nothing was sent")).toHaveCount(0);
  await expect(page.getByText("no data from")).toHaveCount(0);
  await expect(page.getByText('{"real":"agent"}')).toBeVisible();
  expect(posts.map((p) => p.path)).toEqual(["/api/workflows/wf1/safe-test", "/api/workflows/wf1/run"]);
});

test("one test at a time, and a past real run never reads as safe", async ({ page }) => {
  test.setTimeout(150_000);
  let release = () => {};
  const faults: Faults = {};
  const posts = await open(page, faults);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  await page.getByRole("button", { name: "History", exact: true }).click();
  await page.getByTitle("Inspect this run", { exact: false }).nth(1).click();
  await expect(page.getByText("run succeeded")).toBeVisible();
  await expect(page.getByText("Nothing was sent")).toHaveCount(0);

  // The name changes, so the test must save first, and the save is slow.
  faults.save = new Promise<void>((r) => (release = r));
  await page.locator('input[value="Clinic booking"]').fill("Clinic booking 2");
  await page.getByRole("button", { name: "Test", exact: true }).click();
  // The past run leaves the console at the press, and no row opens meanwhile.
  await expect(page.getByRole("button", { name: "Run again safely" })).toHaveCount(0);
  await page.getByRole("button", { name: "History", exact: true }).click();
  await expect(page.getByTitle("Inspect this run", { exact: false }).first()).toBeDisabled();
  await page.getByRole("button", { name: "Run console", exact: true }).click();
  expect(posts).toHaveLength(1);
  release();
  await expect(page.getByText('{"real":"agent"}')).toBeVisible();
  await expect(page.getByText("Nothing was sent")).toHaveCount(0);
  expect(posts.map((p) => p.path)).toEqual(["/api/workflows/wf1/safe-test", "/api/workflows/wf1/run"]);
});

test("a lost run detail says so, and a phone has Safe test in its menu", async ({ page }) => {
  test.setTimeout(150_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const posts = await open(page, { detailFails: true });
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "More for Clinic booking" }).click();
  await page.getByText("Safe test: sends nothing").click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  await expect(page.getByRole("status").getByText("could not read which steps had no data")).toBeVisible();
  expect(posts.map((p) => p.path)).toEqual(["/api/workflows/wf1/safe-test"]);
});

test("a phone offers no Safe test while a real test starts", async ({ page }) => {
  test.setTimeout(150_000);
  await page.setViewportSize({ width: 390, height: 844 });
  let release = () => {};
  const faults: Faults = { save: new Promise<void>((r) => (release = r)) };
  const posts = await open(page, faults);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.locator('input[value="Clinic booking"]').fill("Clinic booking 2");
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: "More for Clinic booking 2" }).click();
  await expect(page.getByText("Delete workflow")).toBeVisible();
  await expect(page.getByText("Safe test: sends nothing")).toHaveCount(0);
  await page.keyboard.press("Escape");
  release();
  await expect(page.getByText("run succeeded")).toBeVisible();
  expect(posts.map((p) => p.path)).toEqual(["/api/workflows/wf1/run"]);
});

test("after a failed save, the next test goes", async ({ page }) => {
  test.setTimeout(150_000);
  const faults: Faults = { saveFails: true };
  const posts = await open(page, faults);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.locator('input[value="Clinic booking"]').fill("Clinic booking 2");
  const safe = page.getByRole("button", { name: "Safe test", exact: true });
  const failed = page.waitForResponse((r) => r.status() === 500);
  await safe.click();
  await failed;
  await expect(safe).toBeEnabled();
  expect(posts).toEqual([]);
  faults.saveFails = false;
  await safe.click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  expect(posts).toHaveLength(1);
});

test("a safe test never saves a trigger, and the change stays to save", async ({ page }) => {
  test.setTimeout(150_000);
  const saves: Record<string, unknown>[] = [];
  await open(page, { saves });
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByTitle("Configure triggers").click();
  await page.getByRole("button", { name: "Add event" }).click();
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  expect(saves).toHaveLength(1);
  expect(Object.keys(saves[0]).sort()).toEqual(["graph", "name"]);
  const save = page.getByRole("button", { name: "Save", exact: true });
  await expect(save).toBeEnabled();
  await save.click();
  await expect.poll(() => saves.length).toBe(2);
  expect(saves[1].triggers).toHaveLength(1);
});

test("a trigger that changes during the save stays to save", async ({ page }) => {
  test.setTimeout(150_000);
  let release = () => {};
  const faults: Faults = { saves: [], save: new Promise<void>((r) => (release = r)) };
  await open(page, faults);
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByTitle("Configure triggers").click();
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await page.getByRole("button", { name: "Add event" }).click();
  release();
  await expect(page.getByText("Safe test done. Nothing was sent.")).toBeVisible();
  const save = page.getByRole("button", { name: "Save", exact: true });
  await expect(save).toBeEnabled();

  // The same for a full save: the second event came after its press.
  faults.save = new Promise<void>((r) => (release = r));
  await save.click();
  await expect.poll(() => faults.saves?.length).toBe(2);
  await page.getByRole("button", { name: "Add event" }).click();
  release();
  await expect(save).toBeEnabled();
  await save.click();
  await expect.poll(() => faults.saves?.length).toBe(3);
  expect(faults.saves?.[2].triggers).toHaveLength(2);
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeDisabled();
});

test("a late answer of the history never covers a real run", async ({ page }) => {
  test.setTimeout(150_000);
  let release = () => {};
  const posts = await open(page, { detail: new Promise<void>((r) => (release = r)) });
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "History", exact: true }).click();
  await page.getByTitle("Inspect this run", { exact: false }).nth(0).click();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: "Run console", exact: true }).click();
  await expect(page.getByText("run succeeded")).toBeVisible();
  const answered = page.waitForResponse("**/api/workflows/runs/run-safe");
  release();
  await answered;
  await page.waitForTimeout(300);
  await expect(page.getByText("Nothing was sent")).toHaveCount(0);
  await expect(page.getByText('{"real":"agent"}')).toBeVisible();
  await expect(page.locator('.react-flow__node[data-id="agent"]').getByText("skipped", { exact: true })).toHaveCount(0);
  expect(posts.map((p) => p.path)).toEqual(["/api/workflows/wf1/run"]);
});

test("a test whose stream breaks says so, and never says that nothing was sent", async ({ page }) => {
  test.setTimeout(150_000);
  await open(page, { streamBreaks: true });
  await expect(page.locator(".react-flow__node")).toHaveCount(3, { timeout: 90_000 });
  await page.getByRole("button", { name: "Safe test", exact: true }).click();
  await expect(page.getByText("The page lost this run before its end. Open it from History.")).toBeVisible();
  await expect(page.getByText("Nothing was sent")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Safe test", exact: true })).toBeEnabled();
});
