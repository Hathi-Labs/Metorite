/**
 * A kit block in the frame of a custom screen (L4a, task 4784, done-when 5).
 *
 * The real frame (`buildSrcDoc` of `lib/theme/sandbox-frame.ts`, with `FRAME_CSP`)
 * in an iframe with `sandbox="allow-scripts"` and nothing more. In it, the fixture
 * screen `lib/studio/kitScreenFixture.tsx` draws `StudioStat` from `@cc/ui/blocks`
 * with React 19, over the sample door. No dev server is used: the page is set
 * from a string, as in `react-artifact.spec.ts`.
 *
 * What it holds that a unit test cannot:
 *  1. the bundle runs under the CSP of the frame with no page error;
 *  2. the colours of a kit block follow `--cc-*`, in light mode and in dark mode,
 *     and after a live theme patch of the bridge;
 *  3. the React in the frame is the React of package.json;
 *  4. L4b (task 4882): a screen that `__ccScreen.mount` draws gets the controls of
 *     the app (`Input`, `Textarea`, `Checkbox`) and a toast, with each glyph;
 *  5. L4d-1 (task 4884): a `StudioDetail` draws its rich text with the frame
 *     renderer. A click on an in-app link posts `nav.open` through the real
 *     screen SDK of `ccBridge.ts`, and does not move the frame;
 *  6. STU-L4b-2 (task 5070): a `StudioForm` checks its fields in the frame. A
 *     relation is read-only. A submit goes through the real screen SDK as ONE
 *     `door.run` (STU-L1c), and the page answers it as the parent does: after the
 *     card, with the answer of the spend or a refusal. While it waits, the form
 *     shows the waiting sentence, and a second Enter sends nothing. The sandbox has
 *     no `allow-forms`, so the browser must run this case;
 *  7. STU-L4c-2 (task 5076): a `StudioTable` and a `StudioBoard` only show rows
 *     in the frame. With `editable`, `rowActions`, `bulk` and `update` set, there
 *     is no edit button, row action, select box, move button or draggable card.
 *     Clicks, keys, a drag and a right click post no `door.run`. At 390 px a wide
 *     table scrolls, and the page itself does not.
 *
 * Set `KIT_FRAME_SHOTS=<dir>` to write the captures of the visual review.
 */
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

import { expect, test, type Frame, type Page } from "@playwright/test";
import { build } from "esbuild";

import { buildFrameBundle, buildFrameCss, kitClosure } from "../src/lib/studio/frameBuild";
import { frameMarkup, screenIconNames } from "../src/lib/studio/frameRuntime";
import { buildSrcDoc } from "../src/lib/theme/sandbox-frame";
import { THEME } from "../src/lib/theme/themes";
import type { ThemeMode } from "../src/lib/theme/types";

const ROOT = path.resolve(__dirname, "..");
const PKG = JSON.parse(fs.readFileSync(path.join(ROOT, "package.json"), "utf8")) as { dependencies: Record<string, string> };
const SHOTS = process.env.KIT_FRAME_SHOTS;

/** The host of the screen in the frame. It reports each error of the frame to the page. */
const ENTRY = `
import { createElement, version } from "react";
import { createRoot } from "react-dom/client";
import Screen from "./src/lib/studio/kitScreenFixture";
import { makeSampleDoor } from "./src/lib/studio/sampleDoor";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
document.documentElement.setAttribute("data-react", version);
createRoot(document.getElementById("root")!).render(createElement(Screen, { door: makeSampleDoor(undefined, undefined, 30) }));
`;

/** L4b: a screen with the controls of the kit, drawn by the mount of the runtime. */
const CONTROLS = `
import { useState } from "react";
import "./src/lib/studio/screenRuntime";
import { Button, Checkbox, Input, Textarea, useToast } from "@cc/ui/blocks";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
function Controls() {
  const toast = useToast();
  const [name, setName] = useState("");
  const [done, setDone] = useState(false);
  return (
    <div data-controls="" className="flex flex-col gap-3 p-3">
      <Input icon="Search" aria-label="Name" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
      <Textarea aria-label="Note" placeholder="Note" rows={3} />
      <label className="flex items-center gap-2 text-sm text-foreground">
        <Checkbox checked={done} onChange={(e) => setDone(e.target.checked)} /> Visit done
      </label>
      <div className="flex gap-2">
        <Button size="sm" onClick={() => toast.show({ key: "ok", title: "Visit saved", description: name })}>Save</Button>
        <Button size="sm" variant="secondary" onClick={() => toast.show({ key: "bad", variant: "error", title: "The save failed" })}>Fail</Button>
      </div>
    </div>
  );
}
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Controls);
`;

/** L4d-1: a screen that draws one record with `StudioDetail`, with rich text and an in-app link. */
const NOTES = [
  "## Visit notes",
  "See [the open quotes](/crm?stage=quoted) and [the pump sheet](https://example.com/p100).",
  "- Pump checked\n- [x] Seal replaced\n- [ ] Order a spare",
  "> The seal wears fast in summer.",
  "| Part | Qty |\n|---|---|\n| Seal | 2 |\n| Gasket | 1 |",
  "Part `P-100`.",
  "```\nflow 12.4\nhead 31.0\n```",
  "![site photo](https://attacker.example/p.png)",
  "![dot](data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7)",
].join("\n\n");
const DETAIL = `
import "./src/lib/studio/screenRuntime";
import { StudioDetail, type FieldSpec } from "@cc/ui/blocks";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
const fields: FieldSpec[] = [
  { key: "title", type: "text", label: "Title" },
  { key: "stage", type: "select", label: "Stage", options: ["Quoted", "Won"] },
  { key: "tags", type: "multiSelect", label: "Tags", options: ["pump", "warranty", "urgent"] },
  { key: "owner", type: "person", label: "Owner" },
  { key: "agent", type: "person", label: "Agent" },
  { key: "site", type: "url", label: "Site" },
  { key: "phone", type: "text", label: "Phone" },
  { key: "notes", type: "richText", label: "Notes" },
];
const record = {
  title: "Pump service, Block C", stage: "Quoted", tags: ["pump", "warranty"],
  owner: "priya@example.com", agent: "agent:mira", site: "https://example.com/block-c",
  notes: ${JSON.stringify(NOTES)},
};
function Detail() {
  return (
    <div data-detail="" className="p-3">
      <StudioDetail title="Visit 14" fields={fields} record={record} />
    </div>
  );
}
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Detail);
`;

