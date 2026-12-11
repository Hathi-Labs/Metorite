/**
 * The parent picker of a custom screen, in a real Chromium (STU-FILE Q6, slice 7, task 5775).
 *
 * It uses the stubbed harness of `e2e/studio-custom-screen.spec.ts`: no dev server, and `page.route` serves
 * one origin. The host page bundles the REAL `CustomScreen`, `ccBridge.ts`, `filePick.ts`, `fileThumb.ts`
 * and `createRealDoor`, and the REAL runtime asset of a screen. The upload route and the serve route are
 * stubs that keep what they get.
 *
 * It proves the activation path of the HTML Standard: a click inside the sandboxed frame fires the
 * `filechooser` event of the PAGE, for the hidden input of the parent. The stubbed upload route then gets the
 * bytes of the chosen file, and the frame gets a thumbnail with no EXIF block. With no activation, the parent
 * shows its own button that names the app and the field. `door.file` and `door.download` read the stubbed
 * serve route, and the download saves the file.
 *
 * Advisory (R7): nothing runs `e2e/` in CI. Run it by name: `npx playwright test e2e/studio-pick-file.spec.ts`.
 */
import fs from "node:fs";
import path from "node:path";

import { build } from "esbuild";
import { expect, test, type Frame, type Page } from "@playwright/test";

import { buildScreenCompileWorker, buildScreenRuntime } from "../src/lib/studio/frameBuild";
import { appTokenCss } from "../src/lib/theme/app-tokens";
import { THEME } from "../src/lib/theme/themes";

const ROOT = path.resolve(__dirname, "..");
const ORIGIN = "http://localhost:3989";
const PKG = "123e4567-e89b-12d3-a456-426614174000";
const FID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
const RID = "7d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a";
const PDF = Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "latin1");

/** The result of a pick, as JSON in `data-out`. The preview must be a JPEG with no EXIF block. */
const SHOW = [
  "function hasExif(b: ArrayBuffer): boolean {",
  "  const u = new Uint8Array(b);",
  "  for (let i = 0; i + 4 < u.length; i += 1) if (u[i] === 0x45 && u[i + 1] === 0x78 && u[i + 2] === 0x69 && u[i + 3] === 0x66 && u[i + 4] === 0) return true;",
  "  return false;",
  "}",
  "function show(f: { id: string | null; name: string; mime: string; size: number; preview: ArrayBuffer | null } | null): string {",
  "  if (!f) return \"null\";",
  "  const p = f.preview;",
  "  return JSON.stringify({ id: f.id, name: f.name, mime: f.mime, size: f.size, preview: p ? p.byteLength : 0,",
  "    jpeg: p ? new Uint8Array(p)[0] === 0xff && new Uint8Array(p)[1] === 0xd8 : false, exif: p ? hasExif(p) : null });",
  "}",
].join("\n");

/** A click in the frame asks for a file. */
const CLICK = {
  "index.tsx": [
    'import { useState } from "react";',
    'import { type StudioDataDoor } from "@cc/ui/blocks";',
    SHOW,
    "export default function Pick({ door }: { door: StudioDataDoor }) {",
    '  const [out, setOut] = useState("none");',
    "  const go = () => {",
    '    door.pickFile!({ object: "expense", field: "receipt", accept: "image/*,.pdf" }).then((f) => setOut(show(f)), (e: Error) => setOut("error " + e.message));',
    "  };",
    '  return <div className="p-3"><button data-pick="" onClick={go}>Pick a receipt</button><p data-out={out}>{out}</p></div>;',
    "}",
    "",
  ].join("\n"),
};

/**
 * A pick now, or a pick 7 s after the click. Chromium ends the transient activation of a click after 5 s, so
 * the later pick has none. ⚠️ Each `evaluate` of Playwright gives the page activation, and so does each
 * `expect` that polls. So a test waits with `waitForTimeout` alone while the later pick runs.
 */
