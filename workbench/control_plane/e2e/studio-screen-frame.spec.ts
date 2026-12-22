/**
 * The frame of a custom screen over a move of the page, a theme switch and the keyboard (task 5566).
 *
 * It uses the stubbed harness of `e2e/studio-pick-file.spec.ts`: no dev server, and `page.route` serves one origin.
 * The host page bundles the REAL `CustomScreen`, the REAL runtime asset of a screen, and the REAL `movePageHost` of
 * the shell (`lib/shell/pageHost.ts`). The page draws the cell in a host node, as `AppShell` does (task 4807), and a
 * test moves that host from one `<main>` to the other, as a resize from 1440 px to 390 px does.
 *
 * 1. A move with `moveBefore` keeps the screen running and what the member typed.
 * 2. A browser with no `moveBefore` reloads the frame on the move. The screen then mounts a fresh frame, and the page
 *    shows no false "left its frame" refusal. A plain `appendChild` with no notice still shows the refusal: the
 *    control case proves that the test sees the bug.
 * 3. A theme switch repaints the ground of the frame.
 * 4. Tab reaches a control of the screen, and the control draws a focus ring.
 */
import path from "node:path";
import fs from "node:fs";

import { build } from "esbuild";
import { expect, test, type Frame, type Page } from "@playwright/test";

import { buildScreenCompileWorker, buildScreenRuntime } from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3991";
const PKG = "123e4567-e89b-12d3-a456-426614174000";

/** A screen with a text field and a button, so a test can type, see the value, and Tab to a control. */
const SCREEN = {
  "index.tsx": [
    'import { useState } from "react";',
    'import { Button, Input } from "@cc/ui/blocks";',
    "export default function Notes() {",
    '  const [text, setText] = useState("");',
    '  return <div className="flex flex-col gap-2 p-3">',
    '    <Input data-in="" value={text} placeholder="A note" onChange={(e) => setText(e.target.value)} />',
    '    <Button data-go="" onClick={() => setText((t) => t + "!")}>Add a mark</Button>',
    '    <p data-out={text}>{text || "empty"}</p>',
    "  </div>;",
    "}",
    "",
  ].join("\n"),
};

const HARNESS = `
import { createElement as h, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { createRoot } from "react-dom/client";
import { ThemeProvider, useTheme } from "next-themes";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { createRealDoor } from "@/lib/studio/realDoor";
import { movePageHost } from "@/lib/shell/pageHost";
import { __setStudioCodeFirstForTests } from "@/lib/shell/shellPrefs";

__setStudioCodeFirstForTests(true);
const H = window.__harness;
const door = createRealDoor({ packageId: H.pkg, actions: [] });
// The host of the page, as AppShell makes it (task 4807): drawn once, through a portal, and moved between mains.
const host = document.createElement("div");
host.setAttribute("data-shell-page", "");
host.style.display = "contents";
window.__move = (to, how) => {
  const main = document.getElementById(to);
  if (how === "raw") { main.appendChild(host); return; }
  if (how === "plain") {
    const keep = Element.prototype.moveBefore;
    Element.prototype.moveBefore = undefined;
    try { movePageHost(main, host); } finally { Element.prototype.moveBefore = keep; }
    return;
  }
  movePageHost(main, host);
};
function Theme() {
  const { setTheme } = useTheme();
  useEffect(() => { window.__setTheme = setTheme; }, [setTheme]);
  return null;
}
function Page() {
  const [ready, setReady] = useState(false);
  useEffect(() => { document.getElementById("wide").appendChild(host); setReady(true); }, []);
  const cell = h("section", { id: "c-notes", className: "rounded-xl border border-border bg-card p-3" },
    h(ScreenCellBoundary, null, h(CustomScreen, { screenId: "c-notes", files: H.files, door, onNavigate: () => undefined })));
  return h("div", null,
    h(Theme),
    h("button", { id: "before" }, "Before the screen"),
    h("main", { id: "wide", className: "p-3" }),
    h("main", { id: "narrow", className: "p-3", style: { maxWidth: "390px" } }),
    ready ? createPortal(cell, host) : null);
}
createRoot(document.getElementById("root")).render(
  h(ThemeProvider, { attribute: "class", defaultTheme: "dark", enableSystem: false }, h(Page)),
);
`;

let harness = "";
const assets: Record<string, { body: Buffer | string; type: string }> = {};

