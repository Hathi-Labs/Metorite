/**
 * AROH-3d (task 4568): the favicon slot. Metorite gets no rewrite, and a
 * brand gets a rewrite only for an icon file that exists.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { BRAND_ICON_FILES, brandIconRewrites } from "./brandIcons";

const all = () => true;
const none = () => false;

describe("brandIconRewrites", () => {
  it("gives the default brand no rewrite, even when files exist", () => {
    expect(brandIconRewrites("metorite", all)).toEqual([]);
  });

  it("gives a brand with no files no rewrite, so the Metorite icons serve", () => {
    expect(brandIconRewrites("aroh", none)).toEqual([]);
  });

  it("rewrites only the files that exist, from the Metorite path", () => {
    const asked: string[] = [];
    const rewrites = brandIconRewrites("aroh", (p) => {
      asked.push(p);
      return p.endsWith("/icon.svg") || p.endsWith("/favicon.ico");
    });
    expect(asked).toEqual(BRAND_ICON_FILES.map((f) => `brand/aroh/${f}`));
    expect(rewrites).toEqual([
      { source: "/favicon.ico", destination: "/brand/aroh/favicon.ico" },
      { source: "/icon.svg", destination: "/brand/aroh/icon.svg" },
    ]);
  });

  it("covers each icon path that the proxy lets through with no session", () => {
    const proxy = readFileSync(fileURLToPath(new URL("../proxy.ts", import.meta.url)), "utf8");
    for (const file of BRAND_ICON_FILES) expect(proxy).toContain(`"/${file}"`);
  });

  it("is wired into next.config.ts as beforeFiles rewrites", () => {
    const config = readFileSync(fileURLToPath(new URL("../../next.config.ts", import.meta.url)), "utf8");
    expect(config).toMatch(/import \{ brandIconRewrites \} from "\.\/src\/lib\/brandIcons"/);
    expect(config).toMatch(/beforeFiles: BRAND_ICON_REWRITES/);
  });
});
