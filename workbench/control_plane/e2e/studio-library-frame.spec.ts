/**
 * The libraries of STU-LIB-2 (task 7367) in the sealed frame of a screen, in a real browser.
 *
 * One small screen for each group, in light and in dark, with the built files of the build step. Each one draws, takes
 * one act of a member where the library has one, and ends with no CSP refusal, no console error and no request that
 * left the origin. A screen reads a default import as a member writes it (`import Fuse from "fuse.js"`).
 *
 * Set `STUDIO_LIBRARY_SHOTS=<dir>` to write the captures.
 */
import fs from "node:fs";
import path from "node:path";

import { expect, test, type Frame, type Page } from "@playwright/test";

import { buildAll, centre, clean, drag, open, style } from "./studioLibraryFrame";

const SHOTS = process.env.STUDIO_LIBRARY_SHOTS;
const lines = (...l: string[]) => ({ "index.tsx": `${l.join("\n")}\n` });

const TEXT = lines(
  'import { useRef, useState } from "react";',
  'import ReactMarkdown from "react-markdown";',
  'import remarkGfm from "remark-gfm";',
  'import Fuse from "fuse.js";',
  'import { create } from "zustand";',
  'import { motion, AnimatePresence } from "motion/react";',
  'import { Command } from "cmdk";',
  'import useEmblaCarousel from "embla-carousel-react";',
  'import { useVirtualizer } from "@tanstack/react-virtual";',
  "",
  "const useCount = create((set) => ({ n: 0, add: () => set((s) => ({ n: s.n + 1 })) }));",
  'const found = new Fuse(["Bengaluru", "Chennai", "Hyderabad"]).search("chenai")[0]?.item;',
  "",
  "export default function Text() {",
  "  const { n, add } = useCount();",
  "  const [at, setAt] = useState(0);",
  "  const [ref, api] = useEmblaCarousel();",
  "  const list = useRef(null);",
  "  const rows = useVirtualizer({ count: 1000, getScrollElement: () => list.current, estimateSize: () => 20 });",
  "  return (",
  '    <div className="flex flex-col gap-3 p-3 text-xs text-foreground">',
  '      <div data-md=""><ReactMarkdown remarkPlugins={[remarkGfm]}>{"**Plan**\\n\\n| a | b |\\n|---|---|\\n| 1 | 2 |"}</ReactMarkdown></div>',
  "      <p data-found={found}>{found}</p>",
  '      <button data-add="" onClick={add} className="self-start rounded bg-primary px-2 py-1 text-primary-foreground">Added {n}</button>',
  "      <AnimatePresence>",
  '        {n > 0 && <motion.div data-moved="" initial={{ opacity: 0, x: -40 }} animate={{ opacity: 1, x: 0 }} className="rounded bg-success p-2 text-success-foreground">Moved in</motion.div>}',
  "      </AnimatePresence>",
  '      <Command label="Actions" className="rounded border border-border bg-card p-2">',
  '        <Command.Input placeholder="Find an action" className="w-full bg-transparent" />',
  '        <Command.List><Command.Item data-item="">Send invoice</Command.Item><Command.Item data-item="">Close job</Command.Item></Command.List>',
  "      </Command>",
  '      <div className="overflow-hidden" ref={ref}><div className="flex">',
  '        {[1, 2, 3].map((i) => <div key={i} data-slide={i} className="min-w-0 shrink-0 grow-0 basis-full rounded bg-secondary p-4">Slide {i}</div>)}',
  "      </div></div>",
  '      <button data-next="" className="self-start underline" onClick={() => { api.scrollNext(); setTimeout(() => setAt(api.selectedScrollSnap()), 50); }}>Next slide {at}</button>',
  '      <div ref={list} className="h-24 overflow-auto rounded border border-border">',
  '        <div className="relative w-full" style={{ height: rows.getTotalSize() }}>',
  '          {rows.getVirtualItems().map((r) => <div key={r.key} data-row="" className="absolute left-0 w-full px-2" style={{ transform: `translateY(${r.start}px)` }}>Row {r.index}</div>)}',
  "        </div>",
  "      </div>",
  "    </div>",
  "  );",
  "}",
);

