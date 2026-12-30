/**
 * The page flows of Site survey and Field visits when a save of the member lands after a reload (task 6940), and the two
 * repairs of the photo state of Site survey (review of task 6746).
 *
 * The page runs the REAL screens of the two reference apps in Chromium, against a store in the page. The store can hold a
 * write back and land it later. The functions of `data.ts` have their own tests. This spec holds what only the page does.
 *
 * It opens no page of the app. It proves nothing about the frame, the real store or the approval card.
 *
 * Mutations, each turns a test red: pass no `me` to `staleNotice`; let `newsOf` read no line; keep the words of a full list
 * in the state; clear the error of a pick after each write.
 */
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Page } from "@playwright/test";

const ROOT = path.resolve(__dirname, "..");
const APPS = path.resolve(ROOT, "../../packages/acb_common/acb_common/studio_templates");
type App = "surveys" | "visits";

const harness = (app: App) => `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import Screen from ${JSON.stringify(path.join(APPS, app, "screens", app, "index.tsx"))};

window.cc = { me: { email: "asha@example.in", name: "Asha Rao" } };
const app = ${JSON.stringify(app)}, one = app.slice(0, -1);
const now = new Date(), two = (n) => String(n).padStart(2, "0"), today = now.getFullYear() + "-" + two(now.getMonth() + 1) + "-" + two(now.getDate());
const past = new Date(now.getTime() - 3600000).toISOString();
const base = { id: "x1", work: "open", files: [], photos: [], line_count: 1, last_line_at: past, added_by: "Dev Malhotra", added_by_email: "dev@example.in" };
const s = window.store = {
  record: app === "surveys"
    ? { ...base, code: "S-7K3QD", site: "Roof of plant 2", surveyor: "asha@example.in", surveyor_name: "Asha Rao", day: today, brief: "Can it carry panels?", status: "in progress", started_at: past, item_count: 2, open_items: 1, open_problems: 1 }
    : { ...base, code: "V-7K3QD", customer: "Lotus Packaging", engineer: "asha@example.in", engineer_name: "Asha Rao", starts_at: now.toISOString(), minutes: 60, address: "Pune", job: "Check the heater", status: "on site", arrived_at: past },
  rows: {
    survey_check: [{ id: "c1", survey: "x1", position: 1, label: "Fence" }, { id: "c2", survey: "x1", position: 2, label: "Ladder", answer: "problem", state: "problem", note: "Broken", answered_by: "Asha Rao", answered_by_email: "asha@example.in", answered_at: past }],
    survey_reading: [], survey_photo: [],
    [one + "_line"]: [{ id: "l1", [one]: "x1", position: 1, kind: app === "surveys" ? "started" : "on site", status: app === "surveys" ? "in progress" : "on site", author: "Dev Malhotra", author_email: "dev@example.in", saved_at: past }],
  },
  held: [], next: [], picks: [], writes: 0, hold: null,
  apply(data) {
    const { checks = [], readings = [], lines = [], ...rest } = data;
    const photos = app === "surveys" ? rest.photos ?? [] : [];
    if (app === "surveys") delete rest.photos;
    const history = s.rows[one + "_line"];
    if (lines.some((l) => history.some((x) => x.slot && x.slot === l.data.slot))) return false;
    Object.assign(s.record, rest);
    for (const [object, list] of [["survey_check", checks], ["survey_reading", readings], ["survey_photo", photos], [one + "_line", lines]]) {
      for (const r of list) {
        const old = s.rows[object].find((x) => x.id === r.id);
        if (old) Object.assign(old, r.data);
        else s.rows[object].push({ id: object + (s.rows[object].length + 1), [one]: "x1", ...r.data });
      }
    }
    return true;
  },
  /** Land each write that the store held back. \`email\`: as a change of that member. */
  land(email) {
    for (const data of s.held.splice(0)) s.apply(email ? JSON.parse(JSON.stringify(data).replaceAll("asha@example.in", email)) : data);
  },
};
const rowsOf = (object) => (object === one ? [s.record] : s.rows[object] ?? []);
const fits = (row, { field, op, value }) => op === "eq" ? row[field] === value : op === "gt" ? row[field] > value : op === "gte" ? row[field] >= value : op === "lt" ? row[field] < value : op === "in" ? value.includes(row[field]) : true;
const door = {
  scope: "test",
  read: async ({ action, args }) => {
    const [, object, verb] = /^object:(\\w+)\\.(\\w+)$/.exec(action);
    if (verb === "get") return structuredClone([s.record]);
    const rows = rowsOf(object).filter((r) => (args.filter ?? []).every((f) => fits(r, f)));
    if (verb === "aggregate") return [{ total: { count: rows.length } }];
    return structuredClone(rows.slice(args.offset ?? 0, (args.offset ?? 0) + (args.limit ?? 100)));
  },
  run: async (action, args) => {
    s.writes += 1;
    if (s.next.shift() === "lost") { s.held.push(args.data); return { ok: false, unsure: true, message: "The connection dropped." }; }
    return s.apply(args.data) ? { ok: true, data: { id: "x1" } } : { ok: false, message: "Somebody else changed this at the same time." };
  },
  /** \`picks\`: what each pick does, in order. A pick with no entry gives a file. */
  pickFile: async () => {
    if (s.picks.shift() === "fail") throw new Error("The connection dropped.");
    s.files = (s.files ?? 0) + 1;
    return { id: "file" + s.files, name: "photo" + s.files + ".png" };
  },
};
let root = null;
s.mount = () => { root?.unmount(); root = createRoot(document.getElementById("root")); root.render(h(Screen, { door })); };
s.mount();
`;