/** STU-L4b-2: a screen with a `StudioForm`, over the door that the mount of the runtime gives. */
const FORM = `
import "./src/lib/studio/screenRuntime";
import { StudioForm, type FieldSpec, type StudioDataDoor } from "@cc/ui/blocks";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
const fields: FieldSpec[] = [
  { key: "title", type: "text", label: "Title", required: true },
  { key: "email", type: "email", label: "Contact email" },
  { key: "stage", type: "select", label: "Stage", options: ["Quoted", "Won"] },
  { key: "customer", type: "relation", label: "Customer", to: "customer" },
  { key: "sites", type: "relation", label: "Sites", to: "site", many: true },
  { key: "account", type: "relation", label: "Account", to: "crm.company" },
  { key: "urgent", type: "checkbox", label: "Urgent" },
  { key: "notes", type: "longText", label: "Notes" },
];
const names = { "rec-acme": "Acme Plant", "rec-north": "North yard", "rec-block": "Block C" };
function Form({ door }: { door: StudioDataDoor }) {
  return (
    <div data-form="" className="p-3">
      <StudioForm door={door} action="object:visit.create" title="New visit" fields={fields} names={names}
        initial={{ title: "Pump service", customer: { id: "rec-acme" }, sites: [{ id: "rec-north" }, { id: "rec-block" }] }}
        targets={{ customer: { label: "Customer", fields: [] }, site: { label: "Site", fields: [] } }} />
    </div>
  );
}
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Form);
`;

/**
 * STU-L4b-2 fix round: a screen that gives its `StudioForm` a new `initial` after the mount. The
 * draft stays the one of the first record, so the form must show the links that a save sends.
 */
const FORM_SWAP = `
import "./src/lib/studio/screenRuntime";
import { useState } from "react";
import { StudioForm, type FieldSpec, type StudioDataDoor } from "@cc/ui/blocks";
const fields: FieldSpec[] = [
  { key: "title", type: "text", label: "Title", required: true },
  { key: "customer", type: "relation", label: "Customer", to: "customer" },
  { key: "sites", type: "relation", label: "Sites", to: "site", many: true },
];
const names = { "rec-acme": "Acme Plant", "rec-north": "North yard", "rec-block": "Block C" };
const FIRST = { title: "Pump service", customer: { id: "rec-acme" }, sites: [{ id: "rec-north" }] };
const SECOND = { title: "Valve check", customer: { id: "rec-north" }, sites: [{ id: "rec-block" }] };
function Swap({ door }: { door: StudioDataDoor }) {
  const [record, setRecord] = useState<Record<string, unknown>>(FIRST);
  return (
    <div data-form="" className="space-y-3 p-3">
      <button type="button" data-swap="" onClick={() => setRecord(SECOND)}>Open the second record</button>
      <StudioForm door={door} action="object:visit.update" extraArgs={{ id: "v1" }} title="Visit"
        fields={fields} names={names} initial={record} />
    </div>
  );
}
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Swap);
`;

/**
 * STU-L4c-2: a screen that gives its `StudioTable` and `StudioBoard` every prop that makes them
 * write in the app. The second table has two columns, so it stays a table on a phone, and its
 * long unbroken value makes it scroll. The last button is the control of the case: it shows that
 * the page does see a `door.run` that a screen makes.
 */
const TABLE_BOARD = `
import "./src/lib/studio/screenRuntime";
import { StudioBoard, StudioTable, type FieldSpec, type Row, type StudioDataDoor } from "@cc/ui/blocks";
const report = (kind: string, message: unknown) => parent.postMessage({ __cc: true, kind, message: String(message) }, "*");
window.addEventListener("error", (e) => report("kit-error", e.message));
window.addEventListener("unhandledrejection", (e) => report("kit-error", e.reason));
document.addEventListener("securitypolicyviolation", (e) => report("kit-csp", e.violatedDirective + " " + e.blockedURI));
const fields: FieldSpec[] = [
  { key: "title", type: "text", label: "Title" },
  { key: "status", type: "select", label: "Status", options: ["Planned", "On site", "Closed"] },
  { key: "owner", type: "person", label: "Owner" },
  { key: "visit_date", type: "date", label: "Visit date" },
  { key: "tags", type: "multiSelect", label: "Tags", options: ["Urgent", "Repeat", "Audit"] },
  { key: "done", type: "checkbox", label: "Done" },
];
const rows: Row[] = [
  { id: "v1", title: "Install the press", status: "Planned", owner: "asha@example.com", visit_date: "2026-11-04", tags: ["Urgent", "Audit"], done: false },
  { id: "v2", title: "Service the compressor", status: "On site", owner: "ravi@example.com", visit_date: "2026-11-06", tags: ["Repeat"], done: false },
  { id: "v3", title: "Replace the seal of the pump in Block C", status: "Closed", owner: "priya@example.com", visit_date: "2026-10-28", tags: [], done: true },
  { id: "v4", title: "Survey the new bay", status: "Planned", owner: "asha@example.com", visit_date: "2026-11-12", tags: ["Audit"], done: false },
];
const serialFields: FieldSpec[] = [
  { key: "title", type: "text", label: "Title" },
  { key: "serial", type: "text", label: "Serial" },
];
const serials: Row[] = [{ id: "s1", title: "Press frame", serial: "PRS_2026_000418_PUNE_BAY7_REV_C_0001_SPARE_KIT" }];
const writes = {
  editable: true,
  rowActions: [
    { action: "mark_done", label: "Mark done", args: { id: "row.id" } },
    { action: "peek", label: "Peek", args: { id: "row.id" }, confirm: false },
  ],
  bulk: [{ action: "mark_done", label: "Mark all done", remove: false }],
};
const source = { action: "object:visit.list" };
function Screen({ door }: { door: StudioDataDoor }) {
  return (
    <div data-screen="" className="flex flex-col gap-3 p-3">
      <div data-table="">
        <StudioTable door={door} source={source} rows={rows} data={{ title: "Visits", fields, filterable: true, bulkScope: "visits", ...writes }} />
      </div>
      <div data-wide="">
        <StudioTable door={door} source={source} rows={serials} data={{ title: "Serial numbers", fields: serialFields, bulkScope: "serials", ...writes }} />
      </div>
      <div data-board="">
        <StudioBoard door={door} rows={rows} data={{ fields, groupBy: "status", titleField: "title", cardFields: ["owner", "visit_date", "tags"], update: "object:visit.update", phone: "switch" }} />
      </div>
      <button type="button" data-control="" className="self-start text-xs text-muted-foreground" onClick={() => void door.run("object:visit.update", { id: "v1" })}>
        Run from the screen
      </button>
    </div>
  );
}
(window as unknown as { __ccScreen: { mount: (s: unknown) => void } }).__ccScreen.mount(Screen);
`;