const CALENDAR = lines(
  'import { useState } from "react";',
  'import FullCalendar from "@fullcalendar/react";',
  'import dayGridPlugin from "@fullcalendar/daygrid";',
  'import timeGridPlugin from "@fullcalendar/timegrid";',
  'import listPlugin from "@fullcalendar/list";',
  'import interactionPlugin from "@fullcalendar/interaction";',
  'import { DayPicker } from "react-day-picker";',
  "",
  "export default function Calendars() {",
  '  const [clicked, setClicked] = useState("");',
  "  const [day, setDay] = useState();",
  "  return (",
  '    <div className="flex flex-col gap-3 p-3 text-xs text-foreground">',
  "      <FullCalendar plugins={[dayGridPlugin, timeGridPlugin, listPlugin, interactionPlugin]}",
  '        initialView="dayGridMonth" initialDate="2026-12-14" height={360}',
  '        headerToolbar={{ left: "prev,next", center: "title", right: "dayGridMonth,timeGridWeek,listWeek" }}',
  '        events={[{ title: "Install visit", start: "2026-12-15T10:00:00", end: "2026-12-15T12:00:00" }]}',
  "        dateClick={(i) => setClicked(i.dateStr)} />",
  "      <p data-clicked={clicked}>Clicked {clicked}</p>",
  '      <DayPicker mode="single" selected={day} onSelect={setDay} defaultMonth={new Date(2026, 11, 1)} />',
  '      <p data-picked={day ? day.getDate() : ""}>Picked</p>',
  "    </div>",
  "  );",
  "}",
);

const LAYOUT = lines(
  'import { ReactGridLayout, useContainerWidth } from "react-grid-layout";',
  'import { Group, Panel, Separator } from "react-resizable-panels";',
  "",
  'const tile = "rounded border border-border bg-card p-2";',
  "export default function Layout() {",
  "  const { width, containerRef, mounted } = useContainerWidth();",
  "  return (",
  '    <div className="flex flex-col gap-3 p-3 text-xs text-foreground">',
  "      <div ref={containerRef}>",
  "        {mounted && (",
  "          <ReactGridLayout width={width} gridConfig={{ cols: 6, rowHeight: 60 }}",
  '            layout={[{ i: "a", x: 0, y: 0, w: 2, h: 1 }, { i: "b", x: 2, y: 0, w: 2, h: 1 }]}>',
  '            <div key="a" data-tile="a" className={tile}>Sales</div>',
  '            <div key="b" data-tile="b" className={tile}>Jobs</div>',
  "          </ReactGridLayout>",
  "        )}",
  "      </div>",
  '      <div className="h-32 rounded border border-border">',
  '        <Group orientation="horizontal">',
  '          <Panel defaultSize="50%"><div data-left="" className="h-full bg-secondary p-2">Left</div></Panel>',
  '          <Separator data-bar="" className="w-2 bg-primary" />',
  '          <Panel><div className="h-full p-2">Right</div></Panel>',
  "        </Group>",
  "      </div>",
  "    </div>",
  "  );",
  "}",
);

