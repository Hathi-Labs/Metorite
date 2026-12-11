/**
 * Task 6001 fence: the app in the Studio IDE always runs, and its test data works.
 *
 * Mutation 1: let `makeTestDoor().run` refuse a create. "creates, updates and deletes" turns red.
 * Mutation 2: let `run` of an outside action return `{ ok: true }`. "refuses each act that reaches the outside" turns red.
 * Mutation 3: call `fetch` or a browser store in `makeTestDoor`. "sends nothing" and "keeps the rows in the closure" turn red.
 * Mutation 4: drop `reset`. "puts the sample rows back" turns red.
 * Mutation 5: return "running" for a dead or blank frame. "never says Running" turns red.
 * Mutation 6: keep the asks limit for a test door. "takes more than five writes" turns red.
 * Mutation 7: give the automatic check the test door. "the automatic check keeps the refusing door" turns red.
 * Mutation 8: build a new door at each save. "keeps the rows over a save" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { afterEach, describe, expect, it, vi } from "vitest";

import { screenDispatcher } from "@/app/build/apps/lib/ccBridge";
import { runTestAsk } from "@/components/studio/screenAskModel";

import type { FieldSpec } from "./fieldCheck";
import {
  APP_PAGE, NO_FRAME, RUNNING_WORD, EMPTY_AFTER_MS, EMPTY_LINE, STOPPED_COMPILE, STOPPED_DEAD, STOPPED_FILES, STOPPED_WORD, UPDATING_WORD,
  blankLate, hasTests, ideScreens, runState, stagePages, withFact,
} from "./ideShell";
import { viewBlank } from "./viewWalk";
import { somethingDrawn } from "./drawnFact";
import { OUTSIDE_REFUSAL, TEST_LINE, isTestDoor, makeRefusingDoor, makeTestDoor } from "./sampleRows";
import { testDoorKey } from "./useTestDoor";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

afterEach(() => { vi.restoreAllMocks(); });

const FEED: FieldSpec[] = [
  { key: "title", type: "text", required: true },
  { key: "fed", type: "checkbox" },
];
const CODE_FILE = { "screens/Cats.tsx": "export default function Cats() { return null; }" };

describe("the state of the app", () => {
  const ok = { stage: "run" as const, compile: "ok" as const, frame: { loaded: true, painted: true, dead: false }, onScreen: true };

  it("says Running for a frame that loaded and painted", () => {
    expect(runState(ok)).toEqual({ kind: "running", label: RUNNING_WORD, reason: null, note: null });
    expect(RUNNING_WORD).toBe("Running");
  });

  it("says Updating while a save compiles, and while the files load", () => {
    expect(runState({ ...ok, compile: "compiling" })).toMatchObject({ kind: "updating", label: UPDATING_WORD });
    expect(runState({ ...ok, stage: "loading" })).toMatchObject({ kind: "updating" });
    expect(runState({ ...ok, frame: NO_FRAME })).toMatchObject({ kind: "updating" });
    expect(UPDATING_WORD).toBe("Updating…");
  });

  it("says Stopped with one plain sentence when the compile fails", () => {
    const s = runState({ ...ok, compile: "failed" });
    expect(s).toEqual({ kind: "stopped", label: STOPPED_WORD, reason: STOPPED_COMPILE, note: null });
    for (const w of [STOPPED_COMPILE, STOPPED_DEAD, STOPPED_FILES]) expect(w.split(".").filter(Boolean)).toHaveLength(1);
  });

  it("never says Running when the frame is dead or the files failed", () => {
    expect(runState({ ...ok, frame: { loaded: true, painted: true, dead: true } })).toMatchObject({ kind: "stopped", reason: STOPPED_DEAD });
    expect(runState({ ...ok, stage: "failed" })).toMatchObject({ kind: "stopped", reason: STOPPED_FILES });
  });

  it("keeps Running for a blank frame, and adds the quiet line only after six seconds", () => {
    const blank = { loaded: true, painted: false, dead: false };
    expect(runState({ ...ok, frame: blank })).toMatchObject({ kind: "running", reason: null, note: null });
    expect(runState({ ...ok, frame: blank, blankLate: true })).toMatchObject({ kind: "running", reason: null, note: EMPTY_LINE });
    expect(EMPTY_LINE).toBe("The screen is empty. Ask Mira to look at it.");
    expect(blankLate(false, 1000, 1000 + EMPTY_AFTER_MS - 1)).toBe(false);
    expect(blankLate(false, 1000, 1000 + EMPTY_AFTER_MS)).toBe(true);
    expect(blankLate(true, 1000, 99_000)).toBe(false);
    expect(blankLate(null, null, 99_000)).toBe(false);
  });

  it("a skeleton that turns into text after 3 seconds never shows the line, and the line goes at once with a later paint", () => {
    let f = withFact(NO_FRAME, { kind: "painted", painted: false }, 10_000);
    expect(f).toMatchObject({ painted: false, blankAt: 10_000 });
    expect(blankLate(f.painted, f.blankAt ?? null, 13_000)).toBe(false);
    f = withFact(f, { kind: "painted", painted: true }, 13_000);
    expect(f).toMatchObject({ painted: true, blankAt: null });
    expect(blankLate(f.painted, f.blankAt ?? null, 30_000)).toBe(false);
    expect(runState({ ...ok, frame: f, blankLate: true }).note).toBeNull();
    // A line that already shows goes when a later fact says that the screen drew.
    const empty = withFact(NO_FRAME, { kind: "painted", painted: false }, 0);
    expect(runState({ ...ok, frame: empty, blankLate: true }).note).toBe(EMPTY_LINE);
    expect(runState({ ...ok, frame: withFact(empty, { kind: "painted", painted: true }), blankLate: true }).note).toBeNull();
  });

  it("a screen that dies and is then fixed by a save runs again", () => {
    const dead = withFact(withFact(NO_FRAME, { kind: "loaded" }), { kind: "dead" });
    expect(runState({ ...ok, frame: dead })).toMatchObject({ kind: "stopped", reason: STOPPED_DEAD });
    // A save moves the key of the frame, so the facts start empty: the bar says Updating, then Running.
    expect(runState({ ...ok, compile: "compiling", frame: NO_FRAME }).kind).toBe("updating");
    expect(runState({ ...ok, frame: NO_FRAME }).kind).toBe("updating");
    expect(runState({ ...ok, frame: withFact(NO_FRAME, { kind: "painted", painted: true }) }).kind).toBe("running");
    const shell = read("../../app/studio/build/components/OneShell.tsx");
    expect(shell).toContain("facts.key === logKey ? facts.list : NO_FRAME");
  });

  it("says nothing when nothing is built, and runs the declared app with no frame fact", () => {
    expect(runState({ ...ok, stage: "waiting" }).kind).toBeNull();
    expect(runState({ stage: "run", compile: "none", frame: NO_FRAME, onScreen: false }).kind).toBe("running");
  });

  it("joins the facts of a frame, and a good paint stays good", () => {
    let f = withFact(NO_FRAME, { kind: "loaded" });
    expect(f).toEqual({ loaded: true, painted: null, dead: false });
    f = withFact(f, { kind: "painted", painted: true });
    f = withFact(f, { kind: "painted", painted: false });
    expect(f.painted).toBe(true);
    expect(withFact(f, { kind: "dead" }).dead).toBe(true);
  });
});

describe("the bar of the IDE", () => {
  it("names tests only for an app that has a test", () => {
    expect(hasTests(["screens/Cats.tsx", "lib/rates.ts"])).toBe(false);
    expect(hasTests(["screens/Cats.tsx", "tests/rates.test.ts"])).toBe(true);
    expect(hasTests(["lib/rates.test.ts"])).toBe(true);
  });

  it("holds no Run button, and holds Restart in the menu", () => {
    const shell = read("../../app/studio/build/components/OneShell.tsx");
    expect(shell).not.toMatch(/>Run</);
    expect(shell).not.toContain('{ label: "Run"');
    expect(shell).toContain('{ label: "Restart", icon: "RotateCcw", onSelect: restart }');
    // The owner's page of an app draws the draft, so a link that says "live" would be false.
    expect(shell).not.toContain(">Open live app<");
    expect(shell).not.toContain("previewHref");
  });

  it("hides the Screen select when one choice is real", () => {
    const manifest = { views: [{ id: "cats", block: "code", screen: "Cats" }], pages: [{ id: "home", cells: [{ view: "cats" }] }] };
    const screens = ideScreens(CODE_FILE, true);
    // The code view already draws the screen inside "App": one real choice.
    expect(stagePages(manifest, screens).map((p) => p.id)).toEqual([APP_PAGE]);
    // A screen that no view draws is a second choice.
    expect(stagePages({ views: [{ id: "x", block: "table", object: "a" }] }, screens).map((p) => p.id)).toEqual([APP_PAGE, "Cats"]);
    // One screen and no app frame is one page.
    expect(stagePages({ objects: [] }, screens).map((p) => p.id)).toEqual(["Cats"]);
  });
});

describe("the test door", () => {
  const objects = { feed: FEED };

  it("creates, updates and deletes sample rows in memory, and the next read shows it", async () => {
    const door = makeTestDoor("p:t", objects);
    const before = await door.read({ action: "object:feed.list" });
    expect(before).toHaveLength(5);
    expect(await door.run("object:feed.create", { data: { title: "Fed Tom", fed: false } })).toMatchObject({ ok: true });
    const made = await door.read({ action: "object:feed.list" });
    expect(made).toHaveLength(6);
    expect(made[5]).toMatchObject({ title: "Fed Tom", fed: false });
    expect(await door.run("object:feed.update", { id: "s2", data: { fed: true } })).toMatchObject({ ok: true });
    expect((await door.read({ action: "object:feed.get", args: { id: "s2" } }))[0]).toMatchObject({ id: "s2", fed: true });
    expect(await door.run("object:feed.delete", { id: "s1" })).toMatchObject({ ok: true });
    const rest = await door.read({ action: "object:feed.list" });
    expect(rest.map((r) => r.id)).toEqual(["s2", "s3", "s4", "s5", "s6"]);
  });

  it("checks a record before it keeps it", async () => {
    const door = makeTestDoor("p:t", objects);
    const r = await door.run("object:feed.create", { data: { fed: true } });
    expect(r.ok).toBe(false);
    expect(await door.read({ action: "object:feed.list" })).toHaveLength(5);
    expect(await door.run("object:feed.update", { id: "none", data: { fed: true } })).toMatchObject({ ok: false });
  });

  it("takes the body that a screen of Mira passes in a code-first org", async () => {
    const door = makeTestDoor("p:t", objects, { codeFirst: true });
    expect(await door.run("object:feed.create", { title: "Fed Mia", fed: false })).toMatchObject({ ok: true });
    expect(await door.run("object:feed.update", { id: "s1", fed: true })).toMatchObject({ ok: true });
    expect((await door.read({ action: "object:feed.get", args: { id: "s1" } }))[0]).toMatchObject({ fed: true });
  });

  it("puts the sample rows back at Reset", async () => {
    const door = makeTestDoor("p:t", objects);
    const first = await door.read({ action: "object:feed.list" });
    await door.run("object:feed.delete", { id: "s1" });
    await door.run("object:feed.create", { data: { title: "x" } });
    door.reset();
    expect(await door.read({ action: "object:feed.list" })).toEqual(first);
    // The next create takes the next id again, as on a fresh door.
    await door.run("object:feed.create", { data: { title: "y" } });
    expect((await door.read({ action: "object:feed.list" }))[5].id).toBe("s6");
  });

  it("refuses each act that reaches the outside, with the plain words, and sends nothing", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("no network"));
    const door = makeTestDoor("p:t", objects, { actions: ["notify"] });
    for (const action of ["logic:send_mail", "workflow:remind", "integration:whatsapp.send", "mcp:books.create_invoice",
      "object:feed.upload", "ai:summarise", "notify", "object:ghost.create"]) {
      expect(await door.run(action, { to: "a@example.com" }), action).toEqual({ ok: false, message: OUTSIDE_REFUSAL });
    }
    expect(OUTSIDE_REFUSAL).toBe("Not sent. This is the test view.");
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(door.ask).toBeUndefined();
    expect(door.spend).toBeUndefined();
    expect(door.fileAddress).toBeUndefined();
    expect(door.sample).toBe(true);
    expect(isTestDoor(door)).toBe(true);
    expect(isTestDoor(makeRefusingDoor("p", objects))).toBe(false);
  });

  it("keeps a file cell as a plain sample name on a read, and accepts an update that sends it back", async () => {
    const door = makeTestDoor("p:t", { doc: [{ key: "title", type: "text" }, { key: "scan", type: "file" }] });
    const [row] = await door.read({ action: "object:doc.list" });
    expect((row.scan as { id: string }).id).toMatch(/^sample-scan-1\.pdf$/);
    expect(await door.run("object:doc.update", { id: "s1", data: { title: "Renamed", scan: row.scan } })).toMatchObject({ ok: true });
    expect((await door.read({ action: "object:doc.get", args: { id: "s1" } }))[0]).toMatchObject({ title: "Renamed" });
  });

  it("keeps the rows in the closure: no fetch, no browser store, no outside write", () => {
    const src = read("./sampleRows.ts");
    const body = src.slice(src.indexOf("export function makeTestDoor"));
    expect(body).not.toMatch(/\bfetch\b|localStorage|sessionStorage|indexedDB|document\.cookie|XMLHttpRequest|sendBeacon/);
    expect(src).not.toMatch(/\bfetch\(/);
  });

  it("takes more than five writes of one frame, because a test write is no ask", async () => {
    const door = makeTestDoor("p:t", objects);
    const dispatch = screenDispatcher({
      door, navigate: () => {}, ask: (a, args, gone) => runTestAsk(door, a, args, gone),
      limits: { asks_per_mount: Number.MAX_SAFE_INTEGER },
    });
    for (let i = 0; i < 7; i++) {
      expect(await dispatch({ method: "door.run", args: ["object:feed.create", { data: { title: `Fed ${i}` } }] })).toMatchObject({ ok: true });
    }
    expect(await dispatch({ method: "door.read", args: [{ action: "object:feed.list" }] })).toHaveLength(12);
    // An outside act comes back as a refusal result, not a throw.
    expect(await dispatch({ method: "door.run", args: ["workflow:remind", {}] })).toEqual({ ok: false, message: OUTSIDE_REFUSAL });
    dispatch.dispose();
  });

  it("refuses a sixth write when the limit stays, so the limit is the fence", async () => {
    const door = makeTestDoor("p:t", objects);
    const dispatch = screenDispatcher({ door, navigate: () => {}, ask: (a, args, gone) => runTestAsk(door, a, args, gone) });
    for (let i = 0; i < 5; i++) await dispatch({ method: "door.run", args: ["object:feed.create", { data: { title: "x" } }] });
    await expect(dispatch({ method: "door.run", args: ["object:feed.create", { data: { title: "x" } }] })).rejects.toThrow();
    dispatch.dispose();
  });
});

describe("the life of the rows over a save", () => {
  const manifest = (extra = false) => ({
    objects: [{ name: "feed", fields: [{ key: "title", type: "text" }, ...(extra ? [{ key: "note", type: "text" }] : [])] }],
    views: [], pages: [], actions: [],
  });

  it("keeps the same key while the tables stay, and a new key when they change", () => {
    expect(testDoorKey("p", manifest(), true)).toBe(testDoorKey("p", { ...manifest(), name: "Cats", purpose: "x" }, true));
    expect(testDoorKey("p", manifest(), true)).not.toBe(testDoorKey("p", manifest(true), true));
    expect(testDoorKey("p", manifest(), true)).not.toBe(testDoorKey("q", manifest(), true));
  });

  it("makes the door once for one key, and Reset invalidates the reads of the kit", () => {
    const hook = read("./useTestDoor.ts");
    expect(hook).toContain("[key],");
    expect(hook).toContain("invalidate(doorPrefix(door))");
    expect(hook).not.toMatch(/localStorage|sessionStorage|fetch\(/);
  });
});

describe("where each door sits", () => {
  it("the stage runs on the test door, with one line and a Reset, and keeps no refusing door", () => {
    const stage = read("../../app/studio/build/components/Stage.tsx");
    expect(stage).toContain("useTestDoor(");
    expect(stage).toContain("onReset={test.reset}");
    const bar = read("../../app/studio/build/components/AppViewBar.tsx");
    expect(bar).toContain("liveViewLine(p.liveVersion as number) : TEST_LINE");
    expect(bar).toContain(">Reset</Button>");
    expect(stage).not.toMatch(/makeRefusingDoor|createLivePreviewDoor|createRealDoor/);
    expect(TEST_LINE).toBe("Draft · test data. Try anything, nothing is saved.");
    // The live line of STU-I11b stays in the app pane.
    const preview = read("../../app/studio/build/components/AppPreview.tsx");
    expect(preview).toContain("liveLine(liveServer)");
    expect(preview).toContain("createLivePreviewDoor");
  });

  it("the automatic check keeps the refusing door, so a check never depends on what a person typed", () => {
    const checker = read("../../components/studio/DraftScreenChecker.tsx");
    expect(checker).toContain("makeRefusingDoor(");
    expect(checker).not.toMatch(/makeTestDoor|makeDraftDoor/);
    const page = read("./draftFrame.ts");
    expect(page).toContain("makeRefusingDoor(");
  });

  it("a live app page and the published app never get the test door", () => {
    for (const rel of ["../../app/studio/package-preview/page.tsx", "./realDoor.ts"]) {
      expect(read(rel)).not.toMatch(/makeTestDoor|useTestDoor/);
    }
  });
});

/** A tiny element, enough for `viewBlank`: it has no DOM library in this suite. */
interface Fake {
  tagName: string;
  text: string;
  w: number;
  h: number;
  bg: string;
  kids: Fake[];
}
const fake = (tagName: string, o: Partial<Fake> = {}): Fake => ({ tagName, text: "", w: 0, h: 0, bg: "rgba(0, 0, 0, 0)", kids: [], ...o });
function rootOf(...kids: Fake[]) {
  const all = (n: Fake): Fake[] => n.kids.flatMap((k) => [k, ...all(k)]);
  const wrap = (n: Fake): unknown => ({
    tagName: n.tagName,
    get childElementCount() { return n.kids.length; },
    get textContent() { return n.text + n.kids.map((k) => (wrap(k) as { textContent: string }).textContent).join(""); },
    cloneNode: () => wrap(n),
    closest: () => null,
    getBoundingClientRect: () => ({ width: n.w, height: n.h }),
    querySelectorAll: (sel: string) => {
      const tags = sel.split(",").map((t) => t.trim().toUpperCase());
      return all(n).filter((k) => tags.includes(k.tagName.toUpperCase())).map((k) => ({ ...(wrap(k) as object), __bg: k.bg }));
    },
  });
  return wrap(fake("DIV", { kids }));
}