/** The screen SDK of a custom screen, as `CustomScreen.tsx` puts it before the runtime. */
async function screenSdk(): Promise<string> {
  const out = await build({
    entryPoints: [path.join(ROOT, "src/app/build/apps/lib/ccBridge.ts")],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic",
    tsconfig: path.join(ROOT, "tsconfig.json"), logLevel: "silent",
  });
  const mod = { exports: {} as { buildScreenSdk: (o: { slug: string; nonce: string }) => string } };
  new Function("module", "exports", "require", out.outputFiles[0].text)(mod, mod.exports, createRequire(__filename));
  return mod.exports.buildScreenSdk({ slug: "detail", nonce: "nonce-1" });
}

/**
 * The icon map that the parent sends, from `buildIconMap` of the app. esbuild
 * builds it for node, because the loader of the spec does not map `@/`.
 */
async function iconMap(names: string[]): Promise<Record<string, string>> {
  const out = await build({
    entryPoints: [path.join(ROOT, "src/lib/iconSvg.ts")],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic",
    tsconfig: path.join(ROOT, "tsconfig.json"), logLevel: "silent",
  });
  const mod = { exports: {} as { buildIconMap: (n: unknown) => Record<string, string> } };
  new Function("module", "exports", "require", out.outputFiles[0].text)(mod, mod.exports, createRequire(__filename));
  return mod.exports.buildIconMap(names);
}

let icons: Record<string, string> = {};
let js = "";
let controlsJs = "";
let detailJs = "";
let detailIcons: Record<string, string> = {};
let formJs = "";
let formIcons: Record<string, string> = {};
let swapJs = "";
let gridJs = "";
let gridIcons: Record<string, string> = {};
let sdk = "";
let css = "";

test.beforeAll(async () => {
  css = await buildFrameCss(await kitClosure(ROOT), ROOT);
  js = (await buildFrameBundle(ENTRY, ROOT, ROOT)).js;
  // The icon shim, as in the runtime asset, so each glyph comes from the map of the bridge.
  controlsJs = (await buildFrameBundle(CONTROLS, ROOT, ROOT, { iconShim: true })).js;
  icons = await iconMap(screenIconNames({ "index.tsx": CONTROLS }));
  detailJs = (await buildFrameBundle(DETAIL, ROOT, ROOT, { iconShim: true })).js;
  detailIcons = await iconMap(screenIconNames({ "index.tsx": DETAIL }));
  formJs = (await buildFrameBundle(FORM, ROOT, ROOT, { iconShim: true })).js;
  formIcons = await iconMap(screenIconNames({ "index.tsx": FORM }));
  swapJs = (await buildFrameBundle(FORM_SWAP, ROOT, ROOT, { iconShim: true })).js;
  gridJs = (await buildFrameBundle(TABLE_BOARD, ROOT, ROOT, { iconShim: true })).js;
  gridIcons = await iconMap(screenIconNames({ "index.tsx": TABLE_BOARD }));
  sdk = await screenSdk();
});

function host(srcDoc: string, width: number, height = 420): string {
  return (
    `<!doctype html><html><body style="margin:0;background:#888">` +
    `<iframe id="f" sandbox="allow-scripts" style="width:${width}px;height:${height}px;border:0" ` +
    `srcdoc="${srcDoc.replace(/&/g, "&amp;").replace(/"/g, "&quot;")}"></iframe>` +
    `<script>window.__msgs=[];window.__sdk=[];addEventListener("message",e=>{` +
    `if(e.data&&e.data.__cc)window.__msgs.push(e.data);` +
    `if(e.data&&e.data.__ccsdk)window.__sdk.push(e.data)});` +
    // The page answers a call of the screen SDK as the parent does, with the id of the call.
    `window.__reply=(id,part)=>document.getElementById("f").contentWindow.postMessage(Object.assign({__ccsdk:true,id},part),"*");<` +
    `/script></body></html>`
  );
}

async function openFrame(page: Page, mode: ThemeMode, width = 720): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setContent(host(buildSrcDoc(frameMarkup(js, css), THEME, mode, {}, "classic", "screen"), width));
  await expect(page.locator("#f")).toHaveAttribute("sandbox", "allow-scripts");
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-studio-stat]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

/** The paint of the Stat, beside the value of each `--cc-*` token it must follow. */
async function paint(frame: Frame) {
  return frame.evaluate(() => {
    const read = (css: Partial<CSSStyleDeclaration>) => {
      const probe = document.createElement("div");
      Object.assign(probe.style, css);
      document.body.appendChild(probe);
      const s = getComputedStyle(probe);
      const out = { bg: s.backgroundColor, fg: s.color, border: s.borderTopColor };
      probe.remove();
      return out;
    };
    const stat = document.querySelector("[data-studio-stat]") as HTMLElement;
    const value = document.querySelector("[data-stat-value]") as HTMLElement;
    const spark = stat.querySelector("polyline")?.closest("svg");
    const s = getComputedStyle(stat);
    return {
      statBg: s.backgroundColor,
      statBorder: s.borderTopColor,
      valueColor: getComputedStyle(value).color,
      sparkColor: spark ? getComputedStyle(spark).color : null,
      cc: read({ backgroundColor: "var(--cc-card)", color: "var(--cc-fg)", borderTopColor: "var(--cc-border)", borderTopStyle: "solid", borderTopWidth: "1px" }),
      ccPrimary: read({ color: "var(--cc-primary)" }).fg,
      react: document.documentElement.getAttribute("data-react"),
      origin: location.origin,
      value: value.textContent,
    };
  });
}

