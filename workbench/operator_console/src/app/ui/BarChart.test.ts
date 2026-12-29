// The full colour of a bar means "today, not complete" on each chart.

import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BarChart } from "./BarChart";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf-8");
const CALLERS = ["../customers/[slug]/Overview.tsx", "../customers/[slug]/RealUse.tsx", "../customers/[slug]/Usage.tsx", "../money/page.tsx"];

describe("the bar of today", () => {
  it("🔴 has the class now, and no other bar has it", () => {
    const bars = ["2026-12-27", "2026-12-28"].map((key) => ({ key, label: key, value: 3, tip: key }));
    const draw = (today: string) => renderToStaticMarkup(createElement(BarChart, { name: "n", bars, today, format: String }));
    expect(draw("2026-12-28").match(/<i class="[^"]*now/g)).toHaveLength(1);
    expect(draw("2026-12-29")).not.toMatch(/<i class="[^"]*now/);
  });
  it("🔴 the styles give the full colour to that class and to a bar under the pointer only", () => {
    const css = read("./ui.module.css").replace(/\/\*[\s\S]*?\*\//g, "");
    const full = [...css.matchAll(/([^{}]+)\{[^{}]*background:\s*(?:var\(--accent\)|Highlight)[^{}]*\}/g)]
      .flatMap((m) => m[1].split(","))
      .map((x) => x.trim())
      .filter((x) => /\.(slot|bars|now)\b/.test(x))
      .map((x) => x.replace("i.now", ".now"));
    expect([...new Set(full)].sort()).toEqual([".slot .now", ".slot:hover i"]);
  });
  it("🔴 each chart takes today from the India clock of the page", () => {
    for (const path of CALLERS) {
      const code = read(path);
      const given = code.match(/<BarChart[\s\S]*?today=\{([^}]+)\}/)?.[1];
      const value = given === "today" ? code.match(/const today(?:: string)? = ([^;]+);/)?.[1] : given;
      expect(value, path).toBe("todayIst(now)");
      expect(code.match(/<BarChart/g), path).toHaveLength(1);
    }
  });
});
