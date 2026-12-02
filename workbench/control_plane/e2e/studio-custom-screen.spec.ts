/**
 * A custom screen, end to end in a real Chromium (L1a, task 4785,
 * `ai_studio_rows/L1.md` done-when 1 to 9).
 *
 * No dev server is used. `page.route` serves one origin, `http://localhost:3987`:
 * a host page that bundles the REAL `CustomScreen` (and so the real
 * `SandboxedHtml`, `ccBridge.ts` and `screenCompile.ts`), and the REAL runtime
 * asset that the build step writes: `frameBuild.ts` builds the runtime, the kit
 * CSS and the compile worker here, and the wasm comes from `esbuild-wasm`.
 * Each request of the page is counted, so a request to a compile route, or any
 * request from a frame, fails the test.
 *
 * The page holds five cells: the fixture screen twice (the second compile hits
 * the cache), a screen that does not compile, a hostile screen whose source holds
 * `<!--<script>` in four places (S1), and a block of the app.
 *
 * Set `CUSTOM_SCREEN_SHOTS=<dir>` to write the captures of the visual review.
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Frame, type Page, type Request } from "@playwright/test";

import { buildScreenCompileWorker, buildScreenRuntime } from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { FRAME_CSP } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
// A secure origin: the compile cache needs `crypto.subtle`. `page.route` serves it, so no server listens.
const ORIGIN = "http://localhost:3987";
const SHOTS = process.env.CUSTOM_SCREEN_SHOTS;
const SECRET = "cc-session-SECRET-4785";
const FIXTURE = fs.readFileSync(path.join(ROOT, "src/lib/studio/kitScreenFixture.tsx"), "utf8");

/** A screen that names a package outside the standard set. */
const BROKEN = {
  "index.tsx": 'import { useState } from "react";\nimport { format } from "date-fns";\n\nexport default function Broken() {\n  const [d] = useState(new Date());\n  return <p>{format(d, "PP")}</p>;\n}\n',
};

/** S1 and D5: `<!--<script>` in a string, a template, a u-flag regex and a comment, and three links. */
const HOSTILE = {
  "index.tsx": [
    'import { useEffect, useState } from "react";',
    'import { Button, StudioStat, type Row, type StudioDataDoor } from "@cc/ui/blocks";',
    "",
    'const a = "<!--<script>";',
    "const b = `</script><!--<script>`;",
    "const c = /<!--<script>/u;",
    "/* <!--<script> </script> */",
    "",
    "export default function Hostile({ door }: { door: StudioDataDoor }) {",
    "  const [rows, setRows] = useState<Row[] | null>(null);",
    '  useEffect(() => { door.read({ action: "object:visit.aggregate", args: { measures: [{ op: "count" }] } }).then(setRows, () => setRows([])); }, [door]);',
    "  return (",
    '    <div data-hostile="" data-texts={[a, b, String(c)].join("|")} className="flex flex-col gap-2 p-3">',
    '      {rows ? <StudioStat data={{ label: "Visits", measure: 0 }} rows={rows} /> : null}',
    '      <a href="/crm?tab=deals" data-link="in">Deals</a>',
    '      <a href="https://evil.example/steal" data-link="out">Away</a>',
    '      <Button href="/projects" variant="secondary" size="sm">Projects</Button>',
    "    </div>",
    "  );",
    "}",
    "",
  ].join("\n"),
};

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { StudioStat } from "@/components/studio/StudioStat";
import { SAMPLE_ROWS, makeSampleDoor, sampleAggregate } from "@/lib/studio/sampleDoor";
import { screenCompiler } from "@/lib/studio/screenCompile";