test("a kit Stat draws in the locked frame, with React 19 and the --cc-* colours of each mode", async ({ page }) => {
  const seen: Record<string, Awaited<ReturnType<typeof paint>>> = {};
  for (const mode of ["dark", "light"] as const) {
    const { frame, errors } = await openFrame(page, mode);
    const p = await paint(frame);
    seen[mode] = p;
    expect(p.origin, "the frame has an opaque origin").toBe("null");
    expect(p.react).toBe(PKG.dependencies.react);
    expect(p.value ?? "").toMatch(/\d/);
    expect(p.statBg).toBe(p.cc.bg);
    expect(p.statBorder).toBe(p.cc.border);
    expect(p.valueColor).toBe(p.cc.fg);
    expect(p.sparkColor).toBe(p.ccPrimary);
    const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string; message?: string }[] }).__msgs);
    expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
    expect(errors).toEqual([]);
    page.removeAllListeners("pageerror");
    page.removeAllListeners("console");
  }
  expect(seen.dark.statBg).not.toBe(seen.light.statBg);
  expect(seen.dark.valueColor).not.toBe(seen.light.valueColor);
});

test("a live theme patch recolours the kit block, and the tabs work", async ({ page }) => {
  const { frame, errors } = await openFrame(page, "dark");
  await page.evaluate(() => {
    const f = document.getElementById("f") as HTMLIFrameElement;
    f.contentWindow?.postMessage({ __cc: true, kind: "theme", mode: "dark", vars: { "--cc-card": "rgb(1, 2, 3)", "--cc-primary": "rgb(120, 60, 200)" } }, "*");
  });
  await expect.poll(async () => (await paint(frame)).statBg).toBe("rgb(1, 2, 3)");
  expect((await paint(frame)).sparkColor).toBe("rgb(120, 60, 200)");
  await frame.getByRole("tab", { name: "Quotes" }).click();
  await expect(frame.locator("[data-stat-heading]")).toHaveText("Quotes");
  await frame.getByRole("button", { name: "Reload" }).click();
  await expect(frame.locator("[data-studio-stat]")).toBeVisible();
  expect(errors).toEqual([]);
});

async function openControls(page: Page, mode: ThemeMode, width = 720): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setContent(host(buildSrcDoc(frameMarkup(controlsJs, css), THEME, mode, icons, "classic", "screen"), width));
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-controls]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

/** Fill the controls and raise one toast of each kind. */
async function fillControls(frame: Frame): Promise<void> {
  await frame.getByRole("textbox", { name: "Name" }).fill("Asha");
  await frame.getByRole("textbox", { name: "Note" }).fill("Called at noon");
  await frame.getByRole("checkbox").check();
  await frame.getByRole("button", { name: "Save" }).click();
  await expect(frame.locator('[data-cc-toast="success"]')).toContainText("Visit saved");
  await frame.getByRole("button", { name: "Fail" }).click();
  await expect(frame.locator('[data-cc-toast="error"]')).toBeVisible();
}

test("the controls and a toast draw in a screen that the runtime mounts", async ({ page }) => {
  const { frame, errors } = await openControls(page, "light");
  await fillControls(frame);
  await expect(frame.getByRole("checkbox")).toBeChecked();
  await expect(frame.locator('[data-cc-toast="success"]')).toContainText("Asha");
  // Each glyph of the field and of a toast holds shapes, so its name is in the map.
  for (const name of ["Search", "CheckCircle2", "AlertCircle", "X"]) {
    const glyph = frame.locator(`svg[data-cc-glyph="${name}"]`).first();
    await expect.poll(() => glyph.evaluate((el) => el.childElementCount), { message: name }).toBeGreaterThan(0);
  }
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string }[] }).__msgs);
  expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
  expect(errors).toEqual([]);
});

async function openDetail(page: Page, mode: ThemeMode, width = 720): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setViewportSize({ width: Math.max(width, 400), height: 1000 });
  const srcDoc = buildSrcDoc(sdk + frameMarkup(detailJs, css), THEME, mode, detailIcons, "classic", "screen");
  await page.setContent(host(srcDoc, width, 940));
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-detail]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

type SdkMessage = { method?: string; event?: string; args?: unknown[]; nonce?: string };
const sdkMessages = (page: Page) => page.evaluate(() => (window as unknown as { __sdk: SdkMessage[] }).__sdk);