const LATER = {
  "index.tsx": [
    'import { useRef, useState } from "react";',
    'import { type StudioDataDoor } from "@cc/ui/blocks";',
    SHOW,
    "export default function Later({ door }: { door: StudioDataDoor }) {",
    '  const [out, setOut] = useState("0:none");',
    "  const n = useRef(0);",
    "  const go = () => {",
    "    const k = (n.current += 1);",
    '    door.pickFile!({ object: "expense", field: "receipt" }).then((f) => setOut(k + ":" + show(f)), (e: Error) => setOut(k + ":error " + e.message));',
    "  };",
    '  return <div className="flex gap-2 p-3"><button data-now="" onClick={go}>Now</button><button data-later="" onClick={() => setTimeout(go, 7000)}>Later</button><p data-out={out}>{out}</p></div>;',
    "}",
    "",
  ].join("\n"),
};

/** A form with a FileField. Clear empties the value, and Next opens another record. */
const FORM = {
  "index.tsx": [
    'import { useState } from "react";',
    'import { FileField, type StudioDataDoor } from "@cc/ui/blocks";',
    "export default function Form({ door }: { door: StudioDataDoor }) {",
    '  const [record, setRecord] = useState("r1");',
    "  const [value, setValue] = useState<{ id: string } | null>(null);",
    '  return <div className="flex flex-col gap-2 p-3">',
    '    <div data-field="held"><FileField door={door} object="expense" field="receipt" record={record} value={value} onChange={setValue} label="Receipt" /></div>',
    '    <div data-field="loose"><FileField door={door} object="expense" field="receipt" record={record} label="Photo" /></div>',
    '    <button data-clear="" onClick={() => setValue(null)}>Clear</button>',
    '    <button data-next="" onClick={() => { setRecord((r) => r + "x"); setValue(null); }}>Next</button>',
    "  </div>;",
    "}",
    "",
  ].join("\n"),
};

/** door.file and door.download of one file of a record. */
const READ = {
  "index.tsx": [
    'import { useState } from "react";',
    'import { type StudioDataDoor } from "@cc/ui/blocks";',
    `const REF = { object: "expense", record: "${RID}", field: "receipt", id: "${FID}" };`,
    "export default function Read({ door }: { door: StudioDataDoor }) {",
    '  const [out, setOut] = useState("none");',
    "  const open = () => door.file!(REF).then((f) => setOut([f.name, f.mime, f.size, new TextDecoder().decode(f.bytes).slice(0, 8)].join(\"|\")), (e: Error) => setOut(\"error \" + e.message));",
    "  const save = () => door.download!(REF).then((ok) => setOut(\"saved \" + ok), (e: Error) => setOut(\"error \" + e.message));",
    "  const bad = () => door.file!({ ...REF, object: \"x/../../../../email/messages\" }).then(() => setOut(\"read\"), (e: Error & { reason?: string }) => setOut(\"refused \" + (e.reason || e.message)));",
    '  return <div className="flex gap-2 p-3"><button data-open="" onClick={open}>Open</button><button data-save="" onClick={save}>Save</button><button data-bad="" onClick={bad}>Bad</button><p data-out={out}>{out}</p></div>;',
    "}",
    "",
  ].join("\n"),
};

