/**
 * The author compile of the draft files, end to end in a real Chromium
 * (G16b-2, task 5072, `ai_studio_rows/G16.md` acceptance 1 to 3, 8 and 14).
 *
 * No dev server is used. `page.route` serves one origin, `http://localhost:3989`:
 * a host page that bundles the REAL page `/studio/screen-preview` with the flag
 * on, and the REAL runtime asset and compile worker of `frameBuild.ts`. Two stubs
 * stand in for Next: `next/navigation` reads `location`, and `next/link` is an
 * anchor. The BFF routes are mocked, and each request is counted. So a second
 * files read, a request to a compile route or a write route fails the test.
 *
 * The draft holds four screens and one module file. `Visits` reads through the
 * real door of the package. `Plain` draws a word. `Broken` has a syntax error.
 * `Pay` imports the module file, which is in no compile map.
 *
 * G16c-2 (task 5162, acceptance 13 and 14): the page PUTs each result to
 * `/files/check` once per entry and draft hash, and reads the files again each
 * 10 s. The mock counts each PUT. None goes out for `code_off` or a viewer, and a
 * 403 or a 409 is not sent again.
 */
import fs from "node:fs";
import path from "node:path";

import { build, type Plugin } from "esbuild";
import { expect, test, type Page, type Request } from "@playwright/test";

import { buildScreenCompileWorker, buildScreenRuntime } from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { FRAME_CSP } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
// A secure origin: the compile cache needs `crypto.subtle`. `page.route` serves it, so no server listens.
const ORIGIN = "http://localhost:3989";
const PKG = "11111111-2222-4333-8444-555555555555";
const SHOTS = process.env.CUSTOM_SCREEN_SHOTS;

const VISITS = [
  'import { useEffect, useState } from "react";',
  'import { type Row, type StudioDataDoor } from "@cc/ui/blocks";',
  'import { title } from "../lib/words";',
  "",
  "export default function Visits({ door }: { door: StudioDataDoor }) {",
  "  const [rows, setRows] = useState<Row[] | null>(null);",
  '  useEffect(() => { door.read({ action: "object:visit.list" }).then(setRows, () => setRows([])); }, [door]);',
  '  return <p data-visits={rows ? String(rows.length) : ""} className="p-3 text-sm">{title}: {rows ? rows.length : "..."}</p>;',
  "}",
  "",
].join("\n");

const DRAFT: Record<string, string> = {
  "screens/Visits.tsx": VISITS,
  "screens/Plain.tsx": 'export default function Plain() { return <p data-plain="" className="p-3 text-sm">Plain screen</p>; }\n',
  "screens/Broken.tsx": "export default function Broken() {\n  return <p>Broken</p>\n  const = 1;\n}\n",
  "screens/Pay.tsx": 'import { charge } from "../modules/billing/charge";\nexport default function Pay() { return <p>{String(charge)}</p>; }\n',
  "lib/words.ts": 'export const title = "Visits of the draft";\n',
  "modules/billing/charge.ts": "export const charge = 1;\n",
};

const PACKAGE = {
  package: {
    id: PKG,
    name: "Field visits",
    manifest: {
      objects: [{ name: "visit", label: "Visit", fields: [{ key: "name", type: "text", label: "Name" }] }],
      actions: [{ id: "visits_list", uses: "object:visit.list" }],
    },
  },
  objects: [],
};