const DRAW = lines(
  'import { useEffect, useRef, useState } from "react";',
  'import * as echarts from "echarts";',
  'import Konva from "konva";',
  'import { Stage, Layer, Rect } from "react-konva";',
  'import QRCode from "qrcode";',
  'import JsBarcode from "jsbarcode";',
  'import SignaturePad from "signature_pad";',
  "",
  "const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();",
  "",
  "export default function Draw() {",
  "  const chart = useRef(null); const shape = useRef(null); const bars = useRef(null); const pad = useRef(null);",
  '  const [qr, setQr] = useState(""); const [signed, setSigned] = useState("no");',
  "  useEffect(() => {",
  '    const primary = token("--primary"); const ink = token("--foreground");',
  '    const c = echarts.init(chart.current, null, { renderer: "svg" });',
  '    c.setOption({ animation: false, color: [primary], xAxis: { type: "category", data: ["Jan", "Feb"], axisLabel: { color: ink } },',
  '      yAxis: { axisLabel: { color: ink } }, series: [{ type: "bar", data: [3, 5] }] });',
  "    const stage = new Konva.Stage({ container: shape.current, width: 120, height: 60 });",
  "    const layer = new Konva.Layer(); stage.add(layer);",
  '    layer.add(new Konva.Circle({ x: 30, y: 30, radius: 24, fill: token("--success") }));',
  '    QRCode.toDataURL("https://example.invalid/job/42").then(setQr);',
  '    JsBarcode(bars.current, "JOB-0042", { height: 40, lineColor: ink, background: "transparent" });',
  '    pad.current.width = pad.current.offsetWidth;',
'    const s = new SignaturePad(pad.current, { penColor: ink });',
  '    s.addEventListener("endStroke", () => setSigned("yes"));',
  "    return () => { c.dispose(); stage.destroy(); s.off(); };",
  "  }, []);",
  "  return (",
  '    <div className="flex flex-col gap-3 p-3 text-xs text-foreground">',
  '      <div ref={chart} data-chart="" className="h-40 w-full" />',
  '      <div className="flex gap-3">',
  "        <div ref={shape} data-konva=\"\" />",
  '        <Stage width={120} height={60}><Layer><Rect x={10} y={10} width={80} height={40} fill={token("--primary")} /></Layer></Stage>',
  "      </div>",
  '      <div className="flex items-center gap-3">{qr && <img data-qr="" alt="QR code" src={qr} className="h-24 w-24" />}<svg ref={bars} data-bars="" /></div>',
  '      <canvas ref={pad} data-pad="" width={300} height={80} className="rounded border border-border" />',
  "      <p data-signed={signed}>Signed: {signed}</p>",
  "    </div>",
  "  );",
  "}",
);

const THREE = lines(
  'import { useState } from "react";',
  'import { Canvas } from "@react-three/fiber";',
  'import { Box, OrbitControls } from "@react-three/drei";',
  "export default function Scene() {",
  "  const [made, setMade] = useState(false);",
  "  return (",
  '    <div className="h-64 p-3" data-made={String(made)}>',
  "      <Canvas onCreated={() => setMade(true)}><ambientLight /><Box><meshStandardMaterial /></Box><OrbitControls /></Canvas>",
  "    </div>",
  "  );",
  "}",
);

// The libraries of STU-CF-R1. Each vendor file registers in a new way, so the older ones draw here too.
const OLDER = lines(
  'import { BarChart, Bar, XAxis } from "recharts";',
  'import { useForm } from "react-hook-form";',
  'import { useTable, tableFeatures } from "@tanstack/react-table";',
  'import { evaluate } from "mathjs";',
  'import Papa from "papaparse";',
  'import { z } from "zod";',
  'import { format } from "date-fns";',
  "",
  "export default function Older() {",
  "  const { register, watch } = useForm();",
  '  const table = typeof useTable === "function" && typeof tableFeatures === "function";',
  "  return (",
  '    <div className="flex flex-col gap-2 p-3 text-xs text-foreground">',
  '      <BarChart width={300} height={120} data={[{ m: "Jan", v: 3 }]}><XAxis dataKey="m" /><Bar dataKey="v" isAnimationActive={false} fill="var(--primary)" /></BarChart>',
  '      <input data-in="" {...register("name")} className="rounded border border-border bg-card p-1" />',
  "      <p data-out={`${watch(\"name\") ?? \"\"}|${table}|${evaluate(\"2+3*4\")}|${Papa.parse(\"a,b\").data[0].length}|${z.string().safeParse(1).success}|${format(new Date(2026, 0, 2), \"dd\")}`}>Older</p>",
  "    </div>",
  "  );",
  "}",
);

