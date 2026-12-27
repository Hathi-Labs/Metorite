/**
 * The Draft / Live switch over the app of the Studio IDE (STU-RUN-2, task 6019): the bar, the stage and the doors.
 *
 * It draws the real bar and the real stage to markup. A stand-in of the app frame keeps the door that it gets, so the
 * test presses a button of the app. `fetch` counts each call that leaves the page.
 *
 * Mutation 1: mount `LiveApp` with no check of the view. "in Draft" turns red.
 * Mutation 2: give `LiveApp` the test door. "a write in Live goes to the live door" turns red.
 * Mutation 3: drop the check of `live` in `LiveApp`. "the draft never shows under the word Live" turns red.
 */
import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { OPEN_LIVE_APP, PUBLISH_CHANGES } from "@/lib/studio/draftLive";
import { APP_PAGE } from "@/lib/studio/ideShell";
import { TEST_LINE } from "@/lib/studio/sampleRows";
import type { PackageDetail } from "@/lib/studio/realDoor";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  usePathname: () => "/studio/build",
  useSearchParams: () => new URLSearchParams(),
}));
/** The frame of each view, with the door that it runs on. */
const frames = vi.hoisted(() => [] as Array<{ kind: "draft" | "live"; door: StudioDataDoor; detail?: PackageDetail }>);
vi.mock("./components/PreviewTab", async () => {
  const react = await import("react");
  return { default: (p: { testDoor: StudioDataDoor }) => { frames.push({ kind: "draft", door: p.testDoor }); return react.createElement("i", { "data-draft-frame": "" }); } };
});
vi.mock("../package-preview/AppFrame", async () => {
  const react = await import("react");
  return { default: (p: { embedded?: boolean; door: StudioDataDoor; detail: PackageDetail }) => {
    if (p.embedded) frames.push({ kind: "live", door: p.door, detail: p.detail });
    return react.createElement("i", { "data-live-frame": p.embedded ? "" : undefined });
  } };
});
vi.mock("@/components/studio/AppConnectCard", () => ({ default: () => null }));
/** The read of the published app. The test sets the answer. */
const answer = vi.hoisted(() => ({ data: undefined as unknown, error: null as string | null }));
vi.mock("@/lib/useCachedResource", () => ({ useCachedResource: () => ({ ...answer, loading: false, refreshing: false, refresh: () => {} }) }));

import AppViewBar from "./components/AppViewBar";
import Stage, { graphicsKey } from "./components/Stage";

const PKG = "11111111-2222-3333-4444-555555555555";
const MANIFEST = {
  studio: 1, id: "feed", name: "Feeds", objects: [{ name: "feed", fields: [{ key: "title", type: "text" }, { key: "fed", type: "checkbox" }] }],
  actions: [{ id: "list", uses: "object:feed.list" }, { id: "draft_edit", uses: "object:feed.update" }],
};
const LIVE: PackageDetail = {
  id: PKG, name: "Feeds", access: "owner", live: true, liveVersion: 1, objects: [], views: [], pages: [], nav: [],
  actions: [{ id: "list", uses: "object:feed.list" }, { id: "edit", uses: "object:feed.update" }],
};

let sent: { url: string; method: string }[] = [];
beforeEach(() => {
  frames.length = 0;
  sent = [];
  answer.data = LIVE; answer.error = null;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    sent.push({ url: String(url), method: init?.method ?? "GET" });
    return new Response(JSON.stringify({ record: { id: "r1", data: {} } }), { status: 200 });
  }));
});
afterEach(() => { vi.unstubAllGlobals(); });

function bar(over: Partial<ComponentProps<typeof AppViewBar>> = {}): string {
  return renderToStaticMarkup(createElement(AppViewBar, {
    view: "draft", onView: () => {}, liveVersion: 1, draftRuns: true, onReset: () => {}, differs: false, publishBlock: null,
    onPublish: () => {}, liveHref: "/studio/package-preview?pkg=p", ...over,
  }));
}
function stage(over: Partial<ComponentProps<typeof Stage>> = {}): string {
  return renderToStaticMarkup(createElement(Stage, {
    pkg: PKG, manifest: MANIFEST, hash: "h", live: true, object: null, onObject: () => {}, page: APP_PAGE, status: null, onRetry: () => {},
    screens: [], screensOn: true, device: "desktop", runKey: 0, selecting: false, onSelected: () => {}, onConsole: () => {},
    view: "draft", onView: () => {}, liveVersion: 1, differs: false, publishBlock: null, onPublish: () => {}, ...over,
  }));
}