const HARNESS = `
import { createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { createRealDoor } from "@/lib/studio/realDoor";
import { pickWordsOf } from "@/lib/studio/filePick";
import { __setStudioCodeFirstForTests, __setStudioFileUploadForTests } from "@/lib/shell/shellPrefs";

// The two facts of the shell read. Off either one, the frame has no file method.
__setStudioCodeFirstForTests(true);
__setStudioFileUploadForTests(true);
const H = window.__harness;
const door = createRealDoor({ packageId: H.pkg, actions: [{ id: "list_expense", uses: "object:expense.list" }] });
const words = pickWordsOf("Expense claims", [{ name: "expense", fields: [{ key: "receipt", label: "Receipt", type: "file" }] }]);
const cell = (id, files) => h("section", { id, className: "rounded-xl border border-border bg-card p-3" },
  h(ScreenCellBoundary, null, h(CustomScreen, { screenId: id, files, door, onNavigate: () => undefined, pickWords: words })));
function Page() {
  return h("div", { className: "grid gap-3 p-3" }, ...H.cells.map(([id, files]) => cell(id, files)));
}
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
      define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
      logLevel: "silent",
    }),
  ]);
  harness = host.outputFiles[0].text;
  assets["/studio/screen/manifest.json"] = { body: JSON.stringify({ version: runtime.version, runtime: "runtime.js", css: "kit.css" }), type: "application/json" };
  assets["/studio/screen/runtime.js"] = { body: runtime.js, type: "text/javascript" };
  assets["/studio/screen/kit.css"] = { body: runtime.css, type: "text/css" };
  assets["/studio/screen/compile-worker.js"] = { body: worker, type: "text/javascript" };
  assets["/studio/screen/esbuild.wasm"] = { body: fs.readFileSync(path.join(ROOT, "node_modules/esbuild-wasm/esbuild.wasm")), type: "application/wasm" };
  assets["/host.css"] = { body: runtime.css, type: "text/css" };
});

interface Upload { url: URL; type: string | null; body: Buffer }

async function open(page: Page, cells: [string, Record<string, string>][]): Promise<{ uploads: Upload[]; fromFrame: string[] }> {
  const uploads: Upload[] = [];
  const fromFrame: string[] = [];
  page.on("request", (r) => {
    let frame = false;
    try { frame = r.frame() !== page.mainFrame(); } catch { frame = false; }
    if (frame && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) fromFrame.push(r.url());
  });
  await page.setViewportSize({ width: 1100, height: 900 });
  await page.route(`${ORIGIN}/**`, async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    if (u.pathname === "/") {
      const data = JSON.stringify({ pkg: PKG, cells }).replace(/</g, "\\u003c");
      const html =
        `<!doctype html><html class="dark"><head><meta charset="utf-8"><link rel="stylesheet" href="/host.css">` +
        `<style>:root{color-scheme:dark;\n${appTokenCss(THEME, "dark", "  ", "classic")}\n}</style></head>` +
        `<body class="bg-background text-foreground"><div id="root"></div><script>window.__harness = ${data};</script>` +
        `<script>${harness.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    }
    if (u.pathname === `/api/studio/packages/${PKG}/objects/expense/files` && req.method() === "POST") {
      const body = req.postDataBuffer() ?? Buffer.alloc(0);
      uploads.push({ url: u, type: req.headers()["content-type"] ?? null, body });
      const name = u.searchParams.get("name") ?? "";
      const mime = body.subarray(0, 4).toString("latin1") === "%PDF" ? "application/pdf" : "image/jpeg";
      return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ id: FID, name, mime, size_bytes: body.length }) });
    }
    if (u.pathname === `/api/studio/packages/${PKG}/objects/expense/records/${RID}/files/${FID}` && req.method() === "GET") {
      return route.fulfill({ status: 200, body: PDF, headers: {
        "Content-Type": "application/pdf", "Content-Length": String(PDF.length),
        "Content-Disposition": "attachment; filename=\"proof.pdf\"; filename*=UTF-8''proof.pdf",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "Content-Security-Policy": "sandbox",
      } });
    }
    const a = assets[u.pathname];
    if (a) return route.fulfill({ status: 200, contentType: a.type, body: a.body });
    return route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: { code: "not_found" } }) });
  });
  await page.route((u) => !u.href.startsWith(ORIGIN) && !/^(about|data|blob):/.test(u.href), (route) => route.abort());
  await page.goto(`${ORIGIN}/`);
  return { uploads, fromFrame };
}

async function frameOf(page: Page, cell: string): Promise<Frame> {
  const handle = await page.locator(`#${cell} iframe`).elementHandle({ timeout: 30_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error(`no frame in ${cell}`);
  return frame;
}

/** A real JPEG of 900 x 600 that the page draws, with an EXIF block put in after SOI. */
async function jpegWithExif(page: Page): Promise<Buffer> {
  const plain = await page.evaluate(async () => {
    const c = new OffscreenCanvas(900, 600);
    const ctx = c.getContext("2d") as OffscreenCanvasRenderingContext2D;
    ctx.fillStyle = "#3a7bd5";
    ctx.fillRect(0, 0, 900, 600);
    ctx.fillStyle = "#f6d365";
    ctx.fillRect(100, 100, 400, 300);
    const blob = await c.convertToBlob({ type: "image/jpeg", quality: 0.9 });
    return Array.from(new Uint8Array(await blob.arrayBuffer()));
  });
  const jpg = Buffer.from(plain);
  // APP1 "Exif\0\0" with a little-endian TIFF header and an empty IFD: GPS would live in such a block.
  const tiff = Buffer.from([0x49, 0x49, 0x2a, 0x00, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]);
  const body = Buffer.concat([Buffer.from("Exif\0\0", "latin1"), tiff]);
  const app1 = Buffer.concat([Buffer.from([0xff, 0xe1, (body.length + 2) >> 8, (body.length + 2) & 255]), body]);
  return Buffer.concat([jpg.subarray(0, 2), app1, jpg.subarray(2)]);
}

