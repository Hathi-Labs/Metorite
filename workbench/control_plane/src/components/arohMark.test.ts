/**
 * The Aroh mark (AROH-9, Metorite task 5940) and its lockup (AROH-10c, task 6047).
 *
 * These checks fail on the wrong builds that look right:
 *   1. A figure path that drifted from `brand/`, or a second copy of it.
 *   2. A fill that ignores the colour mode, or the wrong master's.
 *   3. A viewBox that squashes or crops the mark in the square box.
 *   4. A gradient that two marks on one page share, so one hides the other's.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ArohLockup } from "./ArohLockup";
import { AROH_GRADIENT_STOPS, AROH_MARK_VIEWBOX, ArohMark } from "./ArohMark";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const BRAND = fileURLToPath(new URL("../../../../brand/", import.meta.url));
const master = (name: string) => readFileSync(join(BRAND, name), "utf8");

const pathOf = (svg: string) => (/<path\b[^>]*\sd="([^"]+)"/.exec(svg)?.[1] ?? "").trim();
const fillOf = (svg: string) => /<path\b[^>]*\sfill="([^"]+)"/.exec(svg)?.[1].toLowerCase() ?? "";
const pathsOf = (out: string) => [...out.matchAll(/<path\b[^>]*>/g)].map((m) => m[0]);
const classOf = (tag: string) => (/class="([^"]*)"/.exec(tag)?.[1] ?? "").replace(/&amp;/g, "&");
const html = (props: Parameters<typeof ArohMark>[0] = {}) => renderToStaticMarkup(createElement(ArohMark, props));

describe("the mark is the brand master's, once", () => {
  it("draws the path of both masters, verbatim", () => {
    const light = pathOf(master("aroh-logo.svg"));
    const dark = pathOf(master("aroh-logo-dark.svg"));
    expect(light.length).toBeGreaterThan(1000);
    expect(dark).toBe(light);
    expect(pathsOf(html()).length).toBeGreaterThan(0);
    for (const tag of pathsOf(html())) expect(/\sd="([^"]+)"/.exec(tag)?.[1]).toBe(light);
  });

  it("pads the 264 x 260 mark to a centred square", () => {
    expect(master("aroh-logo.svg")).toContain('viewBox="658 410 264 260"');
    const [x, y, w, h] = AROH_MARK_VIEWBOX.split(" ").map(Number);
    expect(w).toBe(h);
    expect(x).toBe(658);
    expect(y).toBe(410 - (w - 260) / 2);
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

  it("takes the gradient stops of the light master, in order", () => {
    const stops = [...master("aroh-logo.svg").matchAll(/<stop offset="([\d.]+)" stop-color="(#[0-9a-fA-F]{6})"\/>/g)].map(
      (m) => [Number(m[1]), m[2].toLowerCase()],
    );
    expect(stops.length).toBe(AROH_GRADIENT_STOPS.length);
    expect(AROH_GRADIENT_STOPS.map(([o, c]) => [o, c])).toEqual(stops);
  });
});

describe("the fill follows the colour mode", () => {
  it("takes each master's fill: the gradient in light mode, white in dark mode", () => {
    expect(fillOf(master("aroh-logo.svg"))).toMatch(/^url\(#/);
    expect(fillOf(master("aroh-logo-dark.svg"))).toBe("#ffffff");
    const light = pathsOf(html({ mode: "light" }));
    expect(light).toHaveLength(1);
    expect(fillOf(light[0])).toMatch(/^url\(#aroh-g-/);
    const dark = pathsOf(html({ mode: "dark" }));
    expect(dark).toHaveLength(1);
    expect(fillOf(dark[0])).toBe("#ffffff");
  });

  it("in auto mode draws both, and the page's .light class swaps them", () => {
    const [white, gradient] = pathsOf(html());
    expect(fillOf(white)).toBe("#ffffff");
    expect(classOf(white)).toBe("[.light_&]:hidden");
    expect(fillOf(gradient)).toMatch(/^url\(#aroh-g-/);
    expect(classOf(gradient)).toBe("hidden [.light_&]:inline");
  });

  it("gives each mark its own gradient id", () => {
    const two = renderToStaticMarkup(createElement("div", null, createElement(ArohMark), createElement(ArohMark)));
    const ids = [...two.matchAll(/<linearGradient id="([^"]+)"/g)].map((m) => m[1]);
    expect(ids).toHaveLength(2);
    expect(new Set(ids).size).toBe(2);
  });

  it("is decorative unless a label names it", () => {
    expect(html()).toContain('aria-hidden="true"');
    const named = html({ label: "Aroh" });
    expect(named).toContain('role="img"');
    expect(named).toContain('aria-label="Aroh"');
  });
});

describe("the lockup (AROH-10c, task 6047)", () => {
  const lockup = (props: Parameters<typeof ArohLockup>[0] = {}) => renderToStaticMarkup(createElement(ArohLockup, props));
  const dOf = (svg: string) => [...svg.matchAll(/<path\b[^>]*\sd="([^"]+)"/g)].map((m) => m[1].trim());

  it("draws the mark and the word of the two lockup masters, verbatim", () => {
    const light = dOf(master("aroh-lockup.svg"));
    const dark = dOf(master("aroh-lockup-dark.svg"));
    expect(light).toHaveLength(2);
    expect(dark).toEqual(light);
    expect(light[0]).toBe(pathOf(master("aroh-logo.svg")));
    for (const mode of ["light", "dark"] as const) expect(dOf(lockup({ mode }))).toEqual(light);
  });

  it("scales the word about the master's visual centre, in a box that keeps its ratio", () => {
    expect(master("aroh-lockup.svg")).toContain('viewBox="658 410 595.438 260"');
    // The word is scaled about the x-height centre (task 6047), so the box is wider than the master's.
    expect(lockup({ height: 26 })).toContain('viewBox="658 410 712 260"');
    expect(lockup({ height: 26 })).toContain('width="71"');
    expect(lockup()).toContain('transform="matrix(1.37 0 0 1.37 -345.6 -199.53)"');
  });

  it("keeps the scaled word inside the box, with the x-height band on the mark's centre", () => {
    // Master units: the word spans x 965.72 to 1251.44, the "h" top is y 444.93,
    // the x-height band is y 495.61 to 584.0, and the mark's centre is y 540.
    const [k, , , , tx, ty] = / transform="matrix\(([^)]+)\)"/.exec(lockup())![1].split(" ").map(Number);
    const [x0, y0, w, h] = /viewBox="([^"]+)"/.exec(lockup())![1].split(" ").map(Number);
    expect(k * 1251.44 + tx).toBeLessThan(x0 + w);
    expect(k * 444.93 + ty).toBeGreaterThanOrEqual(y0);
    expect(k * 585.61 + ty).toBeLessThan(y0 + h);
    expect(Math.abs(k * (495.61 + 584.0) / 2 + ty - 540)).toBeLessThan(0.5);
  });

  it("is white in dark mode, gradient with an ink word in light mode, and unique per copy", () => {
    expect(lockup({ mode: "dark" })).not.toContain("url(#");
    expect(lockup({ mode: "light" })).toMatch(/fill="url\(#aroh-lg-/);
    const two = renderToStaticMarkup(createElement("div", null, createElement(ArohLockup), createElement(ArohLockup)));
    const ids = [...two.matchAll(/<linearGradient id="([^"]+)"/g)].map((m) => m[1]);
    expect(ids).toHaveLength(2);
    expect(new Set(ids).size).toBe(2);
  });

  it("is named only when it has a label", () => {
    expect(lockup()).toContain('aria-hidden="true"');
    expect(lockup({ label: "aroh" })).toContain('aria-label="aroh"');
  });
});
