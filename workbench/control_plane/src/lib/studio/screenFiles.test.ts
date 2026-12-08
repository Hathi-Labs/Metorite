/**
 * The files of the screen of one `code` view (L1b D2 and D4, task 4877).
 *
 * Mutations, each turns a named case red:
 *   - read `/screen` for each access -> "a viewer reads /screen, and the owner reads the draft files".
 *   - keep the prefix `screens/<name>/` -> "strips the folder of the screen".
 *   - take a path of another screen -> "takes only the folder of its own screen".
 *   - answer ok with no `index.tsx` -> "a version with no index.tsx of the screen is missing".
 */
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { SCREEN_READ_FAILED, loadScreen, screenCacheKey, screenSubtree, screenUrl } from "./screenFiles";

const FILES = {
  "screens/kiosk/index.tsx": "export default () => null",
  "screens/kiosk/parts/Tile.tsx": "export const Tile = 1",
  "screens/kiosk-2/index.tsx": "other",
  "screens/kioskx/index.tsx": "other",
  "modules/count/main.py": "print(1)",
  "lib/util.ts": "export const two = 2",
};

function fake(status: number, body: unknown, seen: string[] = []): typeof fetch {
  return (async (url: string) => {
    seen.push(url);
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }) as unknown as typeof fetch;
}

describe("screenCacheKey", () => {
  it("changes with the draft files sha, so a screen written after the mount reads again", () => {
    expect(screenCacheKey("p1", "owner", "main", "aa")).not.toBe(screenCacheKey("p1", "owner", "main", "bb"));
    expect(screenCacheKey("p1", "owner", "main", null)).toBe(screenCacheKey("p1", "owner", "main"));
  });
});

describe("screenUrl", () => {
  it("a viewer reads /screen, and the owner reads the draft files of G8a", () => {
    expect(screenUrl("p 1", "viewer")).toBe("/api/studio/packages/p%201/screen");
    expect(screenUrl("p1", "owner")).toBe("/api/studio/packages/p1/files");
  });
});

describe("screenSubtree", () => {
  it("strips the folder of the screen, and takes only the folder of its own screen", () => {
    expect(screenSubtree(FILES, "kiosk")).toEqual({
      "index.tsx": "export default () => null",
      "parts/Tile.tsx": "export const Tile = 1",
    });
    expect(screenSubtree(FILES, "kiosk-2")).toEqual({ "index.tsx": "other" });
  });

  it("drops a value that is not text, and gives nothing for no name or no map", () => {
    expect(screenSubtree({ "screens/k/index.tsx": 7, "screens/k/": "x" }, "k")).toEqual({});
    expect(screenSubtree(FILES, "")).toEqual({});
    expect(screenSubtree(null, "kiosk")).toEqual({});
    expect(screenSubtree(["screens/kiosk/index.tsx"], "kiosk")).toEqual({});
  });
});

describe("loadScreen", () => {
  it("reads the route of the access, and gives the files of the screen", async () => {
    const seen: string[] = [];
    const got = await loadScreen("p1", "viewer", "kiosk", fake(200, { files: FILES, files_sha256: "a".repeat(64) }, seen));
    expect(seen).toEqual(["/api/studio/packages/p1/screen"]);
    expect(got).toEqual({ kind: "ok", files: screenSubtree(FILES, "kiosk") });
    const owner: string[] = [];
    await loadScreen("p1", "owner", "kiosk", fake(200, { files: FILES, draft_files_sha256: null }, owner));
    expect(owner).toEqual(["/api/studio/packages/p1/files"]);
  });

  it("a version with no index.tsx of the screen is missing", async () => {
    expect(await loadScreen("p1", "viewer", "nope", fake(200, { files: FILES }))).toEqual({ kind: "missing" });
  });

  it("maps the 404, the two refusals and a failed read", async () => {
    expect(await loadScreen("p1", "viewer", "kiosk", fake(404, { detail: "Not found" }))).toEqual({ kind: "off" });
    expect(await loadScreen("p1", "viewer", "kiosk", fake(403, { detail: { code: "code_paused" } })))
      .toEqual({ kind: "refused", code: "code_paused", message: STUDIO_CODE_ERRORS.code_paused });
    expect(await loadScreen("p1", "viewer", "kiosk", fake(403, { detail: { code: "not_approved" } })))
      .toEqual({ kind: "refused", code: "not_approved", message: STUDIO_CODE_ERRORS.not_approved });
    expect(await loadScreen("p1", "viewer", "kiosk", fake(503, {}))).toEqual({ kind: "failed", message: SCREEN_READ_FAILED });
    const thrown = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    expect(await loadScreen("p1", "viewer", "kiosk", thrown)).toEqual({ kind: "failed", message: SCREEN_READ_FAILED });
  });
});