test("a Detail draws its rich text, and an in-app link asks the parent and does not move the frame", async ({ page }) => {
  const { frame, errors } = await openDetail(page, "light");
  const notes = frame.locator('[data-field="notes"]');
  await expect(notes.getByRole("heading", { name: "Visit notes" })).toBeVisible();
  await expect(notes.getByRole("table")).toContainText("Gasket");
  await expect(notes.locator("pre")).toContainText("head 31.0");
  // The frame loads no remote file: the remote image draws as its alt text. A `data:` image draws.
  await expect(notes.locator("img")).toHaveCount(1);
  await expect(notes.getByRole("img", { name: "dot" })).toHaveAttribute("src", /^data:image\/gif/);
  await expect(notes).toContainText("site photo");
  // A link to another site names its host, as in the app.
  await expect(notes.locator('[data-external-link="example.com"]')).toContainText("example.com");
  await expect(frame.locator('[data-field="tags"]')).toContainText("warranty");
  await expect(frame.locator('[data-field="owner"]')).toContainText("priya");
  await expect(frame.locator('[data-field="phone"] dd')).toHaveText("—");
  // The marks of the Detail come from the icon map of the screen.
  for (const name of ["ExternalLink", "SquareCheck", "Square", "Tag", "Bot"]) {
    const glyph = frame.locator(`svg[data-cc-glyph="${name}"]`).first();
    await expect.poll(() => glyph.evaluate((el) => el.childElementCount), { message: name }).toBeGreaterThan(0);
  }

  const link = notes.getByRole("link", { name: "the open quotes" });
  await expect(link).toHaveAttribute("href", "/crm?stage=quoted");
  await frame.evaluate(() => { (window as unknown as { __here: number }).__here = 1; });
  await link.click();
  await expect.poll(async () => (await sdkMessages(page)).filter((m) => m.method === "nav.open").length).toBe(1);
  // A moment for a second post, or for a navigation, to show itself.
  await page.waitForTimeout(500);
  const sent = await sdkMessages(page);
  expect(sent.filter((m) => m.method === "nav.open").map((m) => [m.args, m.nonce]))
    .toEqual([[["/crm?stage=quoted"], "nonce-1"]]);
  expect(sent.filter((m) => m.event === "left"), "the frame did not leave its document").toEqual([]);
  expect(frame.url()).toBe("about:srcdoc");
  expect(await frame.evaluate(() => (window as unknown as { __here?: number }).__here)).toBe(1);
  await expect(notes).toBeVisible();

  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string }[] }).__msgs);
  expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("captures of the Detail for the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  const dir = SHOTS as string;
  fs.mkdirSync(dir, { recursive: true });
  const shot = async (name: string) => {
    await page.waitForTimeout(300);
    await page.locator("#f").screenshot({ path: path.join(dir, `${name}.png`) });
  };
  await openDetail(page, "light");
  await shot("detail-light-720");
  await openDetail(page, "dark");
  await shot("detail-dark-720");
  await openDetail(page, "light", 390);
  await shot("detail-light-390");
  await openDetail(page, "dark", 390);
  await shot("detail-dark-390");
  for (const mode of ["light", "dark"] as const) {
    const { frame } = await openDetail(page, mode);
    await frame.evaluate(() => {
      document.documentElement.style.setProperty("--ui-scale", "0.875");
      document.documentElement.style.setProperty("--cc-primary", "hsl(268 70% 55%)");
    });
    await frame.getByRole("link", { name: "the open quotes" }).focus();
    await shot(`detail-compact-violet-${mode}-720`);
  }
});

test("captures for the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  const dir = SHOTS as string;
  fs.mkdirSync(dir, { recursive: true });
  const shot = async (name: string) => {
    await page.waitForTimeout(300);
    await page.locator("#f").screenshot({ path: path.join(dir, `${name}.png`) });
  };
  const setRoot = (frame: Frame, prop: string, value: string) =>
    frame.evaluate(([p, v]) => document.documentElement.style.setProperty(p, v), [prop, value]);

  let { frame } = await openFrame(page, "dark");
  await shot("dark-720");
  ({ frame } = await openFrame(page, "light"));
  await shot("light-720");
  ({ frame } = await openFrame(page, "dark"));
  await setRoot(frame, "--ui-scale", "0.875");
  await shot("compact-dark-720");
  ({ frame } = await openFrame(page, "light"));
  await setRoot(frame, "--cc-primary", "hsl(268 70% 50%)");
  await shot("accent-violet-light-720");
  ({ frame } = await openFrame(page, "dark", 390));
  await shot("mobile-dark-390");
  ({ frame } = await openFrame(page, "light", 390));
  await frame.getByRole("button", { name: "Reload" }).focus();
  await shot("mobile-light-390-focus");
  await frame.getByRole("button", { name: "Reload" }).click();
  await shot("loading-light-390");
  for (const [name, mode, width] of [
    ["controls-light-720", "light", 720], ["controls-dark-720", "dark", 720],
    ["controls-light-390", "light", 390], ["controls-dark-390", "dark", 390],
  ] as const) {
    ({ frame } = await openControls(page, mode, width));
    await fillControls(frame);
    await shot(name);
  }
  ({ frame } = await openControls(page, "dark"));
  await shot("controls-empty-dark-720");
  ({ frame } = await openControls(page, "light"));
  await setRoot(frame, "--ui-scale", "0.875");
  await setRoot(frame, "--cc-primary", "hsl(268 70% 50%)");
  await fillControls(frame);
  await frame.getByRole("textbox", { name: "Name" }).focus();
  await shot("controls-compact-violet-light-720");
});

async function openForm(page: Page, mode: ThemeMode, width = 720, bundle = formJs): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setViewportSize({ width: Math.max(width, 400), height: 900 });
  const srcDoc = buildSrcDoc(sdk + frameMarkup(bundle, css), THEME, mode, formIcons, "classic", "screen");
  await page.setContent(host(srcDoc, width, 840));
  await expect(page.locator("#f")).toHaveAttribute("sandbox", "allow-scripts");
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-form]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

/** `WAITING_SENTENCE` of `lib/studio/doorWords.ts`: the line of a save that waits for the card. */
const WAITING = "This change waits for an approval, so it is not saved yet.";
/** `DECLINED_SENTENCE` of `components/studio/screenAskModel.ts`. */
const DECLINED = "The member declined this change.";
/** `READ_ONLY_SENTENCE` of `lib/studio/realDoor.ts`: a viewer of an install. */
const READ_ONLY = "You can read this app. Only its owner can change it.";
/** `STUDIO_CODE_ERRORS.timeout`: the end of the 300 s wait, or of the call. */
const TIMEOUT = "The call ran too long, so make it do less work and run it again.";

type SdkCall = { id: string; method?: string; args?: unknown[] };

/** Each `door.run` that the screen SDK posted to the page. */
async function runs(page: Page): Promise<SdkCall[]> {
  const all = await page.evaluate(() => (window as unknown as { __sdk: SdkCall[] }).__sdk);
  return all.filter((m) => m.method === "door.run");
}

/** The page answers the last `door.run`, as the parent does after the card. */
async function answer(page: Page, part: Record<string, unknown>): Promise<void> {
  const last = (await runs(page)).at(-1);
  if (!last) throw new Error("no door.run to answer");
  await page.evaluate(([id, p]) => (window as unknown as { __reply: (i: string, x: unknown) => void }).__reply(id, p), [last.id, part] as const);
}

