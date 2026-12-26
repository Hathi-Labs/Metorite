/**
 * A screen's own `<form onSubmit>` in the sandboxed frame of a custom screen (task 6604, STU-EVAL-R5-F2).
 *
 * The frame is `sandbox="allow-scripts"` and nothing more, so the browser blocks a form submission before the
 * `submit` event. Round 5 of the Studio build eval pressed "Submit claim", "Add customer" and "Create ticket" in two
 * apps that Mira built, and nothing happened. `lib/studio/frameSubmit.ts` sends the `submit` event itself and keeps
 * `allow-forms` off. Only a browser with the real sandbox shows the fault, so this spec runs one.
 *
 * It uses the stubbed harness of `e2e/studio-screen-frame.spec.ts`: no dev server, `page.route` serves one origin,
 * and the host page bundles the REAL `CustomScreen` and the REAL runtime asset of a screen.
 *
 * 1. A click on a submit button runs the screen's onSubmit once, with the value of the field.
 * 2. Enter in a field of a form with a submit button runs it once (the browser clicks the button).
 * 3. Enter in the one field of a form with no submit button runs it.
 * 4. A required field that is empty stops the submit, and a filled one lets it through.
 * 5. A submit button whose own onClick cancels the click keeps that choice: no submit.
 * 6. The frame logs no "Blocked form submission".
 * 7. A button with no type attribute does not submit (kit parts draw such buttons), and Enter in a form with two
 *    fields and no button submits nothing, as the browser (review of PR 4860).
 * 8. A button that the screen swaps for its Save button during the click does not submit (task 6671). The next
 *    click, on the Save button, does.
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Frame, type Page } from "@playwright/test";

import { buildScreenCompileWorker, buildScreenRuntime } from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3992";
const PKG = "123e4567-e89b-12d3-a456-426614174001";

/** Forms, each in the shape that Mira writes. Each submit writes what it saw into data-out. */
const SCREEN = {
  "index.tsx": [
    'import { useState } from "react";',
    'import { Button, Input } from "@cc/ui/blocks";',
    "export default function Forms() {",
    '  const [out, setOut] = useState("none");',
    "  const [n, setN] = useState(0);",
    "  const [editing, setEditing] = useState(false);",
    "  const [off, setOff] = useState(false);",
    "  const saw = (text: string) => { setN((x) => x + 1); setOut(text); };",
    '  return <div className="flex flex-col gap-2 p-3">',
    '    <form data-f1="" onSubmit={(e) => { e.preventDefault(); saw("saved:" + String(new FormData(e.currentTarget).get("note") ?? "")); }}>',
    '      <Input data-in="" name="note" placeholder="A note" />',
    '      <Button data-go="" type="submit">Save</Button>',
    "    </form>",
    '    <form data-f2="" onSubmit={(e) => { e.preventDefault(); saw("enter-only"); }}>',
    '      <input data-in2="" name="q" placeholder="Search" />',
    "    </form>",
    '    <form data-f3="" onSubmit={(e) => { e.preventDefault(); saw("required-sent"); }}>',
    '      <input data-req="" name="must" required />',
    '      <button data-go3="" type="submit">Send</button>',
    "    </form>",
    '    <form data-f4="" onSubmit={(e) => { e.preventDefault(); saw("own-onclick-submitted"); }}>',
    '      <button data-go4="" type="submit" onClick={(e) => { e.preventDefault(); setOut("own-onclick"); }}>Mine</button>',
    "    </form>",
    '    <form data-f5="" onSubmit={(e) => { e.preventDefault(); saw("untyped-submitted"); }}>',
    '      <input data-in5="" name="x" />',
    '      <button data-go5="" onClick={() => setOut("untyped-click")}>Plain</button>',
    "    </form>",
    '    <form data-f6="" onSubmit={(e) => { e.preventDefault(); saw("two-fields-submitted"); }}>',
    '      <input data-a="" name="a" />',
    '      <input data-b="" name="b" type="email" />',
    "    </form>",
    '    <form data-f7="" onSubmit={(e) => { e.preventDefault(); saw("swap-saved"); }}>',
    '      <input data-in7="" name="t" />',
    '      {editing ? <Button data-swap="" type="submit">Save</Button> : <Button data-swap="" type="button" onClick={() => { setEditing(true); setOut("editing"); }}>Edit</Button>}',
    "    </form>",
    '    <form id="f8" data-f8="" onSubmit={(e) => { e.preventDefault(); saw("outside-saved"); }}>',
    '      <input data-in8="" name="o" />',
    "    </form>",
    '    <button data-go8="" type="submit" form="f8" disabled={off}>Save outside</button>',
    '    <button data-off8="" type="button" onClick={() => setOff(true)}>Switch off</button>',
    '    <p data-out={out} data-n={String(n)}>{out}</p>',
    "  </div>;",
    "}",
    "",
  ].join("\n"),
};

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { createRealDoor } from "@/lib/studio/realDoor";
import { __setStudioCodeFirstForTests } from "@/lib/shell/shellPrefs";

