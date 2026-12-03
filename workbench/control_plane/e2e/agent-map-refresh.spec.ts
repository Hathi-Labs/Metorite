import { expect, test, type Page } from "@playwright/test";

/**
 * AMR-12a (task 4340) — a refresh never empties the Agents map.
 *
 * The 30 s poll and a window `focus` event share one `load`. Each refresh
 * rebuilds the controlled node list. Before AMR-12 the new node objects had
 * no `measured` size and no handle bounds, so React Flow drew 0 edges until a
 * re-measure landed (40 ms to 3 s, or never). AMR-12 spreads `flowNodeFrame`
 * into each node. `agentLines.test.ts` pins that data. This spec pins the
 * runtime: the node list that React Flow holds keeps its size, and the lines
 * stay drawn, on every frame after a refresh.
 *
 * The check reads the React Flow store through the React fiber of
 * `.react-flow`, because the store is the only place where `measured` shows.
 * No production code carries a test hook.
 *
 * Mutation that turns it red: remove `...flowNodeFrame(node)` from the node
 * list in `AgentGraphLens.tsx` (the first test, at the first frame of a refresh).
 *
 * Run it by name:
 *
 *     npx playwright test e2e/agent-map-refresh.spec.ts --project=chromium
 */

const TEAMS = 8;
const REFRESHES = 6;
const TOPS = ["pipeline", "router", "fan_out", "orchestrator_workers", "creator_critic", "hierarchical", "swarm", "debate"];
const ROLES = ["builder", "builder", "builder", "verifier", "reviewer", "merger"];
const KIND: Record<string, string> = { builder: "dispatched_by", verifier: "verifies", reviewer: "reviews", merger: "merges" };

/** A map of several teams: one orchestrator and six agents each, with lines. */
function mapOverview() {
  const sessions: Record<string, unknown>[] = [];
  const runs: Record<string, unknown>[] = [];
  const lines: Record<string, unknown>[] = [];
  const people = ["ana", "ben", "cy", "dee"].map((p) => `${p}@x.test`);
  const at = new Date().toISOString();
  for (let t = 0; t < TEAMS; t++) {
    const person = people[t % people.length];
    const top = TOPS[t % TOPS.length];
    const team = `team-${t}`;
    const o = `o${t}`;
    sessions.push({ id: o, person, name: `Lead ${t}`, client: "Claude Code", state: "working", last_at: at, run_count: 1, quiet_count: 0, host: `box-${t % 4}`, model: "opus", role: "orchestrator", team, topology: top });
    runs.push({ run_id: `r-${o}`, session_id: o, task_id: `t-${o}`, task_number: 100 + t, title: `Team ${t} task`, state: "working", quiet: false, age: 60 });
    ROLES.forEach((role, k) => {
      const id = `a${t}-${k}`;
      sessions.push({ id, person, name: `Agent ${t}.${k}`, client: "Claude Code", state: k % 3 ? "working" : "waiting", last_at: at, run_count: 1, quiet_count: 0, host: `box-${t % 4}`, model: "sonnet", role, team });
      runs.push({ run_id: `r-${id}`, session_id: id, task_id: `t-${id}`, task_number: 1000 + t * 10 + k, title: `Work ${t}.${k}`, state: "working", quiet: false, age: 30 });
      lines.push({ from: o, to: id, kind: KIND[role] });
      if (k > 0 && top === "pipeline") lines.push({ from: `a${t}-${k - 1}`, to: id, kind: "hands_off_to" });
    });
  }
  return { sessions, runs, lines, children: [], count: runs.length, truncated: false, viewer: "admin" };
}

const KNOWN = ["/tasks", "/calendar", "/email", "/projects", "/people", "/chat"];
const ME = "ana@x.test";
const MEMBER = { authenticated: true, email: ME, name: "Ana", is_active: true, is_admin: true, features: ["tasks", "projects", "chat", "people", "calendar"], permissions: [], capabilities: [], roles: ["admin"], organization: { id: "org1", slug: "acme", display_name: "Acme" } };
const SHELL = { preset: "engineer", answered: "answered", pins: KNOWN, known: KNOWN, cardOrder: null, newOrder: null, agent_lenses: true };
const TREE = {
  rows: [
    {
      id: "sp", name: "Firmware", description: "", parent_project_id: null, can_delete: true, tasks: 0, done: 0, cancelled: 0,
      children: [{ id: "p1", name: "Launch", description: "", parent_project_id: "sp", can_delete: true, kind: "project", work_style: "flow", tasks: 0, done: 0, cancelled: 0 }],
    },
  ],
  total: 1,
  personal: [],
};