/** A refusal, as `bridgeErrorReply` of `ccBridge.ts` sends it. */
const refusal = (code: string, error: string, reason?: string) => ({ error, code, ...(reason ? { reason } : {}) });

test("a Form checks its fields in the frame, and a submit waits for the card of the member", async ({ page }) => {
  const { frame, errors } = await openForm(page, "light");
  // A relation is read-only: the name of each link as text, with no input and no button.
  for (const [key, words] of [["customer", "Acme Plant"], ["sites", "North yard, Block C"], ["account", "—"]]) {
    const row = frame.locator(`[data-field="${key}"]`);
    await expect(row.locator("[data-read-only]")).toHaveText(words);
    await expect(row.locator("input, textarea, button")).toHaveCount(0);
  }
  await expect(frame.locator("[data-form]")).not.toContainText("rec-");
  // A bad field shows its sentence, and the focus moves to it.
  const title = frame.getByRole("textbox", { name: /^Title/ });
  const email = frame.getByRole("textbox", { name: "Contact email" });
  const save = frame.getByRole("button", { name: "Save" });
  await title.fill("");
  await email.fill("not-an-email");
  // Leave the box first. Its blur sentence moves the button down, so a press with the focus
  // still in the box can miss. The app form does the same.
  await email.blur();
  await expect(frame.locator('[data-field="email"] [role="alert"]')).toBeVisible();
  // The press itself runs the check: it moves the focus to the first bad control.
  await save.click();
  await expect(frame.locator('[data-field="title"] [role="alert"]')).toContainText("required");
  await expect(frame.locator('[data-field="email"] [role="alert"]')).toBeVisible();
  await expect(title).toBeFocused();
  await expect(title).toHaveAttribute("aria-invalid", "true");
  // A form that fails its check sends nothing.
  expect(await runs(page)).toEqual([]);
  // The select of the app opens in the frame, with its arrow glyph from the map of the bridge.
  const glyph = frame.locator('[data-field="stage"] svg[data-cc-glyph="ChevronsUpDown"]');
  await expect.poll(() => glyph.evaluate((el) => el.childElementCount)).toBeGreaterThan(0);
  await frame.getByRole("button", { name: /Stage/ }).click();
  await frame.getByRole("option", { name: "Won" }).click();
  await expect(frame.locator('[data-field="stage"] button')).toContainText("Won");

  // Enter in a box submits. A good form posts ONE door.run, and waits for the card.
  await email.fill("asha@example.com");
  await title.fill("Pump service, Block C");
  await title.press("Enter");
  await expect.poll(async () => (await runs(page)).length).toBe(1);
  const status = frame.locator('[data-form] [role="status"]').filter({ hasText: WAITING });
  await expect(status).toBeVisible();
  await expect(save).toBeDisabled();
  // Each field is locked while it waits: the boxes, the select, the tick and the text area. The
  // answer writes back the drafts of the press, so an edit now would be lost or not saved.
  const notes = frame.getByRole("textbox", { name: "Notes" });
  const urgent = frame.getByRole("checkbox", { name: "Urgent" });
  const stage = frame.getByRole("button", { name: /Stage/ });
  for (const control of [title, email, notes, urgent, stage]) await expect(control).toBeDisabled();
  await expect(frame.locator("fieldset[data-fields-lock]")).toHaveAttribute("aria-busy", "true");
  // A member who types, ticks or opens the select in this time changes nothing.
  await notes.click({ force: true });
  await page.keyboard.type("typed while it waits");
  await urgent.click({ force: true });
  await stage.click({ force: true });
  await expect(notes).toHaveValue("");
  await expect(urgent).not.toBeChecked();
  await expect(frame.getByRole("option", { name: "Quoted" })).toHaveCount(0);
  await expect(stage).toContainText("Won");
  // The record carries the stored links as they came, and no key for a relation with no link.
  const [action, args] = (await runs(page))[0].args as [string, { data: Record<string, unknown> }];
  expect(action).toBe("object:visit.create");
  expect(args.data).toMatchObject({
    title: "Pump service, Block C", email: "asha@example.com", stage: "Won",
    customer: { id: "rec-acme" }, sites: [{ id: "rec-north" }, { id: "rec-block" }],
  });
  expect(args.data).not.toHaveProperty("account");
  // A second Enter and a press while it waits send nothing, and they clear nothing.
  await title.press("Enter");
  await save.click({ force: true });
  await page.waitForTimeout(400);
  expect(await runs(page)).toHaveLength(1);
  await expect(status).toBeVisible();
  await expect(save).toBeDisabled();
  await expect(frame.getByRole("alert")).toHaveCount(0);

  // The member declines on the card. The form says so and keeps the values.
  await answer(page, refusal("door_refused", "The door refused the call.", DECLINED));
  await expect(frame.getByRole("alert")).toHaveText(DECLINED);
  await expect(status).toHaveCount(0);
  await expect(save).toBeEnabled();
  await expect(title).toHaveValue("Pump service, Block C");
  await expect(notes).toHaveValue("");
  for (const control of [title, email, notes, urgent, stage]) await expect(control).toBeEnabled();
  await expect(frame.locator("fieldset[data-fields-lock]")).not.toHaveAttribute("aria-busy", /.*/);

  // The button sends again: one more door.run. The 300 s end gives the timeout sentence.
  await save.click();
  await expect.poll(async () => (await runs(page)).length).toBe(2);
  await expect(status).toBeVisible();
  await answer(page, refusal("timeout", TIMEOUT));
  await expect(frame.getByRole("alert")).toHaveText(TIMEOUT);

  // A viewer of an install gets the sentence of the door.
  await title.press("Enter");
  await expect.poll(async () => (await runs(page)).length).toBe(3);
  await answer(page, refusal("door_refused", "The door refused the call.", READ_ONLY));
  await expect(frame.getByRole("alert")).toHaveText(READ_ONLY);
  await expect(frame.getByText("Saved", { exact: true })).toHaveCount(0);

  // After Approve the spend ran, and only then the member reads "Saved".
  await title.press("Enter");
  await expect.poll(async () => (await runs(page)).length).toBe(4);
  await answer(page, { result: { ok: true, data: { record: { id: "v1" } } } });
  await expect(frame.getByText("Saved", { exact: true })).toBeVisible();
  await expect(frame.getByRole("alert")).toHaveCount(0);
  await expect(status).toHaveCount(0);
  expect(await runs(page)).toHaveLength(4);
  expect(frame.url()).toBe("about:srcdoc");
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string }[] }).__msgs);
  expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("a Form that gets a new initial shows the links that its save sends", async ({ page }) => {
  const { frame, errors } = await openForm(page, "light", 720, swapJs);
  const customer = frame.locator('[data-field="customer"] [data-read-only]');
  const sites = frame.locator('[data-field="sites"] [data-read-only]');
  await expect(customer).toHaveText("Acme Plant");
  await expect(sites).toHaveText("North yard");
  // The screen opens another record. The form keeps the drafts of the first one.
  await frame.locator("[data-swap]").click();
  await expect(frame.getByRole("textbox", { name: /^Title/ })).toHaveValue("Pump service");
  // The read-only relations still name the links of the draft, not the stored links of the new
  // record. Before this fix they read "North yard" and "Block C", and the save sent the others.
  await expect(customer).toHaveText("Acme Plant");
  await expect(sites).toHaveText("North yard");
  await frame.getByRole("button", { name: "Save" }).click();
  await expect.poll(async () => (await runs(page)).length).toBe(1);
  const [, args] = (await runs(page))[0].args as [string, { id: string; data: Record<string, unknown> }];
  expect(args.id).toBe("v1");
  expect(args.data).toMatchObject({ customer: { id: "rec-acme" }, sites: [{ id: "rec-north" }] });
  await answer(page, { result: { ok: true, data: { record: { id: "v1" } } } });
  await expect(frame.getByText("Saved", { exact: true })).toBeVisible();
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string }[] }).__msgs);
  expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("captures of the Form for the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  // 18 captures from 9 frames do not fit in the default limit of one case.
  test.setTimeout(240_000);
  const dir = SHOTS as string;
  fs.mkdirSync(dir, { recursive: true });
  const shot = async (name: string) => {
    await page.waitForTimeout(300);
    await page.locator("#f").screenshot({ path: path.join(dir, `${name}.png`) });
  };
  const bad = async (frame: Frame) => {
    await frame.getByRole("textbox", { name: /^Title/ }).fill("");
    await frame.getByRole("textbox", { name: "Contact email" }).fill("not-an-email");
    await frame.getByRole("textbox", { name: "Contact email" }).blur();
    await frame.getByRole("button", { name: "Save" }).click();
    await expect(frame.getByRole("textbox", { name: /^Title/ })).toBeFocused();
  };
  const waiting = async (frame: Frame) => {
    const before = (await runs(page)).length;
    await frame.getByRole("button", { name: "Save" }).click();
    await expect.poll(async () => (await runs(page)).length).toBe(before + 1);
    await expect(frame.getByText(WAITING)).toBeVisible();
  };
  const declined = async () => {
    await answer(page, refusal("door_refused", "The door refused the call.", DECLINED));
  };
  for (const mode of ["light", "dark"] as const) {
    for (const width of [720, 390]) {
      let { frame } = await openForm(page, mode, width);
      await shot(`form-${mode}-${width}`);
      await bad(frame);
      await shot(`form-bad-${mode}-${width}`);
      ({ frame } = await openForm(page, mode, width));
      await waiting(frame);
      await shot(`form-waiting-${mode}-${width}`);
      await declined();
      await expect(frame.getByRole("alert")).toHaveText(DECLINED);
      await shot(`form-declined-${mode}-${width}`);
    }
    const { frame } = await openForm(page, mode);
    await frame.evaluate(() => {
      document.documentElement.style.setProperty("--ui-scale", "0.875");
      document.documentElement.style.setProperty("--cc-primary", "hsl(268 70% 55%)");
    });
    await frame.getByRole("button", { name: /Stage/ }).click();
    await shot(`form-compact-violet-select-${mode}-720`);
  }
});