describe("what counts as drawn for the bar (drawnFact), while the check keeps viewBlank", () => {
  const blank = (root: unknown) => {
    vi.stubGlobal("getComputedStyle", (el: { __bg?: string }) => ({ backgroundColor: el.__bg ?? "rgba(0, 0, 0, 0)" }));
    return !somethingDrawn(root as never);
  };
  afterEach(() => { vi.unstubAllGlobals(); });

  it("a screen with only a canvas is drawn, and a canvas of no size is not", () => {
    expect(blank(rootOf(fake("CANVAS", { w: 600, h: 400 })))).toBe(false);
    expect(blank(rootOf(fake("CANVAS", { w: 0, h: 0 })))).toBe(true);
  });

  it("an image, an svg, a video and an input count too", () => {
    for (const tag of ["IMG", "SVG", "VIDEO"]) expect(blank(rootOf(fake(tag, { w: 300, h: 200 }))), tag).toBe(false);
    expect(blank(rootOf(fake("INPUT")))).toBe(false);
  });

  it("a coloured box counts, and a clear box does not", () => {
    expect(blank(rootOf(fake("DIV", { w: 300, h: 200, bg: "rgb(30, 30, 40)" })))).toBe(false);
    expect(blank(rootOf(fake("DIV", { w: 300, h: 200 })))).toBe(true);
  });

  it("the STL case: empty while the library loads, drawn when the canvas comes", () => {
    const shell = fake("DIV", { w: 600, h: 400 });
    expect(blank(rootOf(shell))).toBe(true);
    shell.kids.push(fake("CANVAS", { w: 600, h: 400 }));
    expect(blank(rootOf(shell))).toBe(false);
    // The page: an empty first report keeps Running, and the later report of the frame clears the line.
    let f = withFact(NO_FRAME, { kind: "painted", painted: false }, 0);
    expect(runState({ stage: "run", compile: "ok", frame: f, onScreen: true, blankLate: blankLate(f.painted, f.blankAt ?? null, EMPTY_AFTER_MS + 1) }).note).toBe(EMPTY_LINE);
    f = withFact(f, { kind: "painted", painted: true });
    expect(runState({ stage: "run", compile: "ok", frame: f, onScreen: true, blankLate: false })).toMatchObject({ kind: "running", note: null });
  });

  it("the frame runtime asks the same rule, and reports again when a late paint comes", () => {
    const rt = read("./screenRuntime.ts");
    expect(rt).toContain("somethingDrawn(root)");
    expect(rt).toContain('reportRender(true, "drawn");');
    // The first report, which the check reads, is the strict one of main.
    expect(rt).toContain("return !!root && rootPainted(root);");
    expect(rt).not.toMatch(/viewBlank/);
    expect(read("./viewWalk.ts")).not.toContain("coloured box");
    expect(read("../../components/studio/CustomScreen.tsx")).toContain('note === "drawn"');
  });
});
