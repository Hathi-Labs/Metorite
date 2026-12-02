/**
 * The Aroh figure (AROH-3e, Metorite task 4689).
 *
 * These checks fail on the wrong builds that look right:
 *   1. A figure path that drifted from `brand/`, or a second copy of it.
 *   2. A fill that ignores the colour mode, or the wrong master's.
 *   3. A viewBox that squashes the portrait figure into the square box.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AROH_MARK_VIEWBOX, ArohMark } from "./ArohMark";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const BRAND = fileURLToPath(new URL("../../../../brand/", import.meta.url));
const master = (name: string) => readFileSync(join(BRAND, name), "utf8");

const pathOf = (svg: string) => /<path\b[^>]*\sd="([^"]+)"/.exec(svg)?.[1] ?? "";
const fillOf = (svg: string) => /<path\b[^>]*\sfill="(#[0-9a-fA-F]{6})"/.exec(svg)?.[1].toLowerCase() ?? "";
const html = (props: Parameters<typeof ArohMark>[0] = {}) => renderToStaticMarkup(createElement(ArohMark, props));
const pathClass = (out: string) => (/<path\b[^>]*class="([^"]*)"/.exec(out)?.[1] ?? "").replace(/&amp;/g, "&");

describe("the figure is the brand master's, once", () => {
  it("draws the path of both masters, verbatim", () => {
    const light = pathOf(master("aroh-logo.svg"));
    const dark = pathOf(master("aroh-logo-dark.svg"));
    expect(light.length).toBeGreaterThan(1000);
    expect(dark).toBe(light);
    expect(pathOf(html())).toBe(light);
  });

  it("pads the 200 x 289 figure to a centred square", () => {
    expect(master("aroh-logo.svg")).toContain('viewBox="0 0 200 289"');
    const [x, y, w, h] = AROH_MARK_VIEWBOX.split(" ").map(Number);
    expect(w).toBe(h);
    expect(h).toBe(289);
    expect(y).toBe(0);
    expect(x * -2 + 200).toBe(w);
    expect(html()).toContain(`viewBox="${AROH_MARK_VIEWBOX}"`);
  });

  it("no other source file carries a copy of the path", () => {
    const head = pathOf(master("aroh-logo.svg")).slice(0, 40);
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const e of readdirSync(dir)) {
        const full = join(dir, e);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.(tsx?|css|svg)$/.test(e) && !/\.test\.tsx?$/.test(e)) files.push(full);
      }
    };
    walk(SRC);
    const holders = files.filter((f) => readFileSync(f, "utf8").includes(head)).map((f) => relative(SRC, f).split(sep).join("/"));
    expect(holders).toEqual(["components/ArohMark.tsx"]);
  });
});

describe("the fill follows the colour mode", () => {
  it("takes each master's fill: Evergreen Ink in light mode, white in dark mode", () => {
    expect(fillOf(master("aroh-logo.svg"))).toBe("#0b2519");
    expect(fillOf(master("aroh-logo-dark.svg"))).toBe("#ffffff");
    expect(pathClass(html({ mode: "light" }))).toBe("[fill:#0b2519]");
    expect(pathClass(html({ mode: "dark" }))).toBe("[fill:#ffffff]");
    expect(pathClass(html())).toBe("[fill:#ffffff] [.light_&]:[fill:#0b2519]");
  });

  it("is decorative unless a label names it", () => {
    expect(html()).toContain('aria-hidden="true"');
    const named = html({ label: "Aroh" });
    expect(named).toContain('role="img"');
    expect(named).toContain('aria-label="Aroh"');
  });

  it("has no gradient", () => {
    expect(html()).not.toMatch(/Gradient|url\(#/);
  });
});
