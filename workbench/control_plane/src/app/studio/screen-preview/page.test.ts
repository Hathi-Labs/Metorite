/**
 * STU-L1a fence: the preview of custom screens is gated, dark, and in no pane.
 * A route with no entry in `HREF_FEATURES` is unguarded (`access.ts`), so the
 * longest-prefix match of `/studio` has to reach it.
 *
 * Mutations, each turns a case red:
 *   - read the flag as `!== "0"` -> "is off unless the flag is 1".
 *   - feed a screen from a package route -> "runs only screens of the repo".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";

const PAGE = readFileSync(path.join(__dirname, "page.tsx"), "utf8");

describe("/studio/screen-preview", () => {
  it("is gated by the feature of /studio", () => {
    const studio = featureForPath("/studio");
    expect(studio).toBeTruthy();
    expect(featureForPath("/studio/screen-preview")).toBe(studio);
  });

  it("is in no nav pane", () => {
    expect(PANES.some((p) => p.href.startsWith("/studio/screen-preview"))).toBe(false);
  });

  it("is off unless the flag is 1", () => {
    expect(PAGE).toContain('const CODE_SCREENS = process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";');
    expect(PAGE).toMatch(/\{CODE_SCREENS \? \(/);
  });

  it("runs only screens of the repo: the fixture asset and a constant, never code from a route (D8)", () => {
    const fetched = [...PAGE.matchAll(/fetch\(\s*"([^"]+)"/g)].map((m) => m[1]);
    expect(fetched).toEqual(["/studio/screen/fixture.json"]);
    const files = [...PAGE.matchAll(/files=\{([^}]+)\}/g)].map((m) => m[1].trim());
    expect(files.sort()).toEqual(["BROKEN", "fixture.data"]);
  });
});
