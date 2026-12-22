/**
 * The Map layout on the REAL CRM page (CRX rung 11d, task 6243), with the reads of `/api/crm/**`
 * stubbed, and the fixture street map served at `/api/maps/tiles`.
 *
 * It opens `/crm?tab=leads&layout=map` and `/crm?layout=map` (Deals) and checks what the harness
 * cannot: the filter bar and the layout switch beside the map, the bulk bar after "Select in view",
 * and the sheet of a phone. `MAP_SHOTS_DIR` names a folder for the captures of the PR.
 */
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { serveMapFiles, WEBGL_ARGS } from "./maps/mapHarness";
import { stubApi } from "./visual/harness";

test.use({
  launchOptions: {
    args: WEBGL_ARGS,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
  },
});
test.describe.configure({ mode: "serial" });
test.setTimeout(120_000);

const SHOTS = process.env.MAP_SHOTS_DIR;
const shot = (page: Page, name: string) => (SHOTS ? page.screenshot({ path: path.join(SHOTS, `${name}.png`) }) : Promise.resolve(undefined));

const ADMIN = {
  authenticated: true,
  email: "admin@example.com",
  name: "Asha Rao",
  is_admin: true,
  features: ["crm"],
  permissions: [],
  capabilities: ["admin:access:manage"],
  roles: ["owner"],
  organization: { id: "org1", slug: "acme", display_name: "Acme Works" },
};

const DEAL_STATUSES = [
  { id: "s1", name: "Qualified", type: "open", color: "blue", position: 1, probability: 30 },
  { id: "s2", name: "Proposal", type: "open", color: "amber", position: 2, probability: 60 },
  { id: "s3", name: "Won", type: "won", color: "green", position: 3, probability: 100 },
  { id: "s4", name: "Lost", type: "lost", color: "red", position: 4, probability: 0 },
];
const LEAD_STATUSES = [
  { id: "l1", name: "New", type: "open", color: "blue", position: 1 },
  { id: "l2", name: "Contacted", type: "open", color: "violet", position: 2 },
];
const CITIES: [string, number, number][] = [
  ["Mumbai", 19.08, 72.88], ["Pune", 18.52, 73.86], ["Bengaluru", 12.97, 77.59], ["Chennai", 13.08, 80.27],
  ["Hyderabad", 17.39, 78.49], ["Delhi", 28.61, 77.21], ["Ahmedabad", 23.02, 72.57], ["Kolkata", 22.57, 88.36],
  ["Jaipur", 26.91, 75.79], ["Kochi", 9.93, 76.27],
];
const NAMES = ["Kite", "Banyan", "Saffron", "Indigo", "Monsoon", "Peacock", "Lotus", "Teak", "Coral", "Jade"];
const KINDS = ["Interiors", "Labs", "Foods", "Textiles", "Motors", "Clinics"];
const OWNERS = ["meera@acme.example", "ravi@acme.example", "dev@acme.example"];

type Wire = Record<string, unknown>;
function build(entity: "deals" | "leads"): Wire[] {
  const rows: Wire[] = [];
  CITIES.forEach(([city, lat, lng], c) => {
    for (let i = 0; i < 9; i++) {
      const n = rows.length;
      const statuses = entity === "deals" ? DEAL_STATUSES : LEAD_STATUSES;
      const st = statuses[(n + c) % statuses.length];
      rows.push({
        id: `${entity[0]}${n}`,
        name: `${NAMES[n % NAMES.length]} ${KINDS[(n + c) % KINDS.length]}`,
        lat: lat + ((n * 37) % 100) / 1000 - 0.05,
        lng: lng + ((n * 53) % 100) / 1000 - 0.05,
        precision: n % 7 === 3 ? "city" : "pin",
        kind: st.type,
        status_id: st.id,
        owner: OWNERS[n % OWNERS.length],
        ...(entity === "deals" ? { amount: (1 + (n % 20)) * 100000, currency: n % 11 === 4 ? "USD" : "INR", from: "company", company_id: `co${n}`, contact_id: `ct${n}` } : {}),
        city,
      });
    }
  });
  return rows;
}
const POINTS = { deals: build("deals"), leads: build("leads") };

function mapAnswer(entity: "deals" | "leads", unplaced: boolean) {
  const rows = POINTS[entity].map(({ city: _c, ...p }) => p);
  const base = { entity, limit: 20000, total: rows.length + 12, with_point: rows.length, no_place: 12, in_view: rows.length, bubbles: [] };
  if (unplaced) return { ...base, mode: "unplaced", points: rows.slice(0, 12).map((r) => ({ ...r, lat: null, lng: null })) };
  return { ...base, mode: "points", points: rows };
}