/** Next stubs: the page reads the query of `location`, and a push records the href. */
const nextStubs: Plugin = {
  name: "next-stubs",
  setup(b) {
    b.onResolve({ filter: /^next\/(navigation|link)$/ }, (a) => ({ path: a.path, namespace: "next-stub" }));
    b.onLoad({ filter: /^next\/navigation$/, namespace: "next-stub" }, () => ({
      contents:
        "export const useSearchParams = () => new URLSearchParams(location.search);\n" +
        "export const usePathname = () => location.pathname;\n" +
        "export const useRouter = () => ({ push: (h) => { (window.__nav ||= []).push(h); }, replace: () => {}, back: () => {}, prefetch: () => {} });\n",
      loader: "js",
      resolveDir: ROOT,
    }));
    b.onLoad({ filter: /^next\/link$/, namespace: "next-stub" }, () => ({
      contents: 'import { createElement } from "react";\nexport default function Link({ href, children, prefetch, ...rest }) { void prefetch; return createElement("a", { href: String(href), ...rest }, children); }\n',
      loader: "js",
      resolveDir: ROOT,
    }));
  },
};

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import Page from "@/app/studio/screen-preview/page";
import { screenCompiler } from "@/lib/studio/screenCompile";

window.__stats = () => screenCompiler().stats();
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: "dark", forcedTheme: "dark", enableSystem: false }, h(Page)),
);
`;

let harness = "";
const assets: Record<string, { body: Buffer | string; type: string }> = {};

test.beforeAll(async () => {
  const [runtime, worker, host] = await Promise.all([
    buildScreenRuntime(ROOT),
    buildScreenCompileWorker(ROOT),
    build({
      stdin: { contents: HARNESS, resolveDir: path.join(ROOT, "src"), loader: "tsx", sourcefile: "harness.tsx" },
      bundle: true,
      write: false,
      format: "iife",
      platform: "browser",
      jsx: "automatic",
      alias: { "@": path.join(ROOT, "src") },
      plugins: [nextStubs],
      define: {
        "process.env.NODE_ENV": '"production"',
        "process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS": '"1"',
        "process.env": "{}",
      },
      logLevel: "silent",
    }),
  ]);
  harness = host.outputFiles[0].text;
  // STU-LAND review P0b of PR 4156: the frame of an org off the code-first fact reads main's sheet.
  const manifest = { version: runtime.version, runtime: "runtime.js", css: "kit.css", mainCss: "kit-main.css" };
  assets["/studio/screen/manifest.json"] = { body: JSON.stringify(manifest), type: "application/json" };
  assets["/studio/screen/runtime.js"] = { body: runtime.js, type: "text/javascript" };
  assets["/studio/screen/kit.css"] = { body: runtime.css, type: "text/css" };
  assets["/studio/screen/kit-main.css"] = { body: runtime.mainCss, type: "text/css" };
  assets["/studio/screen/compile-worker.js"] = { body: worker, type: "text/javascript" };
  assets["/studio/screen/esbuild.wasm"] = {
    body: fs.readFileSync(path.join(ROOT, "node_modules/esbuild-wasm/esbuild.wasm")),
    type: "application/wasm",
  };
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
});

interface Seen {
  method: string;
  path: string;
  fromFrame: boolean;
  /** The time of the request, in ms. */
  at: number;
  /** The body of a PUT. */
  body?: string;
}

interface Mock {
  files?: { status: number; body: unknown };
  /** The answer of each later files read. The first read gets `files`. */
  later?: { status: number; body: unknown };
  access?: "viewer";
  /** The status of each check PUT. 200 when absent. */
  check?: number;
  /** The status of the first check PUT of each entry. Each later PUT gets `check`. */
  checkFirst?: number;
}

const CHECK = `/api/studio/packages/${PKG}/files/check`;
const FILES = `/api/studio/packages/${PKG}/files`;
const puts = (seen: Seen[]) => seen.filter((s) => s.method === "PUT" && s.path === CHECK);
const filesReads = (seen: Seen[]) => seen.filter((s) => s.method === "GET" && s.path === FILES);

async function open(page: Page, query: string, mock: Mock = {}): Promise<Seen[]> {
  const seen: Seen[] = [];
  page.on("request", (r: Request) => {
    let fromFrame = false;
    try {
      fromFrame = r.frame() !== page.mainFrame();
    } catch {
      fromFrame = false; // a request of the worker has no frame
    }
    seen.push({ method: r.method(), path: new URL(r.url()).pathname, fromFrame, at: Date.now(), body: r.method() === "PUT" ? r.postData() ?? "" : undefined });
  });
  let filesReads = 0;
  const checkSeen = new Set<string>();
  await page.setViewportSize({ width: 1200, height: 1000 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    const json = (status: number, body: unknown) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (u.pathname === "/studio/screen-preview") {
      const html =
        `<!doctype html><html class="dark"><head><meta charset="utf-8">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:dark;\n${appTokenCss(THEME, "dark", "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root" style="height:100vh"></div>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    if (u.pathname === `/api/studio/packages/${PKG}` && req.method() === "GET") {
      return json(200, mock.access ? { ...PACKAGE, package: { ...PACKAGE.package, access: mock.access } } : PACKAGE);
    }
    if (u.pathname === `/api/studio/packages/${PKG}/files` && req.method() === "GET") {
      filesReads += 1;
      const first = mock.files ?? { status: 200, body: { files: DRAFT, draft_files_sha256: "a".repeat(64), writable: true, refusal: null } };
      const f = filesReads > 1 && mock.later ? mock.later : first;
      return json(f.status, f.body);
    }
    if (u.pathname === CHECK && req.method() === "PUT") {
      const entry = String((JSON.parse(req.postData() ?? "{}") as { entry?: unknown }).entry);
      const first = !checkSeen.has(entry);
      checkSeen.add(entry);
      const status = first && mock.checkFirst ? mock.checkFirst : mock.check ?? 200;
      return json(status, status === 200 ? { ok: true } : { detail: { code: status === 409 ? "draft_changed" : status === 503 ? "unavailable" : "code_off", message: "No." } });
    }
    if (u.pathname === `/api/studio/apps/${PKG}/actions/visits_list` && req.method() === "POST") {
      return json(200, { records: [{ id: "r1", data: { name: "Ada" } }, { id: "r2", data: { name: "Bo" } }, { id: "r3", data: { name: "Cy" } }] });
    }
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !u.href.startsWith("about:") && !u.href.startsWith("data:"), (route) => {
    seen.push({ method: route.request().method(), path: "OUTSIDE", fromFrame: false, at: Date.now() });
    return route.abort();
  });
  await page.goto(`${ORIGIN}/studio/screen-preview${query}`);
  return seen;
}