const H = window.__harness;
const w = window;
w.__reads = 0;
w.__nav = [];
w.__stats = () => screenCompiler().stats();
const base = makeSampleDoor(undefined, undefined, 20);
const door = { ...base, read: (s) => { w.__reads += 1; return base.read(s); } };
const navigate = (href) => { w.__nav.push(href); };
const cell = (id, child) => h("section", { id, className: "rounded-xl border border-border bg-card p-3" }, h(ScreenCellBoundary, null, child));
const stat = [sampleAggregate(SAMPLE_ROWS, { measures: [{ op: "count" }] })];

function Page() {
  return h("div", { className: "grid gap-3 p-3", style: { gridTemplateColumns: H.width < 600 ? "1fr" : "1fr 1fr" } },
    cell("c-fixture", h(CustomScreen, { screenId: "kit-fixture", files: H.fixture, door, onNavigate: navigate, author: true })),
    cell("c-again", h(CustomScreen, { screenId: "kit-again", files: { ...H.fixture }, door, onNavigate: navigate })),
    cell("c-broken", h(CustomScreen, { screenId: "broken", files: H.broken, door, onNavigate: navigate, author: true })),
    cell("c-hostile", h(CustomScreen, { screenId: "hostile", files: H.hostile, door, onNavigate: navigate })),
    cell("c-app", h(StudioStat, { data: { label: "Visits", measure: 0 }, rows: stat })),
  );
}

createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: H.mode, forcedTheme: H.mode, enableSystem: false }, h(Page)),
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
      // A plain esbuild bundle has no `process`. Next inlines each NEXT_PUBLIC_ value.
      define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
      logLevel: "silent",
    }),
  ]);
  harness = host.outputFiles[0].text;
  const manifest = { version: runtime.version, runtime: "runtime.js", css: "kit.css" };
  assets["/studio/screen/manifest.json"] = { body: JSON.stringify(manifest), type: "application/json" };
  assets["/studio/screen/runtime.js"] = { body: runtime.js, type: "text/javascript" };
  assets["/studio/screen/kit.css"] = { body: runtime.css, type: "text/css" };
  assets["/studio/screen/compile-worker.js"] = { body: worker, type: "text/javascript" };
  assets["/studio/screen/esbuild.wasm"] = {
    body: fs.readFileSync(path.join(ROOT, "node_modules/esbuild-wasm/esbuild.wasm")),
    type: "application/wasm",
  };
  // The host page draws with the kit CSS too. Its `--cc-*` values come from app-tokens.ts (see `open`).
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
});

interface Seen {
  url: string;
  path: string;
  fromFrame: boolean;
}

