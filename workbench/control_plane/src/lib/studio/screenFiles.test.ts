/**
 * The files of the screen of one `code` view (L1b D2 and D4, task 4877, and L1b-2 D9, task 5543).
 *
 * Mutations, each turns a named case red:
 *   - read `/screen` for each access -> "a viewer reads /screen, and the owner reads the draft files".
 *   - put back the `screens/<name>/` subtree of L1b D2 -> "the Mira shape draws with its helper file".
 *   - keep a module file or AGENTS.md in the map -> "no module file and no AGENTS.md enter the map".
 *   - match the entry with its case -> "the name of the view finds screens/<Name>.tsx in any case".
 *   - drop the old shape -> "the old shape screens/<name>/index.tsx still draws".
 *   - answer ok with no entry -> "a version with no file of the screen is missing".
 *   - drop the screen that shows while a new read runs (`nextScreen` gives null) -> "keeps the screen that shows".
 *   - make a new object for equal files (`nextScreen`) -> "files that did not change keep the same object".
 *   - break the fixture that `test_studio_self_install_r8.py` publishes -> "the Mira fixture ... compiles".
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { compileWithEsbuild } from "./screenCompile";
import {
  SCREEN_APP_PAUSED, SCREEN_READ_FAILED, type HeldScreen, type ScreenLoad, liveScreenVersion, loadScreen, nextScreen, screenCacheKey, screenSource, screenText, screenUrl,
} from "./screenFiles";

const FILES = {
  "screens/kiosk/index.tsx": "export default () => null",
  "screens/kiosk/parts/Tile.tsx": "export const Tile = 1",
  "screens/kiosk-2/index.tsx": "other",
  "screens/App.tsx": "export default () => null",
  "modules/count/main.py": "print(1)",
  "lib/util.ts": "export const two = 2",
  "AGENTS.md": "# Rules",
};
/** The map of FILES: each .ts and .tsx file outside modules/. */
const MAP = {
  "screens/kiosk/index.tsx": "export default () => null",
  "screens/kiosk/parts/Tile.tsx": "export const Tile = 1",
  "screens/kiosk-2/index.tsx": "other",
  "screens/App.tsx": "export default () => null",
  "lib/util.ts": "export const two = 2",
};

/**
 * The fixture of L1b-2 D9: the shape that Mira writes. `test_studio_self_install_r8.py` publishes
 * these files, self installs them with the flags on, and reads them back as a viewer.
 */
const MIRA = JSON.parse(
  readFileSync(path.join(__dirname, "__fixtures__", "miraScreen.json"), "utf8"),
) as { screen: string; files: Record<string, string> };
/** What the viewer read of the gateway gives for MIRA: each TS file outside modules/, no AGENTS.md. */
const MIRA_SEEN = Object.fromEntries(Object.entries(MIRA.files).filter(([p]) => p !== "AGENTS.md"));

const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];

function fake(status: number, body: unknown, seen: string[] = []): typeof fetch {
  return (async (url: string) => {
    seen.push(url);
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }) as unknown as typeof fetch;
}

describe("screenCacheKey", () => {
  it("changes with the draft files sha, so a screen written after the mount reads again", () => {
    expect(screenCacheKey("p1", "draft", "main", "aa")).not.toBe(screenCacheKey("p1", "draft", "main", "bb"));
    expect(screenCacheKey("p1", "draft", "main", null)).toBe(screenCacheKey("p1", "draft", "main"));
  });
});

describe("the screen of a live app after a publish", () => {
  const ok = (code: string): ScreenLoad => ({ kind: "ok", entry: "screens/App.tsx", files: { "screens/App.tsx": code } });
  const step = (prev: HeldScreen | null, load: ScreenLoad | undefined, of = "owner:p1:app") => nextScreen(prev, of, load, screenText(load));

  it("has one cache key for each published version, and none of them is the key of a draft", () => {
    const key = (v: number | undefined) => screenCacheKey("p1", "live", "app", liveScreenVersion(v));
    expect(key(2)).not.toBe(key(3));
    expect(key(2)).toBe(key(2));
    expect(key(undefined)).toBe(screenCacheKey("p1", "live", "app", null));
  });

  it("keeps the screen that shows while the files of the new version load, and when they fail", () => {
    const old = step(null, ok("one"));
    expect(step(old, undefined)).toBe(old);
    expect(step(old, { kind: "failed", message: "no" })).toBe(old);
  });

  it("files that did not change keep the same object, so the frame does not mount again", () => {
    const old = step(null, ok("one"));
    expect(step(old, ok("one"))).toBe(old);
  });

  it("new files replace the screen, and a screen that went away leaves", () => {
    const old = step(null, ok("one"));
    expect(step(old, ok("two"))?.source.files["screens/App.tsx"]).toBe("two");
    expect(step(old, { kind: "missing" })).toBeNull();
    expect(step(old, { kind: "off" })).toBeNull();
    // The screen of another app never shows while this one loads.
    expect(step(old, undefined, "owner:p2:app")).toBeNull();
  });
});

describe("screenUrl", () => {
  // STU-RUN-2 (task 6019). Mutation: let "live" read `/files`. The page of an app then runs the draft. Red.
  it("a live place reads /screen for each member, and only a draft place reads the draft files of G8a", () => {
    expect(screenUrl("p 1", "live")).toBe("/api/studio/packages/p%201/screen");
    expect(screenUrl("p1", "draft")).toBe("/api/studio/packages/p1/files");
  });
});