const cell = (page: Page, entry: string) => page.locator(`[data-screen-entry="${entry}"] section`);

test("1, 2, 3: one files read, one cell for each screen, each compiled in the worker on test data", async ({ page }) => {
  test.setTimeout(90_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const seen = await open(page, `?pkg=${PKG}`);

  // Acceptance 1: one cell for each screens/<Name>.tsx, in path order.
  await expect(page.locator("[data-screen-entry]")).toHaveCount(4, { timeout: 20_000 });
  expect(await page.locator("[data-screen-entry]").evaluateAll((els) => els.map((e) => e.getAttribute("data-screen-entry"))))
    .toEqual(["screens/Broken.tsx", "screens/Pay.tsx", "screens/Plain.tsx", "screens/Visits.tsx"]);

  // Acceptance 3: a compiled screen draws on the sample rows of the draft. STU-RUN-2 (task 6019): a draft never runs on
  // real records, so the page makes no call of the action route (below).
  const visits = page.frameLocator(`[data-screen-entry="screens/Visits.tsx"] iframe`);
  await expect(visits.locator("[data-visits]")).toHaveAttribute("data-visits", /^[1-9]/, { timeout: 30_000 });
  await expect(visits.locator("[data-visits]")).toContainText(/Visits of the draft: [1-9]/);
  await expect(page.frameLocator(`[data-screen-entry="screens/Plain.tsx"] iframe`).locator("[data-plain]")).toBeVisible();

  // A failed screen shows StudioBlockState with the file, the line and the column. The other cells still draw.
  const broken = cell(page, "screens/Broken.tsx");
  await expect(broken.locator("[data-screen-state=failed]")).toHaveAttribute("data-screen-code", "compile_failed");
  await expect(broken.getByRole("alert")).toBeVisible();
  await expect(broken.locator("[data-screen-problems]")).toContainText(/screens\/Broken\.tsx:3:\d+/);

  // Acceptance 8: the module file is in no compile map, so its import fails with the file and the line.
  const pay = cell(page, "screens/Pay.tsx");
  await expect(pay.locator("[data-screen-state=failed]")).toHaveAttribute("data-screen-code", "compile_failed");
  await expect(pay.locator("[data-screen-problems]")).toContainText("screens/Pay.tsx:1:");
  await expect(pay.locator("[data-screen-problems]")).toContainText("modules/ runs on the server");

  // Each cell holds a result of its compile, for the hash of the read.
  await expect(page.locator('[data-screen-entry="screens/Visits.tsx"]')).toHaveAttribute("data-check", "ok");
  await expect(page.locator('[data-screen-entry="screens/Pay.tsx"]')).toHaveAttribute("data-check", "failed");

  // G16c-2 acceptance 13: one PUT for each screen, with the six keys of the gateway.
  await expect.poll(() => puts(seen).length, { timeout: 30_000 }).toBe(4);
  const bodies = puts(seen).map((s) => JSON.parse(s.body ?? "{}") as Record<string, unknown>);
  expect(bodies.map((b) => b.entry).sort()).toEqual(["screens/Broken.tsx", "screens/Pay.tsx", "screens/Plain.tsx", "screens/Visits.tsx"]);
  for (const b of bodies) {
    expect(Object.keys(b).sort()).toEqual(["based_on", "compiler", "entry", "errors", "ok", "runtime"]);
    expect(b.based_on).toBe("a".repeat(64));
    expect(String(b.compiler)).toMatch(/^[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}$/);
  }
  const byEntry = Object.fromEntries(bodies.map((b) => [b.entry, b]));
  expect(byEntry["screens/Visits.tsx"]).toMatchObject({ ok: true, errors: [] });
  expect(byEntry["screens/Broken.tsx"]).toMatchObject({ ok: false });
  expect((byEntry["screens/Broken.tsx"].errors as string[])[0]).toMatch(/^screens\/Broken\.tsx:3:\d+ /);
  // No file text goes in a body: only the error lines of the compile.
  expect(JSON.stringify(bodies)).not.toMatch(/Visits of the draft|export const charge/);

  // Acceptance 1 and 2: the first files read, no compile route, and no write route but the check PUT.
  // G16c-2 reads the files again each 10 s, so a later read is at least 10 s after the one before it.
  const api = seen.filter((s) => s.path.startsWith("/api/"));
  const reads = filesReads(seen);
  expect(reads.length).toBeGreaterThanOrEqual(1);
  for (let i = 1; i < reads.length; i++) expect(reads[i].at - reads[i - 1].at).toBeGreaterThanOrEqual(9_000);
  expect(api.filter((s) => s.method !== "GET" && s.path !== CHECK)).toEqual([]);
  expect(api.filter((s) => s.path.startsWith("/api/studio/apps/"))).toEqual([]);
  expect(seen.some((s) => /compile/.test(s.path) && s.path !== "/studio/screen/compile-worker.js")).toBe(false);
  expect(seen.some((s) => s.path === "/studio/screen/fixture.json")).toBe(false);
  expect(seen.filter((s) => s.path === "/studio/screen/compile-worker.js")).toHaveLength(1);
  expect(seen.filter((s) => s.fromFrame), "a request from a frame").toEqual([]);
  expect(seen.filter((s) => s.path === "OUTSIDE")).toEqual([]);
  const stats = await page.evaluate(() => (window as unknown as { __stats: () => { jobs: number; hits: number } }).__stats());
  expect(stats.jobs).toBe(4);

  // Acceptance 12: nothing on the device, and the draft text is in no URL.
  const storage = await page.evaluate(async () => ({
    local: localStorage.length,
    session: sessionStorage.length,
    idb: (await indexedDB.databases()).length,
    url: location.href,
  }));
  expect(storage).toMatchObject({ local: 0, session: 0, idb: 0 });
  expect(storage.url).not.toMatch(/Visits of the draft|charge/);

  // Acceptance 14: the frame is locked as L1a locks it.
  for (const entry of ["screens/Visits.tsx", "screens/Plain.tsx"]) {
    const el = page.locator(`[data-screen-entry="${entry}"] iframe`);
    await expect(el).toHaveAttribute("sandbox", "allow-scripts");
    const doc = (await el.getAttribute("srcdoc")) ?? "";
    expect([...doc.matchAll(/http-equiv="Content-Security-Policy" content="([^"]*)"/g)].map((m) => m[1])).toEqual([FRAME_CSP]);
  }
  expect(errors).toEqual([]);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "draft-screens.png"), fullPage: true });
});