function listRow(entity: "deals" | "leads", p: Wire) {
  const statuses = entity === "deals" ? DEAL_STATUSES : LEAD_STATUSES;
  const st = statuses.find((s) => s.id === p.status_id)!;
  return entity === "deals"
    ? { id: p.id, name: p.name, status_id: st.id, status_name: st.name, amount: p.amount, currency: p.currency, owner_email: p.owner, organization_name: `${p.city} Works` }
    : { id: p.id, lead_name: p.name, status_id: st.id, status_name: st.name, owner_email: p.owner, email: "x@example.test", phone: "98000 10151" };
}

async function setup(page: Page) {
  await stubApi(page, { "auth/me": ADMIN, health: { gateway: "up" } }, { arrayPaths: /^(notes|chat|agent|apps|agents)\b/ });
  // After the stub: the last route that is added answers first.
  await serveMapFiles(page);
  await page.route("**/api/crm/**", (r) => {
    const url = new URL(r.request().url());
    const p = url.pathname.replace(/^\/api\/crm\//, "");
    let json: unknown = { rows: [], total: 0 };
    const q = url.searchParams;
    if (p === "settings") json = { mode: "native", access: "everyone", access_groups: [] };
    else if (p === "mode") json = { mode: "native", places: true, map: true, bulk: true, entities: { leads: { records: true, turned_off: false }, contacts: { records: true, turned_off: false }, organizations: { records: true, turned_off: false }, deals: { records: true, turned_off: false } } };
    else if (p === "connection") return r.fulfill({ status: 404, contentType: "application/json", body: '{"detail":"Not Found"}' });
    else if (p === "statuses/deal") json = DEAL_STATUSES;
    else if (p === "statuses/lead") json = LEAD_STATUSES;
    else if (p === "owners") json = OWNERS.map((email) => ({ email, name: email.split("@")[0].replace(/^./, (c) => c.toUpperCase()) }));
    else if (p.startsWith("fields/")) json = q.get("layout") ? { fields: [], sections: [] } : [];
    else if (/^(views|lost-reasons|pipelines|modules|tags)/.test(p)) json = [];
    else if (p === "map/deals" || p === "map/leads") json = mapAnswer(p.endsWith("deals") ? "deals" : "leads", q.get("unplaced") === "true");
    else if (p === "deals" || p === "leads") {
      const e = p as "deals" | "leads";
      json = { rows: POINTS[e].slice(0, 25).map((x) => listRow(e, x)), total: POINTS[e].length + 12 };
    } else if (p.startsWith("contacts/")) json = { id: p.split("/")[1], phone: "+91 98000 10151", email: "priya@example.test" };
    else if (p.startsWith("organizations/")) json = { id: p.split("/")[1], phone: "+91 20 5550 0100", place: { city: "Pune", state_name: "Maharashtra", country_code: "IN", pin: "411001" } };
    else if (p.startsWith("deals/") || p.startsWith("leads/")) {
      const [e, id] = p.split("/") as ["deals" | "leads", string];
      const hit = POINTS[e].find((x) => x.id === id);
      json = hit ? { ...listRow(e, hit), place: { city: String(hit.city), state_name: "Maharashtra", country_code: "IN", pin: hit.precision === "pin" ? "411001" : null } } : {};
    }
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(json) });
  });
}

async function ready(page: Page) {
  await expect(page.locator("[data-map-phase]").first()).toHaveAttribute("data-map-phase", "ready", { timeout: 60_000 });
  await page.waitForFunction(() => document.querySelectorAll("canvas").length > 0, null, { timeout: 30_000 });
  await page.waitForTimeout(2500);
}

test("Leads: the filter bar and the layout switch stay beside the map", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await setup(page);
  await page.goto("/crm?tab=leads&layout=map");
  await ready(page);
  const switchBar = page.getByRole("group", { name: /layout/i }).or(page.getByLabel(/layout/i)).first();
  await expect(switchBar).toBeVisible();
  await expect(page.getByTestId("map-list")).toContainText("in view");
  await page.evaluate(() => document.documentElement.classList.add("light"));
  await page.waitForTimeout(1200);
  await shot(page, "1-leads-light-1440");
});