test.describe.configure({ timeout: 120_000 });

test("a click in the frame fires the filechooser of the page, and the stubbed upload route gets the bytes", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const { uploads, fromFrame } = await open(page, [["c-click", CLICK]]);
  const frame = await frameOf(page, "c-click");
  await expect(frame.locator("[data-pick]")).toBeVisible({ timeout: 60_000 });
  const jpeg = await jpegWithExif(page);
  expect(jpeg.includes(Buffer.from("Exif\0\0", "latin1"))).toBe(true);

  const chooserEvent = page.waitForEvent("filechooser", { timeout: 10_000 });
  await frame.locator("[data-pick]").click();
  const chooser = await chooserEvent;
  // The chooser belongs to the hidden input of the PARENT, not to the frame.
  expect(await chooser.element().evaluate((el) => (el as Element).hasAttribute("data-screen-pick-input"))).toBe(true);
  expect(await chooser.element().ownerFrame()).toBe(page.mainFrame());
  await chooser.setFiles({ name: "receipt.jpg", mimeType: "image/jpeg", buffer: jpeg });

  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", /^\{/, { timeout: 20_000 });
  const out = JSON.parse((await frame.locator("[data-out]").getAttribute("data-out")) ?? "{}");
  expect(uploads).toHaveLength(1);
  expect(uploads[0].type).toBe("application/octet-stream");
  expect(uploads[0].url.searchParams.get("field")).toBe("receipt");
  expect(uploads[0].url.searchParams.get("name")).toBe("receipt.jpg");
  expect(uploads[0].body.equals(jpeg)).toBe(true);
  expect(out).toMatchObject({ id: FID, name: "receipt.jpg", mime: "image/jpeg", size: jpeg.length, jpeg: true, exif: false });
  expect(out.preview).toBeGreaterThan(100);
  // No button shows when the picker opened.
  await expect(page.locator("#c-click [data-screen-pick]")).toHaveCount(0);
  expect(fromFrame, "a request from the frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("with no activation, the parent shows its own button, and its click opens the picker", async ({ page }) => {
  const { uploads } = await open(page, [["c-later", LATER]]);
  const frame = await frameOf(page, "c-later");
  await expect(frame.locator("[data-later]")).toBeVisible({ timeout: 60_000 });
  await frame.locator("[data-later]").click();
  // No Playwright call in this window: each one would give the page activation again.
  await page.waitForTimeout(9_000);
  const button = page.locator("#c-later [data-screen-pick] button");
  await expect(button).toBeVisible();
  await expect(button).toHaveText("Choose a file for Receipt in Expense claims");
  const chooserEvent = page.waitForEvent("filechooser", { timeout: 10_000 });
  await button.click();
  const chooser = await chooserEvent;
  expect(await chooser.element().evaluate((el) => (el as Element).hasAttribute("data-screen-pick-input"))).toBe(true);
  await chooser.setFiles({ name: "delivery.pdf", mimeType: "application/pdf", buffer: PDF });
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", /^1:\{/, { timeout: 20_000 });
  const out = JSON.parse(((await frame.locator("[data-out]").getAttribute("data-out")) ?? "").slice(2));
  expect(out).toMatchObject({ id: FID, name: "delivery.pdf", mime: "application/pdf", size: PDF.length, preview: 0 });
  expect(uploads.map((u) => u.body.equals(PDF))).toEqual([true]);
  await expect(page.locator("#c-later [data-screen-pick]")).toHaveCount(0);
});