test("4: a viewer reads no file and compiles nothing", async ({ page }) => {
  const viewer = await open(page, `?pkg=${PKG}`, { access: "viewer" });
  await expect(page.getByText("You view this app, and you do not own it.")).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(300);
  expect(viewer.some((s) => s.path.endsWith("/files"))).toBe(false);
  expect(puts(viewer)).toEqual([]);
  expect(viewer.some((s) => s.path.startsWith("/studio/screen/"))).toBe(false);
});

for (const [name, files, sentence] of [
  ["5: a 404", { status: 404, body: { detail: "not found" } }, "The draft files of this app were not found."],
  ["7: no screen", { status: 200, body: { files: { "index.tsx": "export default () => null;\n" }, draft_files_sha256: "b".repeat(64), writable: true, refusal: null } }, "screens/<Name>.tsx"],
  ["9: code_paused", { status: 200, body: { files: DRAFT, draft_files_sha256: "c".repeat(64), writable: false, refusal: "code_paused" } }, "An admin stopped code for your organization"],
] as const) {
  test(`${name} draws one sentence, no fixture and no compile`, async ({ page }) => {
    const seen = await open(page, `?pkg=${PKG}`, { files });
    await expect(page.getByText(sentence, { exact: false })).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(300);
    await expect(page.locator("[data-screen-entry]")).toHaveCount(0);
    expect(seen.filter((s) => s.path.endsWith("/files"))).toHaveLength(1);
    expect(seen.some((s) => s.path.startsWith("/studio/screen/"))).toBe(false);
    expect(puts(seen)).toEqual([]);
  });
}