// Task 7378. A rich text field of an app: type, format, paste, save through the door, and show the saved text.
const EDITOR = lines(
  'import { useState } from "react";',
  'import { useEditor, EditorContent } from "@tiptap/react";',
  'import StarterKit from "@tiptap/starter-kit";',
  'import { Button } from "@cc/ui/blocks";',
  "",
  "function Saved({ doc }) {",
  "  const view = useEditor({ extensions: [StarterKit], content: doc, editable: false });",
  '  return <div data-saved="" className="rounded border border-border p-2"><EditorContent editor={view} /></div>;',
  "}",
  "",
  "// Saved text that no editor wrote. Any member can write a row.",
  'const item = { type: "listItem", content: [{ type: "paragraph", content: [{ type: "text", text: "forged list" }] }] };',
  'const BAD_LIST = { type: "doc", content: [{ type: "orderedList", attrs: { start: "javascript:1" }, content: [item] }] };',
  'const link = { type: "link", attrs: { href: "javascript:window.__x=1" } };',
  'const BAD_LINK = { type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text: "bad link", marks: [link] }] }] };',
  "",
  "// The hint: a text count over a record switch, with no selector.",
  "function Count() {",
  "  const [id, setId] = useState(1);",
  '  const [text, setText] = useState("");',
  "  const read = ({ editor }) => setText(editor.getText());",
  '  const editor = useEditor({ extensions: [StarterKit], content: id === 1 ? "<p>one</p>" : "<p>second record</p>", onCreate: read, onUpdate: read }, [id]);',
  '  return <div data-switch=""><Button onClick={() => setId(2)}>Next record</Button><output data-text={text}></output><EditorContent editor={editor} /></div>;',
  "}",
  "",
  "export default function Note({ door }) {",
  '  const editor = useEditor({ extensions: [StarterKit.configure({ link: { openOnClick: false } })], content: "<p>Start</p>" });',
  "  const [doc, setDoc] = useState(null);",
  '  const [rows, setRows] = useState("");',
  '  const [refused, setRefused] = useState("");',
  "  const list = async () => {",
  '    const found = await door.read({ action: "object:note.list" });',
  "    setRows(JSON.stringify(found.map((r) => r.body)));",
  "    return found;",
  "  };",
  "  const save = async () => {",
  "    try {",
  '      await door.run("object:note.create", { data: { body: JSON.stringify(editor.getJSON()) } });',
  "    } catch (error) {",
  "      setRefused(error.message);",
  "    }",
  "    const found = await list();",
  "    setDoc(JSON.parse(found[found.length - 1].body));",
  "  };",
  "  return (",
  '    <div className="flex flex-col gap-2 p-3 text-xs text-foreground">',
  '      <div className="flex gap-2">',
  '        <Button data-bold="" onClick={() => editor.chain().focus().toggleBold().run()}>Bold</Button>',
  '        <Button data-save="" onClick={save}>Save</Button>',
  '        <Button data-forged="" onClick={() => editor.commands.setContent(BAD_LIST)}>Open forged</Button>',
  '        <Button data-good="" onClick={() => editor.commands.setContent(doc)}>Open saved</Button>',
  '        <Button data-clear="" onClick={() => { editor.commands.clearContent(); editor.commands.setContent("<p></p>"); }}>Clear</Button>',
  '        <Button data-html="" onClick={() => editor.commands.setContent("<p>From HTML</p>")}>Open HTML</Button>',
  "      </div>",
  '      <div data-edit="" className="rounded border border-border bg-card p-2"><EditorContent editor={editor} /></div>',
  "      {doc && <Saved doc={doc} />}",
  '      <output data-rows={rows} data-refused={refused}></output>',
  "      <Count />",
  '      <p data-count="">{editor ? (editor.isEmpty ? "empty" : editor.getText().length) : 0}</p>',
  '      <div data-bad=""><Saved doc={BAD_LIST} /><Saved doc={BAD_LINK} /></div>',
  "    </div>",
  "  );",
  "}",
);

// WebGL for drei. `test.use` replaces the launch options of the project, so the browser path comes too.
test.use({
  launchOptions: {
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
  },
});
test.describe.configure({ mode: "serial" });

test.beforeAll(async () => {
  test.setTimeout(400_000);
  await buildAll();
});