interface Store {
  record: Record<string, unknown>;
  rows: Record<string, Record<string, unknown>[]>; next: string[]; picks: string[]; writes: number;
  land(email?: string): void; mount(): void; apply(data: unknown): boolean;
}

const js: Partial<Record<App, string>> = {};
test.beforeAll(async () => {
  for (const app of ["surveys", "visits"] as const) {
    const out = await build({
      stdin: { contents: harness(app), resolveDir: path.join(ROOT, "src"), loader: "tsx", sourcefile: "harness.tsx" },
      bundle: true, write: false, format: "iife", platform: "browser", jsx: "automatic", logLevel: "silent",
      alias: { "@cc/ui/blocks": path.join(ROOT, "src/lib/artifactUiBlocks.ts"), "@": path.join(ROOT, "src") },
      nodePaths: [path.join(ROOT, "node_modules")],
      define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
    });
    js[app] = out.outputFiles[0].text;
  }
});

const store = <T, A = undefined>(page: Page, read: (s: Store, arg: A) => T, arg?: A) =>
  page.evaluate(`(${read.toString()})(window.store, ${JSON.stringify(arg ?? null)})`) as Promise<T>;
const CODE: Record<App, string> = { surveys: "S-7K3QD", visits: "V-7K3QD" };
const tab = (page: Page, name: RegExp) => page.getByRole("tab", { name }).or(page.getByRole("button", { name })).first().click();

async function openIt(page: Page, app: App): Promise<void> {
  await page.getByRole("button", { name: /^(Go on with|Open the|Write the)/ }).first().click();
  await expect(page.getByRole("heading", { name: CODE[app] })).toBeVisible();
}
async function start(page: Page, app: App, next: string[] = []): Promise<void> {
  await page.setContent('<!doctype html><html><body><div id="root"></div></body></html>');
  await page.addScriptTag({ content: js[app]! });
  await store(page, (s, list) => { s.next = list; }, next);
  await openIt(page, app);
}

async function measure(page: Page): Promise<void> {
  await tab(page, /^Measure/);
  await page.locator("#w-label").fill("Height");
  await page.locator("#w-value").fill("3");
  await page.getByRole("button", { name: "Add the measurement" }).click();
  await page.getByRole("button", { name: /^Save/ }).last().click();
}
async function report(page: Page): Promise<void> {
  await page.getByLabel("What was done").fill("New belt");
  await page.getByRole("button", { name: "Save a draft" }).click();
}

const FLOWS = [
  { app: "surveys", act: measure, own: /You changed this survey after this page read it, and that change is stored: 1 measurement\. It holds: Height 3 m\. This press saved nothing\./, theirs: /Somebody else changed this survey after you opened it\. Nothing is saved\./ },
  { app: "visits", act: report, own: /You changed this visit after this page read it, and that change is stored: the draft of the report\. It holds: What was done: New belt\. This press saved nothing\./, theirs: /Somebody else changed this visit after you opened it\. Nothing is saved\./ },
] as const;