describe("screenSource", () => {
  it("the Mira shape draws with its helper file", () => {
    expect(screenSource(FILES, "app")).toEqual({ files: MAP, entry: "screens/App.tsx" });
  });

  it("no module file and no AGENTS.md enter the map, and no value that is not text", () => {
    const got = screenSource({ ...FILES, "screens/x.tsx": 7, "Modules/a.ts": "x", "a.js": "x" }, "app");
    expect(got?.files).toEqual(MAP);
  });

  it("the name of the view finds screens/<Name>.tsx in any case", () => {
    expect(screenSource({ "screens/VisitLog.tsx": "x" }, "visitlog")?.entry).toBe("screens/VisitLog.tsx");
    expect(screenSource({ "screens/visit-log.tsx": "x" }, "visit-log")?.entry).toBe("screens/visit-log.tsx");
    expect(screenSource({ "screens/App/x.tsx": "x" }, "app")).toBeNull();
  });

  it("the old shape screens/<name>/index.tsx still draws, over the same map", () => {
    expect(screenSource(FILES, "kiosk")).toEqual({ files: MAP, entry: "screens/kiosk/index.tsx" });
    expect(screenSource(FILES, "kiosk-2")?.entry).toBe("screens/kiosk-2/index.tsx");
    expect(screenSource({ ...FILES, "screens/kiosk.tsx": "new" }, "kiosk")?.entry).toBe("screens/kiosk.tsx");
  });

  it("gives null for no name, no map or no file of the screen", () => {
    expect(screenSource(FILES, "")).toBeNull();
    expect(screenSource(null, "app")).toBeNull();
    expect(screenSource(["screens/App.tsx"], "app")).toBeNull();
    expect(screenSource(FILES, "nope")).toBeNull();
  });
});

describe("the Mira fixture of L1b-2 D9", () => {
  it("the viewer read of the fixture loads, and its map compiles and mounts its default export", async () => {
    const got = await loadScreen("p1", "live", MIRA.screen, fake(200, { files: MIRA_SEEN, files_sha256: "a".repeat(64) }));
    expect(got).toEqual({ kind: "ok", files: MIRA_SEEN, entry: "screens/App.tsx" });
    if (got.kind !== "ok") return;
    const r = await compileWithEsbuild(node, got.files, got.entry);
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (!r.ok) return;
    let mounted: unknown = null;
    const react = await import("react");
    const box: Record<string, unknown> = {};
    box.globalThis = box;
    box.__ccScreen = {
      modules: { react, "react/jsx-runtime": await import("react/jsx-runtime"), "@cc/ui/blocks": {} },
      mount: (s: unknown) => { mounted = s; },
    };
    vm.runInNewContext(r.js, box);
    expect(typeof mounted).toBe("function");
    const { renderToStaticMarkup } = await import("react-dom/server");
    expect(renderToStaticMarkup(react.createElement(mounted as () => null))).toContain("Visits: 2");
  });

  it("the draft read of the owner holds AGENTS.md, and the map leaves it out", async () => {
    const got = await loadScreen("p1", "draft", MIRA.screen, fake(200, { files: MIRA.files, draft_files_sha256: null }));
    expect(got).toEqual({ kind: "ok", files: MIRA_SEEN, entry: "screens/App.tsx" });
  });
});

describe("loadScreen", () => {
  it("reads the route of the place, and gives the files of the screen", async () => {
    const seen: string[] = [];
    const got = await loadScreen("p1", "live", "kiosk", fake(200, { files: FILES, files_sha256: "a".repeat(64) }, seen));
    expect(seen).toEqual(["/api/studio/packages/p1/screen"]);
    expect(got).toEqual({ kind: "ok", files: MAP, entry: "screens/kiosk/index.tsx" });
    const owner: string[] = [];
    await loadScreen("p1", "draft", "kiosk", fake(200, { files: FILES, draft_files_sha256: null }, owner));
    expect(owner).toEqual(["/api/studio/packages/p1/files"]);
  });

  it("a version with no file of the screen is missing", async () => {
    expect(await loadScreen("p1", "live", "nope", fake(200, { files: FILES }))).toEqual({ kind: "missing" });
  });

  it("says that the app is paused on a 423, and draws no file", async () => {
    expect(await loadScreen("p1", "live", "kiosk", fake(423, { detail: { code: "package_paused" } })))
      .toEqual({ kind: "failed", message: SCREEN_APP_PAUSED });
  });

  it("maps the 404, the two refusals and a failed read", async () => {
    expect(await loadScreen("p1", "live", "kiosk", fake(404, { detail: "Not found" }))).toEqual({ kind: "off" });
    expect(await loadScreen("p1", "live", "kiosk", fake(403, { detail: { code: "code_paused" } })))
      .toEqual({ kind: "refused", code: "code_paused", message: STUDIO_CODE_ERRORS.code_paused });
    expect(await loadScreen("p1", "live", "kiosk", fake(403, { detail: { code: "not_approved" } })))
      .toEqual({ kind: "refused", code: "not_approved", message: STUDIO_CODE_ERRORS.not_approved });
    expect(await loadScreen("p1", "live", "kiosk", fake(503, {}))).toEqual({ kind: "failed", message: SCREEN_READ_FAILED });
    const thrown = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    expect(await loadScreen("p1", "live", "kiosk", thrown)).toEqual({ kind: "failed", message: SCREEN_READ_FAILED });
  });
});