async function shot(page: Page, name: string): Promise<void> {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.locator("#c-flow").screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

type Act = (page: Page, frame: Frame) => Promise<void>;

const CASES: [string, Record<string, string>, Act][] = [
  [
    "editor",
    EDITOR,
    async (_page, frame) => {
      // Saved text that does not load: the editor says so, it is read-only, and it shows none of the text.
      // A record switch: the value is right with nothing typed.
      const counted = frame.locator("[data-switch]");
      await expect(counted.locator("output")).toHaveAttribute("data-text", "one");
      await counted.getByRole("button").click();
      await expect(counted.locator("output")).toHaveAttribute("data-text", "second record");
      const bad = frame.locator("[data-bad]");
      await expect(bad).toContainText("bad link");
      const stopped = bad.locator(".ProseMirror[data-cc-locked]");
      await expect(stopped).toHaveCount(1);
      await expect(stopped).toHaveAttribute("contenteditable", "false");
      expect(await stopped.evaluate((el) => getComputedStyle(el, "::before").content)).toBe(
        '"This text cannot be shown here. Nothing was changed."');
      await expect(bad.locator("ol[start='javascript:1']")).toHaveCount(0);
      await expect(bad.locator("a[href^='javascript']")).toHaveCount(0);
      const body = frame.locator("[data-edit] .ProseMirror");
      await body.click();
      await _page.keyboard.press("Control+a");
      await _page.keyboard.type("## Visit notes");
      await _page.keyboard.press("Enter");
      await _page.keyboard.type("Pump is ");
      await frame.locator("[data-bold]").click();
      // Bold gives the focus back one frame later.
      await expect(body).toBeFocused();
      await _page.keyboard.type("fixed");
      await _page.keyboard.press("Enter");
      const paste = (html: string) => body.evaluate((el, h) => {
        const data = new DataTransfer();
        data.setData("text/html", h);
        data.setData("text/plain", "plain");
        el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
      }, html);
      await paste('<p><em>Pasted</em> line<img src="x" onerror="window.__x=1"><script>window.__x=1</script></p>');
      await _page.keyboard.press("Enter");
      // A forged slice: the list start is not a number, so the guard refuses the wrapper.
      await paste(`<li data-pm-slice='0 0 ["orderedList",{"start":"javascript:1"},"listItem",null]'><p>forged</p></li>`);
      await expect(body).toContainText("forged");
      await expect(body.locator("ol[start='javascript:1']")).toHaveCount(0);
      await expect(body.locator("h2")).toHaveText("Visit notes");
      await expect(body.locator("strong")).toHaveText("fixed");
      await expect(body.locator("em")).toHaveText("Pasted");
      await expect(body.locator("img:not(.ProseMirror-separator)")).toHaveCount(0);
      // The bridge sheet gives a heading its size, and a list its marks.
      expect(await style(frame, "[data-edit] h2", "font-weight")).toBe("600");
      await frame.locator("[data-save]").click();
      const saved = frame.locator("[data-saved] .ProseMirror").filter({ hasText: "Visit notes" });
      await expect(saved.locator("h2")).toHaveText("Visit notes");
      await expect(saved.locator("strong")).toHaveText("fixed");
      await expect(saved).toHaveAttribute("contenteditable", "false");
      // The forged text in the editor itself. A save then reads nothing, so the stored row stays.
      const state = frame.locator("output[data-rows]");
      const stored = await state.getAttribute("data-rows");
      await frame.locator("[data-forged]").click();
      await expect(body).toHaveAttribute("contenteditable", "false");
      await frame.locator("[data-save]").click();
      await expect(state).toHaveAttribute("data-refused", "This text cannot be shown here. Nothing was changed.");
      await expect(state).toHaveAttribute("data-rows", stored!);
      // The render read `isEmpty` and `getText` of the locked editor, and the screen is still here.
      await expect(frame.locator("[data-count]")).toBeVisible();
      // A clear does not open it, so an autosave cannot write over the record.
      await frame.locator("[data-clear]").click();
      await expect(body).toHaveAttribute("contenteditable", "false");
      // HTML that holds something does.
      await frame.locator("[data-html]").click();
      await expect(body).toHaveAttribute("contenteditable", "true");
      await expect(body).toHaveText("From HTML");
      await frame.locator("[data-forged]").click();
      await expect(body).toHaveAttribute("contenteditable", "false");
      // A document that loads opens the editor again.
      await frame.locator("[data-good]").click();
      await expect(body).toHaveAttribute("contenteditable", "true");
      await expect(body.locator("h2")).toHaveText("Visit notes");
      expect(await frame.evaluate(() => (window as unknown as { __x?: number }).__x ?? 0)).toBe(0);
    },
  ],
  [
    "text",
    TEXT,
    async (_page, frame) => {
      await expect(frame.locator("[data-md] table td").first()).toHaveText("1");
      await expect(frame.locator("[data-found]")).toHaveAttribute("data-found", "Chennai");
      await frame.locator("[data-add]").click();
      await expect(frame.locator("[data-add]")).toHaveText("Added 1");
      await expect(frame.locator("[data-moved]")).toHaveCSS("opacity", "1");
      await frame.getByPlaceholder("Find an action").fill("close");
      await expect(frame.locator("[data-item]")).toHaveCount(1);
      await frame.locator("[data-next]").click();
      await expect(frame.locator("[data-next]")).toHaveText("Next slide 1");
      const rows = await frame.locator("[data-row]").count();
      expect(rows).toBeGreaterThan(3);
      expect(rows).toBeLessThan(40);
    },
  ],
  [
    "calendar",
    CALENDAR,
    async (_page, frame) => {
      await expect(frame.locator(".fc-event-title")).toHaveText("Install visit");
      // The bridge: the calendar reads the app tokens.
      expect(await style(frame, ".fc-button-primary", "color")).toBe(await style(frame, ".fc", "color"));
      await frame.locator('.fc-daygrid-day[data-date="2026-12-09"]').click();
      await expect(frame.locator("[data-clicked]")).toHaveAttribute("data-clicked", "2026-12-09");
      await frame.locator(".fc-timeGridWeek-button").click();
      await expect(frame.locator(".fc-timegrid")).toBeVisible();
      await frame.locator(".fc-listWeek-button").click();
      await expect(frame.locator(".fc-list-event-title")).toHaveText("Install visit");
      await frame.locator(".rdp-day_button", { hasText: /^18$/ }).click();
      await expect(frame.locator("[data-picked]")).toHaveAttribute("data-picked", "18");
    },
  ],
  [
    "layout",
    LAYOUT,
    async (page, frame) => {
      await expect(frame.locator('[data-tile="a"]')).toHaveCSS("position", "absolute");
      const x = async (s: string) => (await frame.locator(s).boundingBox())?.x ?? 0;
      const t0 = await x('[data-tile="b"]');
      const from = await centre(frame, '[data-tile="b"]');
      await drag(page, from, { x: from.x + 250, y: from.y });
      await expect.poll(() => x('[data-tile="b"]')).toBeGreaterThan(t0 + 80);
      const width = async () => (await frame.locator("[data-left]").boundingBox())?.width ?? 0;
      const w0 = await width();
      const bar = await centre(frame, "[data-bar]");
      await drag(page, bar, { x: bar.x + 120, y: bar.y });
      await expect.poll(width).toBeGreaterThan(w0 + 60);
    },
  ],
  [
    "draw",
    DRAW,
    async (page, frame) => {
      await expect(frame.locator("[data-chart] svg path").first()).toBeAttached();
      await expect(frame.locator("[data-konva] canvas")).toHaveCount(1);
      await expect(frame.locator("canvas")).toHaveCount(3);
      await expect(frame.locator("[data-qr]")).toHaveAttribute("src", /^data:image\/png/);
      await expect(frame.locator("[data-bars] rect").first()).toBeAttached();
      const at = await centre(frame, "[data-pad]");
      await drag(page, { x: at.x - 60, y: at.y }, { x: at.x + 60, y: at.y + 10 });
      await expect(frame.locator("[data-signed]")).toHaveAttribute("data-signed", "yes");
    },
  ],
  [
    "older",
    OLDER,
    async (_page, frame) => {
      await expect(frame.locator(".recharts-bar-rectangle").first()).toBeAttached();
      await frame.locator("[data-in]").fill("Ravi");
      await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", "Ravi|true|14|2|false|02");
    },
  ],
  ["three", THREE, async (_page, frame) => expect(frame.locator("[data-made]")).toHaveAttribute("data-made", "true")],
];

for (const [name, screen, act] of CASES) {
  for (const mode of ["light", "dark"] as const) {
    test(`${name} works in the sealed frame (${mode})`, async ({ page }) => {
      test.setTimeout(180_000);
      // Task 7378: the editor screen saves, so it gets the test door with one object.
      const objects = name === "editor" ? { note: [{ key: "body", type: "longText", label: "Body" }] } : undefined;
      const { run, frame } = await open(page, screen, mode, objects);
      await expect(frame.locator("#c-none, body > *").first()).toBeAttached({ timeout: 60_000 });
      await page.locator("#c-flow iframe").scrollIntoViewIfNeeded();
      await act(page, frame);
      await shot(page, `${name}-${mode}`);
      await clean(page, frame, run);
    });
  }
}