for (const { app, act, own, theirs } of FLOWS) {
  for (const who of ["the member", "another member"] as const) {
    test(`${app}: after a reload, a lost save of ${who} that landed is named as such, and nothing goes out twice`, async ({ page }) => {
      await start(page, app, ["lost"]);
      await act(page);
      await expect(page.getByText(/may not be saved/).first()).toBeVisible();
      // The page is loaded again before the write lands, so it knows nothing of the write.
      await store(page, (s) => s.mount());
      await openIt(page, app);
      await store(page, (s, email) => s.land(email ?? undefined), who === "the member" ? null : "ben@example.in");
      await act(page);
      const [said, not] = who === "the member" ? [own, /Somebody else/] : [theirs, /You changed/];
      await expect(page.getByText(said)).toBeVisible();
      await expect(page.getByText(not)).toHaveCount(0);
      // "Try again" would ask for a second save where one is stored.
      await expect(page.getByText(/changed\. Check it, then try again\./)).toHaveCount(who === "the member" ? 0 : 1);
      expect(await store(page, (s) => s.writes)).toBe(1);
      expect(await store(page, (s) => (s.rows.survey_reading ?? []).length)).toBe(app === "surveys" ? 1 : 0);
    });
  }
}

for (const { app, kind, status, button } of [
  { app: "surveys", kind: "started", status: "in progress", button: /^Start/ }, { app: "visits", kind: "on the way", status: "on the way", button: /on my way|On my way|Go/ },
] as const) {
  for (const email of ["asha@example.in", "ben@example.in"]) {
    test(`${app}: a first step from the list, after ${email} took it in another place, says whose it is`, async ({ page }) => {
      await page.setContent('<!doctype html><html><body><div id="root"></div></body></html>');
      await page.addScriptTag({ content: js[app]! });
      await store(page, (s) => { Object.assign(s.record, { status: "planned", started_at: null, arrived_at: null }); s.mount(); });
      const press = page.getByRole("button", { name: button }).first();
      await expect(press).toBeVisible();
      await store(page, (s, more) => {
        s.apply({ status: more.status, line_count: 2, lines: [{ data: { ...more, author: "Somebody", author_email: more.email, saved_at: new Date().toISOString(), position: 2, slot: "x1:2" } }] });
      }, { kind, status, email });
      await press.click();
      const own = email.startsWith("asha");
      await expect(page.getByText(own ? /You changed this (survey|visit) after this page read it, and that change is stored: .*This press saved nothing\./ : /Somebody else changed this (survey|visit)\. Nothing is saved\./)).toBeVisible();
      await expect(page.getByText(/changed\. Check it, then try again\./)).toHaveCount(own ? 0 : 1);
      expect(await store(page, (s) => s.writes)).toBe(0);
    });
  }
}

const FULL = /A survey holds at most 100 photos/;
const item = (page: Page, name: string) => page.getByRole("group", { name });

test("the words of a full photo list go when a photo leaves", async ({ page }) => {
  await start(page, "surveys");
  // One place is left: the store used 99.
  await store(page, (s) => { s.rows.survey_photo.push({ id: "p99", survey: "x1", position: 99, photo: { id: "f99" }, label: "Gate" }); s.mount(); });
  await openIt(page, "surveys");
  const add = item(page, "Fence").getByRole("button", { name: "Add a photo" });
  await add.click();
  await expect(item(page, "Fence").getByText("1 photo")).toBeVisible();
  await expect(item(page, "Fence").getByText(FULL)).toHaveCount(0);
  await add.click();
  await expect(item(page, "Fence").getByText(FULL)).toBeVisible();
  await tab(page, /^Photos/);
  await page.getByRole("list", { name: "Photos" }).getByRole("button", { name: /Remove|Take it out/ }).first().click();
  await tab(page, /^Checks/);
  await expect(item(page, "Fence")).toBeVisible();
  await expect(item(page, "Fence").getByText(FULL)).toHaveCount(0);
});

test("the error of an upload stays when another write ends", async ({ page }) => {
  await start(page, "surveys");
  await store(page, (s) => { s.picks = ["fail"]; });
  await item(page, "Fence").getByRole("button", { name: "Add a photo" }).click();
  const error = page.getByText(/The file did not upload, and nothing of it is kept/);
  await expect(error).toBeVisible();
  // A new plan is a write of its own: it takes nothing of the work, so the error of the photo is still news.
  await page.getByRole("button", { name: "Change the plan" }).click();
  await page.getByLabel("Day", { exact: true }).fill("2030-01-07");
  await page.getByRole("button", { name: "Save the plan" }).click();
  await expect.poll(() => store(page, (s) => s.record.day)).toBe("2030-01-07");
  await expect(page.getByRole("button", { name: "Change the plan" })).toBeVisible();
  await expect(error).toBeVisible();
});