describe("the bar over the app", () => {
  it("in Draft says test data, with Reset, and no mark of real data", () => {
    const html = bar();
    expect(html).toContain('data-app-view="draft"');
    expect(html).toContain(TEST_LINE);
    expect(html).toMatch(/>Reset</);
    expect(html).toContain("Test copy");
    expect(html).not.toContain("The real app");
    expect(html).not.toContain("warning");
    expect(html).not.toContain(OPEN_LIVE_APP);
  });

  it("in Live says real data, in words and in the warning colour, with the link to the live app and no Reset", () => {
    const html = bar({ view: "live" });
    expect(html).toContain('data-app-view="live"');
    expect(html).toContain("Live v1 · real data. What you do here is saved.");
    expect(html).toContain("The real app");
    expect(html).not.toContain("Test copy");
    expect(html).toContain("bg-warning/10");
    expect(html).toContain(OPEN_LIVE_APP);
    expect(html).toContain('href="/studio/package-preview?pkg=p"');
    expect(html).not.toContain(TEST_LINE);
    expect(html).not.toMatch(/>Reset</);
  });

  it("with nothing published, Live is off and says Not published yet, and the pick of Live still shows Draft", () => {
    for (const view of ["draft", "live"] as const) {
      const html = bar({ liveVersion: null, view });
      expect(html).toContain("Not published yet");
      expect(html).toMatch(/aria-disabled="true"[^>]*>Live</);
      expect(html).toContain(TEST_LINE);
      expect(html).toContain('data-app-view="draft"');
    }
  });

  it("shows Publish changes only when the draft differs, and never while that is not known", () => {
    expect(bar({ differs: true })).toContain(PUBLISH_CHANGES);
    expect(bar({ differs: true, view: "live" })).toContain(PUBLISH_CHANGES);
    expect(bar({ differs: false })).not.toContain(PUBLISH_CHANGES);
    expect(bar({ differs: null })).not.toContain(PUBLISH_CHANGES);
    expect(bar({ differs: true, publishBlock: "Save your edits first." })).toMatch(/disabled[^>]*title="Save your edits first\."|title="Save your edits first\."[^>]*disabled/);
  });
});

describe("the stage", () => {
  it("in Draft draws the draft on the test door, and a write sends nothing", async () => {
    const html = stage();
    expect(html).toContain("data-draft-frame");
    expect(html).not.toContain("data-live-pane");
    expect(frames.map((f) => f.kind)).toEqual(["draft"]);
    const door = frames[0].door;
    const before = await door.read({ action: "object:feed.list" });
    const said = await door.run("object:feed.update", { id: before[0].id, data: { title: "Changed" } });
    expect(said.ok).toBe(true);
    expect((await door.read({ action: "object:feed.list" }))[0].title).toBe("Changed");
    expect(sent).toEqual([]);
  });

  it("a write in Live goes to the live door, at the action of the published version", async () => {
    const html = stage({ view: "live" });
    expect(html).toContain("data-live-pane");
    expect(html).toContain("border-warning/60");
    expect(html).not.toContain("data-draft-frame");
    expect(frames.map((f) => f.kind)).toEqual(["live"]);
    await frames[0].door.run("object:feed.update", { id: "r1", data: { title: "Real" } });
    expect(sent).toEqual([{ url: `/api/studio/apps/${PKG}/actions/edit`, method: "POST" }]);
  });

  it("the draft never shows under the word Live: an answer that is not the published app is a failed read", () => {
    answer.data = { ...LIVE, live: undefined, draft: true };
    const html = stage({ view: "live" });
    expect(frames).toEqual([]);
    expect(html).toContain("The live app did not load.");
  });

  it("with nothing published, the pick of Live draws the draft", () => {
    stage({ view: "live", liveVersion: null });
    expect(frames.map((f) => f.kind)).toEqual(["draft"]);
  });

  it("keeps the test door above both views, so a change of the switch keeps the rows", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(new URL("./components/Stage.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    // The hook is in the stage itself. Neither view makes a test door of its own.
    expect(src.match(/useTestDoor\(/g)).toHaveLength(1);
    expect(src.indexOf("useTestDoor(")).toBeLessThan(src.indexOf("data-live-pane"));
    // A screen of the draft stays mounted under the Live view, and only the app frame leaves.
    expect(src).toContain("{p.page === APP_PAGE && !live ? (");
    expect(src).toMatch(/\{screen \? \(\s*<ScreenRun /);
    expect(src).toContain('className={live ? "hidden" : "min-h-0 flex-1 overflow-auto"}');
  });
});

// STU-ART (task 6546). Mutation: drop `assets` from graphicsKey -> red.
describe("the graphics key of the preview", () => {
  it("changes when a picture changes, and stays for any other change", () => {
    const at = (stamp: string, name = "a") => ({ name, assets: { hero: { stamp, kind: "banner" } } });
    expect(graphicsKey(at("1"))).not.toBe(graphicsKey(at("2")));
    expect(graphicsKey(at("1", "b"))).toBe(graphicsKey(at("1")));
    expect(graphicsKey(null)).toBe(graphicsKey({}));
  });
});