/** Stubs every read of the page. `reads.map` counts the map reads. */
async function stub(page: Page) {
  const reads = { map: 0 };
  const map = mapOverview();
  await page.addInitScript(() => {
    for (const k of ["cc-shell-bar", "cc-shell-nav", "cc-shell-dock", "cc-shell-chat", "cc-my-day", "cc-my-day-feed"]) {
      localStorage.setItem(k, "1");
    }
  });
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (p === "/api/projects/agents/overview") {
      if (url.searchParams.get("shape") === "map") {
        reads.map++;
        return json(map);
      }
      return json({ agents: [], count: 0, truncated: false });
    }
    if (p === "/api/projects/tree") return json(TREE);
    if (p === "/api/auth/me/shell") return json(SHELL);
    if (p === "/api/auth/me") return json(MEMBER);
    if (p === "/api/auth/session") return json({ user: { email: ME, name: "Ana" }, expires: "2099-01-01T00:00:00.000Z" });
    if (p === "/api/health") return json({ gateway: "up" });
    if (p === "/api/accounts") return json({ enabled: false });
    if (p === "/api/settings/branding") return json({ logo: null, updatedBy: "", updatedAt: "" });
    if (p.startsWith("/api/projects/notifications")) return json({ rows: [], total: 0, unread: { total: 0, mentions: 0 } });
    if (/^\/api\/(notes|chat|agent|apps|email\/accounts)\b/.test(p)) return json([]);
    return json({ rows: [], items: [], total: 0, links: [], subtasks: [], children: [], buckets: [] });
  });
  return reads;
}

/** Opens Launch, then the Agents map in All mode, and waits for the lines. */
async function openMap(page: Page) {
  await page.goto("/projects", { waitUntil: "domcontentloaded" });
  // A cold dev page can still hydrate while the tree draws, so a click may land on a dead node. Click again until the next row shows.
  const launch = page.getByText("Launch", { exact: true }).first();
  await expect(async () => {
    if (!(await launch.isVisible())) await page.getByText("Firmware", { exact: true }).first().click({ timeout: 5_000 });
    await expect(launch).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 120_000 });
  await launch.click();
  await page.getByText("Agents", { exact: true }).first().click();
  await page.getByText("All", { exact: true }).first().click();
  await page.waitForSelector("[data-agent-graph]");
  await expect.poll(() => drawn(page), { timeout: 60_000 }).toBeGreaterThan(0);
}

const drawn = (page: Page) => page.locator("path.react-flow__edge-path").count();

/**
 * Fires a `focus` event (a refresh) and watches the React Flow store on every
 * animation frame for `ms`. Returns the lowest count of measured nodes and of
 * drawn lines seen, and how many nodes the store holds.
 */