test("after a cancel, no button shows until a click in the frame opens the picker again", async ({ page }) => {
  await open(page, [["c-later", LATER]]);
  const frame = await frameOf(page, "c-later");
  await expect(frame.locator("[data-now]")).toBeVisible({ timeout: 60_000 });
  // With no filechooser listener, headless Chromium cancels the picker at once: the cancel answers null.
  await frame.locator("[data-now]").click();
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", "1:null", { timeout: 10_000 });
  // A pick with no activation while it is quiet: null at once, and no button.
  await frame.locator("[data-later]").click();
  await page.waitForTimeout(9_000);
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", "2:null");
  await expect(page.locator("#c-later [data-screen-pick]")).toHaveCount(0);
  // The next click in the frame opens the picker of the parent again.
  const chooserEvent = page.waitForEvent("filechooser", { timeout: 10_000 });
  await frame.locator("[data-now]").click();
  const chooser = await chooserEvent;
  await chooser.setFiles({ name: "delivery.pdf", mimeType: "application/pdf", buffer: PDF });
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", /^3:\{/, { timeout: 20_000 });
});

test("door.file moves the bytes to the frame, door.download saves the file, and a bad part reads nothing", async ({ page }) => {
  const seen: string[] = [];
  page.on("request", (r) => seen.push(new URL(r.url()).pathname));
  await open(page, [["c-read", READ]]);
  const frame = await frameOf(page, "c-read");
  await expect(frame.locator("[data-open]")).toBeVisible({ timeout: 60_000 });
  await frame.locator("[data-open]").click();
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", `proof.pdf|application/pdf|${PDF.length}|%PDF-1.4`, { timeout: 10_000 });

  const downloadEvent = page.waitForEvent("download", { timeout: 10_000 });
  await frame.locator("[data-save]").click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe("proof.pdf");
  const saved = fs.readFileSync((await download.path()) as string);
  expect(saved.equals(PDF)).toBe(true);
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", "saved true");

  const before = seen.length;
  await frame.locator("[data-bad]").click();
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", /^refused A file call names an object/);
  expect(seen.slice(before).filter((p) => p.startsWith("/api/"))).toEqual([]);
});

// Review P2-3 of PR 4227. Mutation (2026-12-10): drop the reset of `FileField` -> red at "Clear".
test("FileField shows no old file after its value is cleared, or for another record", async ({ page }) => {
  await open(page, [["c-form", FORM]]);
  const frame = await frameOf(page, "c-form");
  const pick = async (which: string) => {
    const field = frame.locator(`[data-field="${which}"]`);
    const chooserEvent = page.waitForEvent("filechooser", { timeout: 10_000 });
    await field.getByRole("button", { name: /Choose a file|Replace/ }).click();
    await (await chooserEvent).setFiles({ name: "delivery.pdf", mimeType: "application/pdf", buffer: PDF });
    await expect(field.getByText("delivery.pdf")).toBeVisible({ timeout: 20_000 });
    return field;
  };
  await expect(frame.locator("[data-clear]")).toBeVisible({ timeout: 60_000 });
  const held = await pick("held");
  await frame.locator("[data-clear]").click();
  await expect(held.getByText("No file yet.")).toBeVisible();
  await pick("held");
  const loose = await pick("loose");
  await expect(held.getByText("delivery.pdf")).toBeVisible();
  await frame.locator("[data-next]").click();
  await expect(held.getByText("No file yet.")).toBeVisible();
  await expect(loose.getByText("No file yet.")).toBeVisible();
});