async function openGrid(page: Page, mode: ThemeMode, width = 720): Promise<{ frame: Frame; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.setViewportSize({ width: Math.max(width, 400), height: 1500 });
  const srcDoc = buildSrcDoc(sdk + frameMarkup(gridJs, css), THEME, mode, gridIcons, "classic", "screen");
  await page.setContent(host(srcDoc, width, 1440));
  await expect(page.locator("#f")).toHaveAttribute("sandbox", "allow-scripts");
  const frame = page.frames().find((f) => f !== page.mainFrame());
  if (!frame) throw new Error("the frame did not load");
  await expect(frame.locator("[data-screen]")).toBeVisible({ timeout: 10_000 });
  return { frame, errors };
}

/** Each write control of the app Table and Board. None may be in the frame. */
async function expectNoWriteControl(frame: Frame): Promise<void> {
  for (const mark of ["[data-cell-edit]", "[data-edit-mark]", "[data-row-action]", "[data-row-end]", "[data-row-select]",
    "[data-bulk-bar]", "[data-bulk-slot]", 'input[type="checkbox"]', "select", "textarea", '[draggable="true"]', '[role="menu"]',
    '[role="dialog"]']) {
    await expect(frame.locator(mark), mark).toHaveCount(0);
  }
  await expect(frame.getByRole("button", { name: /another lane|Mark done|Peek|Mark all done|^Edit / })).toHaveCount(0);
  // A table holds no button at all. Its header sorts, and its one box filters.
  await expect(frame.locator("[data-table] button, [data-wide] button")).toHaveCount(0);
  await expect(frame.locator("[data-screen] input")).toHaveCount(1);
}

const pageWidth = (frame: Frame) =>
  frame.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);