function refreshAndWatch(page: Page, ms: number) {
  return page.evaluate((span) => new Promise<{ nodes: number; minMeasured: number; minEdges: number; minHandled: number; handled0: number }>((resolve, reject) => {
    const root = document.querySelector(".react-flow") as (Element & Record<string, unknown>) | null;
    if (!root) return reject(new Error("no .react-flow"));
    const key = Object.keys(root).find((k) => k.startsWith("__reactFiber$"));
    let f = (key ? root[key] : null) as { memoizedProps?: { value?: unknown }; return?: unknown } | null;
    let store: FlowStoreProbe | null = null;
    while (f && !store) {
      const v = f.memoizedProps && f.memoizedProps.value;
      if (v && typeof (v as FlowStoreProbe).getState === "function") store = v as FlowStoreProbe;
      f = f.return as typeof f;
    }
    if (!store) return reject(new Error("no React Flow store"));
    const st = store;
    const look = () => {
      let measured = 0;
      let handled = 0;
      let nodes = 0;
      st.getState().nodeLookup.forEach((n) => {
        nodes++;
        if ((n.measured?.width ?? 0) > 0 && (n.measured?.height ?? 0) > 0) measured++;
        // A line needs handle bounds, or the handles that the node declares.
        const h = n.internals.handleBounds;
        const declared = n.internals.userNode?.handles;
        if ((declared && declared.length) || (h && ((h.source && h.source.length) || (h.target && h.target.length)))) handled++;
      });
      return { nodes, measured, handled, edges: document.querySelectorAll("path.react-flow__edge-path").length };
    };
    const t0 = performance.now();
    const first = look();
    let minMeasured = first.measured;
    let minEdges = first.edges;
    let minHandled = first.handled;
    window.dispatchEvent(new Event("focus"));
    const tick = () => {
      const q = look();
      minMeasured = Math.min(minMeasured, q.measured);
      minEdges = Math.min(minEdges, q.edges);
      minHandled = Math.min(minHandled, q.handled);
      if (performance.now() - t0 >= span) return resolve({ nodes: q.nodes, minMeasured, minEdges, minHandled, handled0: first.handled });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }), ms);
}

/** The slice of a React Flow node that the check reads. */
type FlowNodeProbe = {
  measured?: { width?: number; height?: number };
  internals: {
    handleBounds?: { source?: unknown[]; target?: unknown[] };
    userNode?: { handles?: unknown[] };
  };
};
type FlowStoreProbe = { getState: () => { nodeLookup: Map<string, FlowNodeProbe> } };

const transform = (page: Page) => page.locator(".react-flow__viewport").evaluate((el) => (el as HTMLElement).style.transform);

test.describe("Agents map refresh (task 4340)", () => {
  test.setTimeout(180_000);

  test("a refresh keeps every node sized and every line drawn", async ({ page }) => {
    const reads = await stub(page);
    await openMap(page);
    const before = await drawn(page);
    expect(before).toBeGreaterThan(0);

    for (let i = 1; i <= REFRESHES; i++) {
      const readsBefore = reads.map;
      const seen = await refreshAndWatch(page, 400);
      // The refresh really ran: the page read the map again.
      await expect.poll(() => reads.map, { timeout: 15_000 }).toBeGreaterThan(readsBefore);
      expect(seen.nodes, `refresh ${i}: nodes in the store`).toBeGreaterThan(0);
      // On every frame, every node keeps a size and handle bounds.
      expect(seen.minMeasured, `refresh ${i}: lowest measured nodes on a frame`).toBe(seen.nodes);
      // Some nodes carry no line, so the bar is the count before the refresh.
      expect(seen.handled0, `refresh ${i}: nodes with handles before the refresh`).toBeGreaterThan(0);
      expect(seen.minHandled, `refresh ${i}: lowest nodes with handles on a frame`).toBe(seen.handled0);
      // On every frame, the lines stay drawn.
      expect(seen.minEdges, `refresh ${i}: lowest drawn lines on a frame`).toBeGreaterThan(0);
      await expect.poll(() => drawn(page), { timeout: 15_000, message: `refresh ${i}: lines after the refresh` }).toBe(before);
    }
  });

  test("Fit still moves the viewport after the refreshes", async ({ page }) => {
    const reads = await stub(page);
    await openMap(page);
    for (let i = 0; i < REFRESHES; i++) {
      const readsBefore = reads.map;
      await refreshAndWatch(page, 150);
      await expect.poll(() => reads.map, { timeout: 15_000 }).toBeGreaterThan(readsBefore);
    }
    const zoomIn = page.getByRole("button", { name: "Zoom in" }).first();
    const fit = page.getByRole("button", { name: "Fit", exact: true }).first();
    const t0 = await transform(page);
    await zoomIn.click();
    await expect.poll(() => transform(page), { timeout: 10_000 }).not.toBe(t0);
    const zoomed = await transform(page);
    await fit.click();
    await expect.poll(() => transform(page), { timeout: 10_000 }).not.toBe(zoomed);
    expect(await drawn(page)).toBeGreaterThan(0);
  });
});