test.beforeAll(async () => {
  const [runtime, worker, built] = await Promise.all([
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
      define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
      logLevel: "silent",
    }),
  ]);
  harness = built.outputFiles[0].text;
  assets["/studio/screen/manifest.json"] = { body: JSON.stringify({ version: runtime.version, runtime: "runtime.js", css: "kit.css" }), type: "application/json" };
  assets["/studio/screen/runtime.js"] = { body: runtime.js, type: "text/javascript" };
  assets["/studio/screen/kit.css"] = { body: runtime.css, type: "text/css" };
  assets["/studio/screen/compile-worker.js"] = { body: worker, type: "text/javascript" };
  assets["/studio/screen/esbuild.wasm"] = { body: fs.readFileSync(path.join(ROOT, "node_modules/esbuild-wasm/esbuild.wasm")), type: "application/wasm" };
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
});

async function open(page: Page): Promise<void> {
  await page.setViewportSize({ width: 1100, height: 900 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const u = new URL(route.request().url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ pkg: PKG, files: SCREEN }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="dark"><head><meta charset="utf-8"><link rel="stylesheet" href="/host.css">` +
        `<style>:root{color-scheme:dark;\n${appTokenCss(THEME, "dark", "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div><script>window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: { code: "not_found" } }) });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !/^(about|data|blob):/.test(u.href), (route) => route.abort());
  await page.goto(`${ORIGIN}/`);
}

async function frameOf(page: Page): Promise<Frame> {
  const handle = await page.locator("#c-notes iframe").elementHandle({ timeout: 60_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame in the cell");
  await expect(frame.locator("[data-in]")).toBeVisible({ timeout: 60_000 });
  return frame;
}

const REFUSAL = /leave its frame/;

test.describe.configure({ timeout: 120_000 });

test("a move of the page with moveBefore keeps the screen running and what the member typed", async ({ page }) => {
  await open(page);
  const frame = await frameOf(page);
  await frame.locator("[data-in]").fill("half a note");
  await page.evaluate(() => (window as unknown as { __move: (to: string, how?: string) => void }).__move("narrow"));
  await page.waitForTimeout(3_000);
  await expect(page.locator("#narrow #c-notes iframe")).toHaveCount(1);
  await expect(page.locator("#c-notes")).not.toContainText(REFUSAL);
  await expect(frame.locator("[data-in]")).toHaveValue("half a note");
});

test("with no moveBefore, a move mounts a fresh frame and shows no false refusal", async ({ page }) => {
  await open(page);
  await frameOf(page);
  await page.evaluate(() => (window as unknown as { __move: (to: string, how?: string) => void }).__move("narrow", "plain"));
  // The beat limit of a frame is 9 s, so a refusal of the old frame would show by now.
  await page.waitForTimeout(11_000);
  await expect(page.locator("#c-notes")).not.toContainText(REFUSAL);
  const fresh = await frameOf(page);
  await fresh.locator("[data-go]").click();
  await expect(fresh.locator("[data-out]")).toHaveAttribute("data-out", "!");
});

test("the control: a plain move with no notice still shows the refusal, so the cases above see the bug", async ({ page }) => {
  await open(page);
  await frameOf(page);
  await page.evaluate(() => (window as unknown as { __move: (to: string, how?: string) => void }).__move("narrow", "raw"));
  await expect(page.locator("#c-notes")).toContainText(REFUSAL, { timeout: 15_000 });
});

test("a theme switch repaints the ground of the frame", async ({ page }) => {
  await open(page);
  const frame = await frameOf(page);
  const ground = () => frame.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const dark = await ground();
  await page.evaluate(() => (window as unknown as { __setTheme: (m: string) => void }).__setTheme("light"));
  await expect.poll(ground, { timeout: 10_000 }).not.toBe(dark);
  expect(await ground()).toBe("rgb(255, 255, 255)");
  await page.evaluate(() => (window as unknown as { __setTheme: (m: string) => void }).__setTheme("dark"));
  await expect.poll(ground, { timeout: 10_000 }).toBe(dark);
});

test("Tab reaches a control of the screen, and the control draws a focus ring", async ({ page }) => {
  await open(page);
  const frame = await frameOf(page);
  await page.locator("#before").focus();
  await page.keyboard.press("Tab");
  const ring = async () => frame.evaluate(() => {
    const a = document.activeElement as HTMLElement | null;
    if (!a || a === document.body) return { tag: null, ring: false };
    const cs = getComputedStyle(a);
    const outline = cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0;
    const shadow = cs.boxShadow !== "none" && cs.boxShadow !== "";
    return { tag: a.tagName, ring: outline || shadow };
  });
  await expect.poll(async () => (await ring()).tag, { timeout: 10_000 }).toBe("INPUT");
  expect((await ring()).ring).toBe(true);
  await page.keyboard.press("Tab");
  await expect.poll(async () => (await ring()).tag, { timeout: 10_000 }).toBe("BUTTON");
  expect((await ring()).ring).toBe(true);
});
