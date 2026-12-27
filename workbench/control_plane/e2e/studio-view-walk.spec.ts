/**
 * The view walk of the author check, in a real Chromium (task 5761, STU-R4-FIX).
 *
 * The REAL `DraftScreenChecker` runs over the REAL runtime asset and compile worker of `frameBuild.ts`, on the
 * code-first fact. `page.route` serves one origin and mocks the routes of the gateway, as `studio-draft-screens.spec.ts`
 * does. Each case holds one screen, and reads the check that the page PUTs. The unit test of the walk uses a fake frame,
 * so only this file sees the beat that the SDK drops, the blank page of an AppShell and the headings of real rows.
 */
import fs from "node:fs";
import path from "node:path";

import { build, type Plugin } from "esbuild";
import { expect, test, type Page } from "@playwright/test";

import { buildScreenCompileWorker, buildScreenRuntime } from "../src/lib/studio/frameBuild";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3991";
const PKG = "11111111-2222-4333-8444-555555555555";
const CHECK = `/api/studio/packages/${PKG}/files/check`;

const nextStubs: Plugin = {
  name: "next-stubs",
  setup(b) {
    b.onResolve({ filter: /^next\/(navigation|link)$/ }, (a) => ({ path: a.path, namespace: "next-stub" }));
    b.onLoad({ filter: /^next\/navigation$/, namespace: "next-stub" }, () => ({
      contents:
        "export const useSearchParams = () => new URLSearchParams(location.search);\n" +
        "export const usePathname = () => location.pathname;\n" +
        "export const useRouter = () => ({ push: () => {}, replace: () => {}, back: () => {}, prefetch: () => {} });\n",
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
import DraftScreenChecker from "@/components/studio/DraftScreenChecker";
import { __setStudioCodeFirstForTests } from "@/lib/shell/shellPrefs";

__setStudioCodeFirstForTests(true);
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: "dark", forcedTheme: "dark", enableSystem: false }, h(DraftScreenChecker, { pkg: "${PKG}" })),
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
      define: { "process.env.NODE_ENV": '"production"', "process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS": '"1"', "process.env": "{}" },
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
});

interface Put { ok: boolean; errors: string[]; at: number }

/** Run the author check on one screen, and give each result that the page sends. */
async function check(page: Page, screen: string): Promise<Put[]> {
  const puts: Put[] = [];
  await page.setViewportSize({ width: 1200, height: 900 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (u.pathname === "/ide") {
      const html =
        `<!doctype html><html class="dark"><head><meta charset="utf-8"><link rel="stylesheet" href="/studio/screen/kit.css"></head>` +
        `<body><div id="root" style="height:100vh"></div><script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    if (u.pathname === `/api/studio/packages/${PKG}` && req.method() === "GET") {
      return json({ package: { id: PKG, name: "Field visits", access: "owner", manifest: { actions: [] } }, objects: [] });
    }
    if (u.pathname === `/api/studio/packages/${PKG}/files` && req.method() === "GET") {
      return json({ files: { "screens/Home.tsx": screen }, draft_files_sha256: "a".repeat(64), writable: true, refusal: null });
    }
    if (u.pathname === CHECK && req.method() === "PUT") {
      const b = JSON.parse(req.postData() ?? "{}") as { ok: boolean; errors: string[] };
      puts.push({ ok: b.ok, errors: b.errors, at: Date.now() });
      return json({ ok: true });
    }
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "text/plain", body: "not here" });
  });
  await page.goto(`${ORIGIN}/ide`);
  await expect.poll(() => puts.length, { timeout: 60_000 }).toBeGreaterThan(0);
  return puts;
}

/** A screen with an AppShell of `n` pages. `body` is the JSX of one page, with `active` in scope. */
const shell = (n: number, body: string, title = "Field desk", head = "") =>
  [
    'import { AppShell, DataTable, EmptyState, FilterBar, PageHeader } from "@cc/ui/blocks";',
    'import { useState } from "react";',
    `const nav = Array.from({ length: ${n} }, (_, i) => ({ id: "p" + i, label: "Page " + i }));`,
    "function Boom(): never { throw new Error(\"late fault\"); }",
    "void [DataTable, EmptyState, FilterBar, PageHeader, useState, Boom];",
    head,
    "export default function Home() {",
    `  return <AppShell title="${title}" nav={nav}>{(active: string) => ${body}}</AppShell>;`,
    "}",
  ].join("\n");

test.describe.configure({ timeout: 120_000 });

test("a fault in a late view never gets an ok first", async ({ page }) => {
  const puts = await check(page, shell(8, 'active === "p7" ? <Boom /> : <p>{active}</p>'));
  expect(puts[0].ok, JSON.stringify(puts)).toBe(false);
  expect(puts[0].errors.join("\n")).toContain('View "Page 7"');
});

test("an empty page of an AppShell fails the check", async ({ page }) => {
  const puts = await check(page, shell(3, 'active === "p2" ? null : <p>{active}</p>'));
  expect(puts[0].ok).toBe(false);
  expect(puts[0].errors.join("\n")).toContain('View "Page 2" drew nothing');
});

test("an empty view under a PageHeader and a FilterBar fails the check", async ({ page }) => {
  const puts = await check(page, shell(2, '<><PageHeader title={"Visits " + active} /><FilterBar search="" onSearchChange={() => undefined} />{active === "p1" ? null : <p>rows</p>}</>'));
  expect(puts[0].ok).toBe(false);
  expect(puts[0].errors.join("\n")).toContain('View "Page 1" drew nothing');
});

test("a healthy app passes: equal headings of two records, a field named Find, and a name equal to a page", async ({ page }) => {
  const body =
    '<div><FilterBar search="" onSearchChange={() => undefined} /><h3>Tata Motors</h3><h4>Total</h4><h3>Tata Motors</h3><h4>Total</h4>' +
    '<input aria-label="Find a customer by name" placeholder="Find a customer by name" /><p>{active}</p></div>';
  const puts = await check(page, shell(3, body, "Page 1"));
  expect(puts[0], JSON.stringify(puts)).toMatchObject({ ok: true, errors: [] });
});

test("a healthy screen with one kit PageHeader passes: its title counts once", async ({ page }) => {
  const puts = await check(page, shell(2, '<><PageHeader title={"Visits " + active} description="Open visits" /><p>rows</p></>'));
  expect(puts[0], JSON.stringify(puts)).toMatchObject({ ok: true, errors: [] });
});

test("a big healthy app passes, though the walk stops at its time cap", async ({ page }) => {
  const puts = await check(page, shell(30, "<p>{active}</p>"));
  expect(puts[0], JSON.stringify(puts)).toMatchObject({ ok: true, errors: [] });
});

test("a page label that shows twice, and two kit search boxes, each fail the check", async ({ page }) => {
  const body =
    '<div><PageHeader title={active === "p0" ? "Page 0" : "Other"} /><FilterBar search="" onSearchChange={() => undefined} />' +
    '<DataTable filterable columns={[{ key: "a" }]} data={[{ a: 1 }]} /></div>';
  const puts = await check(page, shell(1, body));
  expect(puts[0].ok).toBe(false);
  expect(puts[0].errors.join("\n")).toContain('the heading "Page 0" shows 2 times');
  expect(puts[0].errors.join("\n")).toContain("2 search boxes");
});

// Task 6667 (round 5 of the Studio build eval): purchase-requests passed the check, and in Live every open of a request
// ended on "The screen did not load". The panel draws only after a click. The walk now opens one record of each kind.
const records = (activity: string, extra = "") =>
  [
    'import { DataTable, KanbanBoard, RecordPanel } from "@cc/ui/blocks";',
    'import { useState } from "react";',
    "function Boom(): never { throw new Error(\"panel fault\"); }",
    "void Boom;",
    "const rows = [{ id: 1, title: \"Valves\", stage: \"todo\" }, { id: 2, title: \"Pumps\", stage: \"done\" }];",
    "export default function Home() {",
    "  const [open, setOpen] = useState<null | { id: number; title: string }>(null);",
    "  return (",
    "    <div>",
    '      <DataTable columns={[{ key: "title", header: "Title" }]} data={rows} onRowClick={(r) => setOpen(r as { id: number; title: string })} />',
    extra,
    `      <RecordPanel open={open !== null} onClose={() => setOpen(null)} title={open ? open.title : "Request"} fields={[{ label: "Title", value: open ? open.title : "" }]} activity={open ? ${activity} : undefined} />`,
    "    </div>",
    "  );",
    "}",
  ].join("\n");

test("a record panel that gets data in a slot fails the check, and names the opened row", async ({ page }) => {
  const puts = await check(page, records("([{ history: [], next: null }] as unknown as never)"));
  expect(puts[0].ok, JSON.stringify(puts)).toBe(false);
  expect(puts[0].errors.join("\n")).toContain('View "the first view (opened row)": RecordPanel: `activity` holds data');
});

test("a fault in a tab of the opened panel fails the check, and names the tab", async ({ page }) => {
  const puts = await check(page, records("<Boom />"));
  expect(puts[0].ok, JSON.stringify(puts)).toBe(false);
  expect(puts[0].errors.join("\n")).toContain("(opened row) / Activity");
  expect(puts[0].errors.join("\n")).toContain("panel fault");
});

test("a healthy screen with a row and a card that open a record passes", async ({ page }) => {
  const board =
    '      <KanbanBoard columns={[{ id: "todo", title: "To do" }, { id: "done", title: "Done" }]} items={rows} columnOf={(i) => i.stage} onItemClick={(i) => setOpen(i)} />';
  const puts = await check(page, records("<p>Created by Asha</p>", board));
  expect(puts[0], JSON.stringify(puts)).toMatchObject({ ok: true, errors: [] });
});

// Review of PR 4954 (P1): a record with a long way back and a panel with 4 tabs takes about 7 settles. With no beat
// between them, the check stored ok before the fault of the last tab came. Mutation: drop the beat in `settled`.
const longRecord = [
  'import { AppShell, DataTable, Dialog, DialogContent, DialogHeader, DialogTitle, Tabs, TabsList, TabsTrigger, TabsContent, ViewSwitcher } from "@cc/ui/blocks";',
  'import { useState } from "react";',
  'const nav = [{ id: "p0", label: "Home" }, { id: "p1", label: "Requests" }, { id: "p2", label: "Other" }];',
  'const rows = [{ id: 1, title: "Valves" }, { id: 2, title: "Pumps" }];',
  'function Late() { console.error("late tab fault"); return <p>late tab</p>; }',
  "function Page1() {",
  '  const [view, setView] = useState("board");',
  "  const [open, setOpen] = useState<null | { id: number; title: string }>(null);",
  "  return (<div>",
  '    <ViewSwitcher views={[{ id: "board", label: "Board" }, { id: "table", label: "Table" }]} value={view} onValueChange={setView} />',
  '    {view === "board" ? <p>board view</p> : (',
  '      <Tabs defaultValue="open"><TabsList><TabsTrigger value="open">Open</TabsTrigger><TabsTrigger value="closed">Closed</TabsTrigger></TabsList>',
  '        <TabsContent value="open"><p>open list</p></TabsContent>',
  '        <TabsContent value="closed"><DataTable columns={[{ key: "title", header: "Title" }]} data={rows} onRowClick={(r) => setOpen(r as { id: number; title: string })} /></TabsContent>',
  "      </Tabs>)}",
  "    <Dialog open={open !== null} onOpenChange={(o) => { if (!o) setOpen(null); }}>",
  '      <DialogContent><DialogHeader><DialogTitle>{open ? open.title : "Request"}</DialogTitle></DialogHeader>',
  '        <Tabs defaultValue="a"><TabsList><TabsTrigger value="a">Details</TabsTrigger><TabsTrigger value="b">Items</TabsTrigger><TabsTrigger value="c">Files</TabsTrigger><TabsTrigger value="d">Activity</TabsTrigger></TabsList>',
  '          <TabsContent value="a"><p>details</p></TabsContent><TabsContent value="b"><p>items</p></TabsContent><TabsContent value="c"><p>files</p></TabsContent><TabsContent value="d"><Late /></TabsContent>',
  "        </Tabs>",
  "      </DialogContent>",
  "    </Dialog>",
  "  </div>);",
  "}",
  "export default function Home() {",
  '  return <AppShell title="Desk" nav={nav}>{(active: string) => active === "p1" ? <Page1 /> : <p>{active} page</p>}</AppShell>;',
  "}",
].join("\n");

test("a fault in the last tab of a panel with a long way back never gets an ok first", async ({ page }) => {
  const puts = await check(page, longRecord);
  expect(puts[0].ok, JSON.stringify(puts)).toBe(false);
  expect(puts[0].errors.join("\n")).toContain("(opened row) / Activity");
  expect(puts[0].errors.join("\n")).toContain("late tab fault");
});