async function open(page: Page, mode: "dark" | "light" = "dark", width = 1100): Promise<Seen[]> {
  const seen: Seen[] = [];
  page.on("request", (r: Request) => {
    let fromFrame = false;
    try {
      fromFrame = r.frame() !== page.mainFrame();
    } catch {
      fromFrame = false; // a request of the worker has no frame
    }
    const u = new URL(r.url());
    seen.push({ url: r.url(), path: u.pathname, fromFrame });
  });
  await page.setViewportSize({ width, height: 900 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const u = new URL(route.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ fixture: { "index.tsx": FIXTURE }, broken: BROKEN, hostile: HOSTILE, mode, width }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="${mode === "light" ? "light" : ""}"><head><meta charset="utf-8">` +
        `<link rel="stylesheet" href="/host.css"><style>:root{color-scheme:${mode};\n${appTokenCss(THEME, mode, "  ", "classic")}\n}</style></head><body class="bg-background text-foreground"><div id="root"></div>` +
        `<script>document.cookie = "cc_session=${SECRET}; path=/";window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !u.href.startsWith("about:") && !u.href.startsWith("data:"), (route) => {
    seen.push({ url: route.request().url(), path: "OUTSIDE", fromFrame: false });
    return route.abort();
  });
  await page.goto(`${ORIGIN}/`);
  return seen;
}

async function frameOf(page: Page, cell: string): Promise<Frame> {
  const handle = await page.locator(`#${cell} iframe`).elementHandle({ timeout: 20_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error(`no frame in ${cell}`);
  return frame;
}

async function ready(page: Page): Promise<{ fixture: Frame; again: Frame; hostile: Frame }> {
  const fixture = await frameOf(page, "c-fixture");
  const again = await frameOf(page, "c-again");
  const hostile = await frameOf(page, "c-hostile");
  for (const f of [fixture, again]) await expect(f.locator("[data-studio-stat]")).toBeVisible({ timeout: 20_000 });
  await expect(hostile.locator("[data-studio-stat]")).toBeVisible({ timeout: 20_000 });
  return { fixture, again, hostile };
}

const ALLOWED = new Set([
  "/",
  "/host.css",
  "/studio/screen/manifest.json",
  "/studio/screen/runtime.js",
  "/studio/screen/kit.css",
  "/studio/screen/compile-worker.js",
  "/studio/screen/esbuild.wasm",
]);

test("1, 4: the fixture compiles in a worker, the cache serves the second copy, and no frame asks the network", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const seen = await open(page);
  const { fixture } = await ready(page);
  await expect(page.locator("#c-broken [data-screen-state=failed]")).toBeVisible();

  // Done-when 1: the worker compiled, and no compile route was asked.
  const paths = seen.map((s) => s.path);
  expect(paths.filter((p) => !ALLOWED.has(p)), "a request outside the assets").toEqual([]);
  expect(paths.some((p) => p.includes("/api/"))).toBe(false);
  expect(paths.filter((p) => p === "/studio/screen/compile-worker.js")).toHaveLength(1);
  expect(paths.filter((p) => p === "/studio/screen/esbuild.wasm")).toHaveLength(1);
  const stats = await page.evaluate(() => (window as unknown as { __stats: () => { jobs: number; hits: number } }).__stats());
  // Three distinct screens: the fixture, the broken one and the hostile one. The second fixture is a hit.
  expect(stats).toEqual({ jobs: 3, hits: 1 });
  const storage = await page.evaluate(async () => ({
    local: localStorage.length,
    session: sessionStorage.length,
    idb: (await indexedDB.databases()).length,
  }));
  expect(storage).toEqual({ local: 0, session: 0, idb: 0 });

  // Done-when 4: the frame is locked, its CSP is FRAME_CSP, and it asks for nothing.
  for (const cell of ["c-fixture", "c-again", "c-hostile"]) {
    const el = page.locator(`#${cell} iframe`);
    await expect(el).toHaveAttribute("sandbox", "allow-scripts");
    await expect(el).toHaveAttribute("allow", "");
    const doc = (await el.getAttribute("srcdoc")) ?? "";
    expect([...doc.matchAll(/http-equiv="Content-Security-Policy" content="([^"]*)"/g)].map((m) => m[1])).toEqual([FRAME_CSP]);
  }
  expect(await fixture.evaluate(() => location.origin)).toBe("null");
  const before = seen.length;
  const tried = await fixture.evaluate(async () => {
    try {
      await fetch("/studio/screen/runtime.js");
      return "fetched";
    } catch {
      return "refused";
    }
  });
  expect(tried).toBe("refused");
  await page.waitForTimeout(200);
  expect(seen.slice(before)).toEqual([]);
  expect(seen.filter((s) => s.fromFrame), "a request from a frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("2, 3: a screen that does not compile shows the error state with the file and the line, and the other cells draw", async ({ page }) => {
  await open(page);
  await ready(page);
  const broken = page.locator("#c-broken");
  await expect(broken.locator("[data-screen-state=failed]")).toHaveAttribute("data-screen-code", "compile_failed");
  await expect(broken.getByRole("alert")).toBeVisible();
  await expect(broken.locator("[data-screen-problems]")).toContainText('index.tsx:2:');
  await expect(broken.locator("[data-screen-problems]")).toContainText('may not import "date-fns"');
  await expect(page.locator("#c-app [data-studio-stat]")).toBeVisible();
});

test("5: cc.door.read reaches the door through the parent, and a wrong nonce or a foreign window gets no answer", async ({ page }) => {
  await open(page);
  const { fixture } = await ready(page);
  const reads = () => page.evaluate(() => (window as unknown as { __reads: number }).__reads);
  expect(await reads()).toBeGreaterThanOrEqual(3);
  const doc = (await page.locator("#c-fixture iframe").getAttribute("srcdoc")) ?? "";
  const nonce = /var NONCE = "([0-9a-f]{32})";/.exec(doc)?.[1];
  expect(nonce).toBeTruthy();
  // No token and no cookie in the frame, and none in the replies it takes.
  expect(doc).not.toContain(SECRET);
  expect(doc).not.toMatch(/document\.cookie|authorization|bearer/i);

  const before = await reads();
  const answers = await fixture.evaluate(async (good) => {
    const got: unknown[] = [];
    window.addEventListener("message", (e) => { if (e.data && e.data.__ccsdk) got.push(e.data); });
    const base = { __ccsdk: true, method: "door.read", args: [{ action: "object:visit.list" }], slug: "kit-fixture", mode: "screen" };
    parent.postMessage({ ...base, id: "no-nonce" }, "*");
    parent.postMessage({ ...base, id: "bad-nonce", nonce: "0".repeat(32) }, "*");
    parent.postMessage({ ...base, id: "bad-slug", nonce: good, slug: "other" }, "*");
    parent.postMessage({ ...base, id: "good", nonce: good }, "*");
    await new Promise((r) => setTimeout(r, 600));
    return got;
  }, nonce);
  const ids = (answers as { id: string }[]).map((a) => a.id);
  expect(ids).toEqual(["good"]);
  expect(JSON.stringify(answers)).not.toContain(SECRET);
  expect(await reads()).toBe(before + 1);

  // A foreign window with the right slug AND the right nonce gets nothing.
  await page.evaluate(({ good }) => {
    const f = document.createElement("iframe");
    f.setAttribute("sandbox", "allow-scripts");
    f.srcdoc = `<script>parent.postMessage({__ccsdk:true,id:"foreign",method:"door.read",args:[{action:"object:visit.list"}],slug:"kit-fixture",mode:"screen",nonce:${JSON.stringify(good)}},"*")<\/script>`;
    document.body.appendChild(f);
  }, { good: nonce });
  await page.waitForTimeout(600);
  expect(await reads()).toBe(before + 1);
});

test("6: the screen SDK has the door and nav only, and refusals carry a code", async ({ page }) => {
  await open(page);
  const { fixture } = await ready(page);
  const shape = await fixture.evaluate(async () => {
    const cc = (window as unknown as { cc: Record<string, Record<string, (...a: unknown[]) => Promise<unknown>>> }).cc;
    let refusal: { code?: string; message?: string } = {};
    try {
      await cc.door.read({ action: "object:visit.list", args: { q: "x".repeat(1_100_000) } });
    } catch (e) {
      refusal = { code: (e as { code?: string }).code, message: (e as Error).message };
    }
    return { keys: Object.keys(cc).sort(), refusal };
  });
  expect(shape.keys).toEqual(["door", "nav"]);
  expect(shape.refusal.code).toBe("limit_exceeded");
  expect(shape.refusal.message).toMatch(/went past a limit/);
});

test("7, 8: a link never moves the frame, an in-app href routes the parent, and <!--<script> leaves the bridge alive", async ({ page }) => {
  await open(page);
  const { hostile } = await ready(page);
  // S1: the bridge and the SDK of the hostile frame are alive, and the member text is intact.
  const alive = await hostile.evaluate(() => ({
    action: typeof (window as unknown as { ccAction?: unknown }).ccAction,
    icon: typeof (window as unknown as { ccIcon?: unknown }).ccIcon,
    door: typeof (window as unknown as { cc?: { door?: { read?: unknown } } }).cc?.door?.read,
    texts: document.querySelector("[data-hostile]")?.getAttribute("data-texts"),
  }));
  expect(alive).toEqual({ action: "function", icon: "function", door: "function", texts: "<!--<script>|</script><!--<script>|/<!--<script>/u" });

  const nav = () => page.evaluate(() => (window as unknown as { __nav: string[] }).__nav);
  await hostile.locator("[data-link=in]").click();
  await hostile.locator("[data-link=out]").click();
  await hostile.getByRole("link", { name: "Projects" }).click();
  await page.waitForTimeout(300);
  expect(await nav()).toEqual(["/crm?tab=deals", "/projects"]);
  expect(await hostile.evaluate(() => location.href)).toBe("about:srcdoc");
  await expect(hostile.locator("[data-hostile]")).toBeVisible();
});

/** The paint of the Stat in a frame, beside the `--cc-*` values it must follow. */
async function paint(frame: Frame) {
  return frame.evaluate(() => {
    const probe = document.createElement("div");
    probe.style.backgroundColor = "var(--cc-card)";
    probe.style.color = "var(--cc-primary)";
    document.body.appendChild(probe);
    const p = getComputedStyle(probe);
    const cc = { card: p.backgroundColor, primary: p.color };
    probe.remove();
    const stat = document.querySelector("[data-studio-stat]") as HTMLElement;
    const spark = stat.querySelector("polyline")?.closest("svg");
    return { statBg: getComputedStyle(stat).backgroundColor, spark: spark ? getComputedStyle(spark).color : null, cc };
  });
}

test("9: the Stat follows --cc-* in light mode, at compact density and under a changed accent", async ({ page }) => {
  await open(page, "light");
  const { fixture } = await ready(page);
  const light = await paint(fixture);
  expect(light.statBg).toBe(light.cc.card);
  expect(light.spark).toBe(light.cc.primary);
  await page.locator("#c-fixture iframe").evaluate((el) => {
    (el as HTMLIFrameElement).contentWindow?.postMessage({ __cc: true, kind: "theme", mode: "light", vars: { "--cc-primary": "rgb(120, 60, 200)" } }, "*");
  });
  await expect.poll(async () => (await paint(fixture)).spark).toBe("rgb(120, 60, 200)");
  await fixture.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
  const compact = await paint(fixture);
  expect(compact.statBg).toBe(compact.cc.card);
});

test("captures for the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set CUSTOM_SCREEN_SHOTS to write the captures");
  const dir = SHOTS as string;
  fs.mkdirSync(dir, { recursive: true });
  const shot = async (name: string) => {
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
  };
  await open(page, "dark");
  await ready(page);
  await shot("dark-1100");
  await page.unrouteAll({ behavior: "ignoreErrors" });
  page.removeAllListeners("request");
  await open(page, "light");
  let { fixture } = await ready(page);
  await shot("light-1100");
  for (const cell of ["c-fixture", "c-again", "c-hostile"]) {
    const f = await frameOf(page, cell);
    await f.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
  }
  await page.evaluate(() => document.documentElement.style.setProperty("--ui-scale", "0.875"));
  await shot("light-compact-1100");
  await page.locator("iframe").evaluateAll((els) => els.forEach((el) =>
    (el as HTMLIFrameElement).contentWindow?.postMessage({ __cc: true, kind: "theme", mode: "light", vars: { "--cc-primary": "hsl(268 70% 50%)", "--cc-accent": "hsl(268 70% 50%)" } }, "*")));
  await shot("light-accent-1100");
  await page.unrouteAll({ behavior: "ignoreErrors" });
  page.removeAllListeners("request");
  await open(page, "dark", 390);
  ({ fixture } = await ready(page));
  await shot("dark-390");
  await fixture.getByRole("tab", { name: "Quotes" }).click();
  await shot("dark-390-quotes");
});