test("Deals: a pin opens its card, Select in view fills the bulk bar", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await setup(page);
  await page.goto("/crm?layout=map&mv=19.07%2C72.87%2C10");
  await ready(page);
  await page.evaluate(() => document.documentElement.classList.add("light"));
  const first = page.getByTestId("map-list").getByRole("button", { name: /^Show .* on the map$/ }).first();
  await first.click();
  await page.waitForTimeout(1800);
  const box = await page.locator("[data-map-phase]").first().boundingBox();
  await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2 - 4);
  await expect(page.getByTestId("map-card")).toBeVisible();
  await expect(page.getByTestId("map-card").getByRole("link", { name: /^Call / })).toBeVisible();
  await shot(page, "2-deals-light-card");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Select in view" }).click();
  await expect(page.getByText(/selected/i).first()).toBeVisible({ timeout: 10_000 });
  await shot(page, "3-deals-bulk-bar");
});

test("Deals: compact density with a violet accent, and dark", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await setup(page);
  await page.goto("/crm?layout=map");
  await ready(page);
  await page.evaluate(() => {
    document.documentElement.classList.add("light");
    document.documentElement.style.fontSize = "92%";
    document.documentElement.style.setProperty("--primary", "#7c3aed");
  });
  await page.waitForTimeout(1200);
  await shot(page, "4-deals-compact-violet");
  await page.evaluate(() => document.documentElement.classList.remove("light"));
  await page.waitForTimeout(1200);
  await shot(page, "5-deals-dark");
});

/** Three companies near Mumbai. The place of each record is in Delhi, so "Customers nearby" moves. */
const COMPANY_NAMES = ["Harbour One", "Harbour Two", "Harbour Three"];
const COMPANIES = COMPANY_NAMES.map((name, i) => ({
  id: `o${i}`, name, lat: 19.07 + i / 100, lng: 72.87, precision: "pin", kind: "open", status_id: null, owner: OWNERS[0],
}));

test("Companies: Back after Customers nearby takes the map back with the record (CRX 11e-b)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await setup(page);
  await page.route(/\/api\/crm\/(map\/)?organizations(\/o\d(\/timeline)?)?(\?|$)/, (r) => {
    const p = new URL(r.request().url()).pathname;
    const place = { city: "Delhi", state_name: "Delhi", country_code: "IN", pin: "110001", lat: 28.61, lng: 77.21, precision: "pin" };
    const json = p.endsWith("/timeline")
      ? { entries: [] }
      : p.includes("/map/")
      ? { entity: "organizations", mode: "points", limit: 20000, total: 3, with_point: 3, no_place: 0, in_view: 3, bubbles: [], points: COMPANIES }
      : p.endsWith("/organizations")
        ? { rows: COMPANIES.map((c) => ({ id: c.id, organization_name: c.name, owner_email: c.owner })), total: 3 }
        : { id: p.split("/").pop(), organization_name: "Harbour One", owner_email: OWNERS[0], place };
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(json) });
  });
  await page.goto("/crm?tab=organizations&layout=map&mv=19.07%2C72.87%2C10");
  await ready(page);
  const list = page.getByTestId("map-list");
  await expect(list.locator("h2")).toHaveText("3 in view");
  await list.getByRole("button", { name: "Open record: Harbour One" }).click();
  await page.getByRole("link", { name: "Customers nearby" }).click();
  // The camera is in Delhi, which holds no company.
  await expect(page).toHaveURL(/mv=28\.61%2C77\.21%2C12/);
  await expect(list.locator("h2")).toHaveText("0 in view", { timeout: 30_000 });
  await page.goBack();
  await expect(page).toHaveURL(/organization=o0/);
  await expect(page.getByRole("link", { name: "Customers nearby" })).toBeVisible();
  await expect(list.locator("h2")).toHaveText("3 in view", { timeout: 30_000 });
  // The map wrote nothing over the entry: the record stays open, at its view.
  await expect(page).toHaveURL(/mv=19\.07%2C72\.87%2C10/);
  await expect(page).toHaveURL(/organization=o0/);
  await page.goForward();
  await expect(list.locator("h2")).toHaveText("0 in view", { timeout: 30_000 });
});

test("Deals on a phone: the sheet is under the map and opens", async ({ browser }) => {
  // A real phone has a touch screen: a tap, and no hover ring.
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  await setup(page);
  await page.goto("/crm?layout=map");
  await ready(page);
  await page.evaluate(() => document.documentElement.classList.add("light"));
  const sheet = page.getByTestId("map-sheet");
  await expect(sheet).toBeVisible();
  await sheet.getByRole("button").first().tap();
  await expect(page.getByTestId("map-list")).toBeVisible();
  await page.waitForTimeout(800);
  await shot(page, "6-deals-phone-sheet");
  await context.close();
});