__setStudioCodeFirstForTests(true);
const H = window.__harness;
const door = createRealDoor({ packageId: H.pkg, actions: [] });
createRoot(document.getElementById("root")).render(
  h("section", { id: "c-forms", className: "rounded-xl border border-border bg-card p-3" },
    h(ScreenCellBoundary, null, h(CustomScreen, { screenId: "c-forms", files: H.files, door, onNavigate: () => undefined }))),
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

const blocked: string[] = [];

async function open(page: Page): Promise<Frame> {
  blocked.length = 0;
  page.on("console", (m) => { if (/Blocked form submission/i.test(m.text())) blocked.push(m.text()); });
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
  const handle = await page.locator("#c-forms iframe").elementHandle({ timeout: 60_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("no frame in the cell");
  await expect(frame.locator("[data-in]")).toBeVisible({ timeout: 60_000 });
  // The real sandbox: nothing more than allow-scripts (the fault needs it).
  expect(await page.locator("#c-forms iframe").getAttribute("sandbox")).toBe("allow-scripts");
  return frame;
}

const out = (frame: Frame) => frame.locator("[data-out]");

test.describe.configure({ timeout: 120_000 });

test("a click on the submit button runs the screen's onSubmit once, with the field's value", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-in]").fill("hello");
  await frame.locator("[data-go]").click();
  await expect(out(frame)).toHaveAttribute("data-out", "saved:hello");
  await expect(out(frame)).toHaveAttribute("data-n", "1");
  expect(blocked).toEqual([]);
});

test("Enter in a field of a form with a submit button runs onSubmit once", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-in]").fill("by enter");
  await frame.locator("[data-in]").press("Enter");
  await expect(out(frame)).toHaveAttribute("data-out", "saved:by enter");
  await page.waitForTimeout(500);
  await expect(out(frame)).toHaveAttribute("data-n", "1");
  expect(blocked).toEqual([]);
});

test("Enter in the one field of a form with no submit button runs onSubmit", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-in2]").fill("x");
  await frame.locator("[data-in2]").press("Enter");
  await expect(out(frame)).toHaveAttribute("data-out", "enter-only");
  expect(blocked).toEqual([]);
});

test("an empty required field stops the submit, and a filled one lets it through", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-go3]").click();
  await page.waitForTimeout(500);
  await expect(out(frame)).toHaveAttribute("data-out", "none");
  await frame.locator("[data-req]").fill("now");
  await frame.locator("[data-go3]").click();
  await expect(out(frame)).toHaveAttribute("data-out", "required-sent");
});

test("a submit button that cancels its own click keeps that choice", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-go4]").click();
  await expect(out(frame)).toHaveAttribute("data-out", "own-onclick");
  await page.waitForTimeout(500);
  await expect(out(frame)).toHaveAttribute("data-out", "own-onclick");
  await expect(out(frame)).toHaveAttribute("data-n", "0");
});

test("a button with no type attribute runs only its own click, and the form is not sent", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-go5]").click();
  await expect(out(frame)).toHaveAttribute("data-out", "untyped-click");
  await page.waitForTimeout(500);
  await expect(out(frame)).toHaveAttribute("data-out", "untyped-click");
  await expect(out(frame)).toHaveAttribute("data-n", "0");
});

test("Enter in a form with two fields and no button sends nothing, as the browser", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-a]").fill("Asha");
  await frame.locator("[data-a]").press("Enter");
  await page.waitForTimeout(800);
  await expect(out(frame)).toHaveAttribute("data-out", "none");
  await expect(out(frame)).toHaveAttribute("data-n", "0");
});


test("a button that turns into the Save button during the click does not submit, and Save then does (task 6671)", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-swap]").click();
  await expect(out(frame)).toHaveAttribute("data-out", "editing");
  await page.waitForTimeout(800);
  await expect(out(frame)).toHaveAttribute("data-out", "editing");
  await expect(out(frame)).toHaveAttribute("data-n", "0");
  await frame.locator("[data-swap]").click();
  await expect(out(frame)).toHaveAttribute("data-out", "swap-saved");
  await expect(out(frame)).toHaveAttribute("data-n", "1");
});

test("Enter with the save button outside the form runs onSubmit once, and not while it is off (task 6677)", async ({ page }) => {
  const frame = await open(page);
  await frame.locator("[data-in8]").fill("one");
  await frame.locator("[data-in8]").press("Enter");
  await expect(out(frame)).toHaveAttribute("data-out", "outside-saved");
  await expect(out(frame)).toHaveAttribute("data-n", "1");
  await frame.locator("[data-off8]").click();
  await expect(frame.locator("[data-go8]")).toBeDisabled();
  await frame.locator("[data-in8]").press("Enter");
  await page.waitForTimeout(800);
  await expect(out(frame)).toHaveAttribute("data-n", "1");
  expect(blocked).toEqual([]);
});