/** Watch the grid: each frame that leaves the page, and each change of a check to "none". */
async function watchGrid(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as { __churn: { frames: number; none: number } };
    w.__churn = { frames: 0, none: 0 };
    new MutationObserver((records) => {
      for (const r of records) {
        for (const n of Array.from(r.removedNodes)) {
          if (n instanceof Element && (n.tagName === "IFRAME" || n.querySelector("iframe"))) w.__churn.frames += 1;
        }
        if (r.type === "attributes" && (r.target as Element).getAttribute("data-check") === "none") w.__churn.none += 1;
      }
    }).observe(document.querySelector("[data-read]") as HTMLElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-check"] });
  });
}

const churn = (page: Page) => page.evaluate(() => (window as unknown as { __churn: { frames: number; none: number } }).__churn);
const jobs = (page: Page) => page.evaluate(() => (window as unknown as { __stats: () => { jobs: number } }).__stats().jobs);

test("13, 14: a read each 10 s with the same hash sends nothing again, compiles nothing and redraws nothing", async ({ page }) => {
  test.setTimeout(90_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const seen = await open(page, `?pkg=${PKG}`);
  await expect(page.locator('[data-screen-entry="screens/Visits.tsx"]')).toHaveAttribute("data-check", "ok", { timeout: 30_000 });
  await expect.poll(() => puts(seen).length, { timeout: 30_000 }).toBe(4);
  const before = await jobs(page);
  await watchGrid(page);
  const readsBefore = filesReads(seen).length;
  // The next tick of the 10 s timer reads the files again, with the same hash.
  await expect.poll(() => filesReads(seen).length, { timeout: 15_000 }).toBeGreaterThan(readsBefore);
  await page.waitForTimeout(500);
  expect(puts(seen)).toHaveLength(4);
  expect(await jobs(page)).toBe(before);
  expect(await churn(page)).toEqual({ frames: 0, none: 0 });
  await expect(page.locator("[data-read]")).toHaveAttribute("data-read", "a".repeat(64));
  const reads = filesReads(seen);
  for (let i = 1; i < reads.length; i++) expect(reads[i].at - reads[i - 1].at).toBeGreaterThanOrEqual(9_000);
  expect(errors).toEqual([]);
});

test("14: a failed read each 10 s keeps the cells and their checks", async ({ page }) => {
  test.setTimeout(90_000);
  const seen = await open(page, `?pkg=${PKG}`, { later: { status: 500, body: {} } });
  await expect(page.locator('[data-screen-entry="screens/Visits.tsx"]')).toHaveAttribute("data-check", "ok", { timeout: 30_000 });
  await watchGrid(page);
  const readsBefore = filesReads(seen).length;
  await expect.poll(() => filesReads(seen).length, { timeout: 15_000 }).toBeGreaterThan(readsBefore);
  await page.waitForTimeout(500);
  await expect(page.locator("[data-screen-entry]")).toHaveCount(4);
  expect(await churn(page)).toEqual({ frames: 0, none: 0 });
  await expect(page.getByText("The files could not be read.")).toHaveCount(0);
});

test("13: code_off compiles each screen and sends no check", async ({ page }) => {
  const seen = await open(page, `?pkg=${PKG}`, {
    files: { status: 200, body: { files: DRAFT, draft_files_sha256: "e".repeat(64), writable: false, refusal: "code_off" } },
  });
  await expect(page.locator('[data-screen-entry="screens/Visits.tsx"]')).toHaveAttribute("data-check", "ok", { timeout: 30_000 });
  await expect(page.locator('[data-screen-entry="screens/Broken.tsx"]')).toHaveAttribute("data-check", "failed", { timeout: 30_000 });
  await page.waitForTimeout(500);
  expect(puts(seen)).toEqual([]);
});

test("13: a 503 is sent again on a later tick, after the backoff, and then stops", async ({ page }) => {
  test.setTimeout(90_000);
  const seen = await open(page, `?pkg=${PKG}`, { checkFirst: 503 });
  await expect.poll(() => puts(seen).length, { timeout: 30_000 }).toBe(4);
  const firstAt = Math.max(...puts(seen).map((s) => s.at));
  // The backoff is 10 s from the answer, and the poll ticks each 10 s, so the second send is on a later tick.
  await expect.poll(() => puts(seen).length, { timeout: 30_000 }).toBe(8);
  const again = puts(seen).slice(4);
  expect(again.map((s) => (JSON.parse(s.body ?? "{}") as { entry: string }).entry).sort())
    .toEqual(["screens/Broken.tsx", "screens/Pay.tsx", "screens/Plain.tsx", "screens/Visits.tsx"]);
  for (const s of again) expect(s.at - firstAt).toBeGreaterThanOrEqual(9_000);
  await page.waitForTimeout(1_000);
  expect(puts(seen)).toHaveLength(8);
});

for (const status of [403, 409]) {
  test(`13: a ${status} reply shows nothing new and is not sent again`, async ({ page }) => {
    test.setTimeout(90_000);
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const seen = await open(page, `?pkg=${PKG}`, { check: status });
    await expect.poll(() => puts(seen).length, { timeout: 30_000 }).toBe(4);
    await page.waitForTimeout(500);
    const text = await page.locator("[data-read]").innerText();
    const alerts = await page.getByRole("alert").count();
    const readsBefore = filesReads(seen).length;
    await expect.poll(() => filesReads(seen).length, { timeout: 15_000 }).toBeGreaterThan(readsBefore);
    await page.waitForTimeout(500);
    expect(puts(seen)).toHaveLength(4);
    expect(await page.getByRole("alert").count()).toBe(alerts);
    expect(await page.locator("[data-read]").innerText()).toBe(text);
    expect(errors).toEqual([]);
  });
}

/**
 * Acceptance 10: a focus read after the fresh window (`FRESH_MS` of `dataCache.ts`,
 * 5 s) brings a new `draft_files_sha256`. The cells compile the new files, and the
 * results of the old read are gone at the commit that draws the new read.
 *
 * An observer on `data-read` runs in the microtask after that commit. No worker
 * answer can land before it, because an answer is a task. So the check is exact.
 * Mutations of `page.tsx`, each turns this test red:
 *   - `const shown = checks` -> the cells still show the old results at that commit.
 *   - `if (loaded && !held)` -> the page keeps the old files, and nothing redraws.
 */
test("10: a re-read with a new hash compiles again and drops the old results", async ({ page }) => {
  test.setTimeout(90_000);
  const FIXED: Record<string, string> = { ...DRAFT, "screens/Broken.tsx": "export default function Broken() { return <p data-fixed=\"\">Fixed</p>; }\n" };
  FIXED["screens/Plain.tsx"] = 'export default function Plain() { return <p data-plain="two" className="p-3 text-sm">Plain screen two</p>; }\n';
  const seen = await open(page, `?pkg=${PKG}`, {
    later: { status: 200, body: { files: FIXED, draft_files_sha256: "d".repeat(64), writable: true, refusal: null } },
  });
  const grid = page.locator("[data-read]");
  await expect(grid).toHaveAttribute("data-read", "a".repeat(64), { timeout: 20_000 });
  const brokenCell = page.locator('[data-screen-entry="screens/Broken.tsx"]');
  await expect(brokenCell).toHaveAttribute("data-check", "failed", { timeout: 30_000 });
  await expect(page.locator('[data-screen-entry="screens/Visits.tsx"]')).toHaveAttribute("data-check", "ok", { timeout: 30_000 });

  // Record the checks of each cell at the commit that draws a new read.
  await page.evaluate(() => {
    const w = window as unknown as { __atNewRead: (string | null)[] | null };
    w.__atNewRead = null;
    const g = document.querySelector("[data-read]") as HTMLElement;
    new MutationObserver(() => {
      if (w.__atNewRead) return;
      w.__atNewRead = Array.from(document.querySelectorAll("[data-screen-entry]"), (e) => e.getAttribute("data-check"));
    }).observe(g, { attributes: true, attributeFilter: ["data-read"] });
  });
  // Past the fresh window, a focus reads again.
  await page.waitForTimeout(5_500);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));

  await expect(grid).toHaveAttribute("data-read", "d".repeat(64), { timeout: 10_000 });
  const atNewRead = await page.evaluate(() => (window as unknown as { __atNewRead: (string | null)[] | null }).__atNewRead);
  expect(atNewRead, "the checks at the commit of the new read").toEqual(["none", "none", "none", "none"]);
  // The cells redraw from the new files, and the check of Broken changes.
  await expect(brokenCell).toHaveAttribute("data-check", "ok", { timeout: 30_000 });
  await expect(page.frameLocator('[data-screen-entry="screens/Broken.tsx"] iframe').locator("[data-fixed]")).toBeVisible();
  await expect(page.frameLocator('[data-screen-entry="screens/Plain.tsx"] iframe').locator('[data-plain="two"]')).toBeVisible();
  // The read each 10 s can add a read with the same new hash. It sends nothing again.
  expect(filesReads(seen).length).toBeGreaterThanOrEqual(2);
  await expect.poll(() => puts(seen).filter((s) => s.body?.includes("d".repeat(64))).length, { timeout: 30_000 }).toBe(4);
  expect(puts(seen)).toHaveLength(8);
});