test("a Table and a Board only show rows in the frame, whatever the props say", async ({ page }) => {
  const { frame, errors } = await openGrid(page, "light");
  const table = frame.locator("[data-table]");
  await expect(table.locator("tbody tr")).toHaveCount(4);
  await expect(table).toContainText("Service the compressor");
  const planned = frame.locator('[data-board] [data-lane-id="opt:Planned"]');
  await expect(planned.locator("[data-card-id]")).toHaveCount(2);
  await expectNoWriteControl(frame);
  // The title mark of the grid comes from the icon map of the screen.
  const mark = table.locator('svg[data-cc-glyph="table-2"]');
  await expect.poll(() => mark.evaluate((el) => el.childElementCount)).toBeGreaterThan(0);

  // A click, a double click and Enter on a cell open no editor.
  const cell = table.locator("tbody tr").first().locator("td").nth(1);
  await cell.click();
  await cell.dblclick();
  await page.keyboard.press("Enter");
  // The keys that move a card in the app. The card stays, and nothing speaks.
  const card = frame.locator('[data-board] [data-card-id="v1"] [role="button"]');
  await card.focus();
  for (const key of [" ", "ArrowRight", " ", "Enter", "Escape"]) await page.keyboard.press(key);
  // A drag, a drop on another lane and a right click do nothing.
  const closed = frame.locator('[data-board] [data-lane-id="opt:Closed"]');
  await card.dragTo(closed);
  const data = await frame.evaluateHandle(() => {
    const t = new DataTransfer();
    t.setData("text/plain", "v1");
    return t;
  });
  await card.dispatchEvent("dragstart", { dataTransfer: data });
  await closed.dispatchEvent("dragover", { dataTransfer: data });
  await closed.dispatchEvent("drop", { dataTransfer: data });
  await card.click({ button: "right" });
  await expect(planned.locator("[data-card-id]")).toHaveCount(2);
  await expect(closed.locator("[data-card-id]")).toHaveCount(1);
  await expect(frame.locator('[data-board] [aria-live="polite"]')).toHaveText("");
  await expectNoWriteControl(frame);

  // The reads of a table work: a header sorts, and the box filters.
  await table.getByRole("columnheader", { name: /^Title/ }).click();
  await expect(table.locator("tbody tr").first()).toContainText("Install the press");
  await expect(table.locator("tbody tr").last()).toContainText("Survey the new bay");
  await table.getByRole("textbox", { name: "Filter rows" }).fill("compressor");
  await expect(table.locator("tbody tr")).toHaveCount(1);

  await page.waitForTimeout(500);
  expect(await runs(page), "a block posted a door.run").toEqual([]);
  // The control: the page does see a door.run that the screen makes itself.
  await frame.locator("[data-control]").click();
  await expect.poll(async () => (await runs(page)).length).toBe(1);
  expect(frame.url()).toBe("about:srcdoc");
  const msgs = await page.evaluate(() => (window as unknown as { __msgs: { kind: string }[] }).__msgs);
  expect(msgs.filter((m) => m.kind.startsWith("kit-")), "an error inside the frame").toEqual([]);
  expect(errors).toEqual([]);
});

test("at 390 px the grid stacks or scrolls, and the page does not", async ({ page }) => {
  const { frame, errors } = await openGrid(page, "light", 390);
  await expectNoWriteControl(frame);
  // Six columns do not fit, so the rows stack, as in the app.
  await expect(frame.locator("[data-table] [data-grid-layout]")).toHaveAttribute("data-grid-layout", "stacked");
  await expect(frame.locator("[data-table] [data-grid-row]")).toHaveCount(4);
  // Two columns stay a table. Its box scrolls sideways, and it says so.
  const wide = frame.locator("[data-wide]");
  await expect(wide.locator("[data-grid-layout]")).toHaveAttribute("data-grid-layout", "table");
  const more = wide.locator("[data-grid-more]");
  await expect(more).toContainText("More columns to the right");
  const arrow = more.locator('svg[data-cc-glyph="arrow-right"]');
  await expect.poll(() => arrow.evaluate((el) => el.childElementCount)).toBeGreaterThan(0);
  const box = wide.locator("table").locator("xpath=..");
  const sizes = await box.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth, x: getComputedStyle(el).overflowX }));
  expect(sizes.x).toBe("auto");
  expect(sizes.scroll).toBeGreaterThan(sizes.client);
  await box.evaluate((el) => { el.scrollLeft = el.scrollWidth; });
  await expect(more).toHaveCount(0);
  await expect(wide.getByRole("cell", { name: /^PRS_2026/ })).toBeInViewport();
  // The page itself has no sideways scroll, and one lane of the board shows.
  const [scroll, client] = await pageWidth(frame);
  expect(scroll).toBeLessThanOrEqual(client);
  await expect(frame.locator("[data-board] [data-lane-id]:visible")).toHaveCount(1);
  await frame.getByRole("tab", { name: /On site/ }).click();
  await expect(frame.locator('[data-board] [data-lane-id="opt:On site"]')).toBeVisible();
  await expectNoWriteControl(frame);
  expect(await runs(page)).toEqual([]);
  expect(errors).toEqual([]);
});

test("captures of the Table and the Board for the visual review", async ({ page }) => {
  test.skip(!SHOTS, "set KIT_FRAME_SHOTS to write the captures");
  test.setTimeout(180_000);
  const dir = SHOTS as string;
  fs.mkdirSync(dir, { recursive: true });
  const shot = async (name: string) => {
    await page.waitForTimeout(300);
    await page.locator("#f").screenshot({ path: path.join(dir, `${name}.png`) });
  };
  for (const mode of ["light", "dark"] as const) {
    for (const width of [720, 390]) {
      await openGrid(page, mode, width);
      await shot(`table-board-${mode}-${width}`);
    }
    for (const width of [720, 390]) {
      const { frame } = await openGrid(page, mode, width);
      await frame.evaluate(() => {
        document.documentElement.style.setProperty("--ui-scale", "0.875");
        document.documentElement.style.setProperty("--cc-primary", "hsl(268 70% 55%)");
      });
      await frame.locator("[data-board] [role=button]:visible").first().focus();
      await shot(`table-board-compact-violet-${mode}-${width}`);
    }
  }
  const { frame } = await openGrid(page, "light", 390);
  await frame.getByRole("textbox", { name: "Filter rows" }).fill("zzz");
  await shot("table-board-no-match-light-390");
});
