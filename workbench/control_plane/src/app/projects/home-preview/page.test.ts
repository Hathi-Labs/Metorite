/**
 * AH-1 fence: the preview of the App Home frame is gated, dark, and in no
 * pane. A route with no entry in `HREF_FEATURES` is unguarded (`access.ts`),
 * so the longest-prefix match of `/projects` has to reach it.
 *
 * Mutations, each turns a case red:
 *   - read the flag as `!== "0"` -> "is off unless the flag is 1".
 *   - add a fetch or a save to the page -> "reads nothing and saves nothing".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";

const PAGE = readFileSync(path.join(__dirname, "page.tsx"), "utf8");

describe("/projects/home-preview", () => {
  it("is gated by the feature of /projects", () => {
    const projects = featureForPath("/projects");
    expect(projects).toBeTruthy();
    expect(featureForPath("/projects/home-preview")).toBe(projects);
  });

  it("is in no nav pane, and no pane names it as its home", () => {
    expect(PANES.some((p) => p.href.startsWith("/projects/home-preview"))).toBe(false);
    expect(PANES.some((p) => p.home?.href.startsWith("/projects/home-preview"))).toBe(false);
  });

  it("is off unless the flag is 1", () => {
    expect(PAGE).toContain('const HOME_PREVIEW = process.env.NEXT_PUBLIC_APP_HOME_PREVIEW === "1";');
    expect(PAGE).toMatch(/\{HOME_PREVIEW \? \(/);
  });

  it("reads nothing and saves nothing", () => {
    expect(PAGE).not.toMatch(/fetch\(|useCachedResource|saveOpenOn|saveShellPrefs/);
  });
});
