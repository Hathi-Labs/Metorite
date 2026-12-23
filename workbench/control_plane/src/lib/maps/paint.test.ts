/**
 * The colour of a point (`paint.ts`). CRX 11d lets a caller pass the hue name of its stage
 * (`green`) as the value of a `status` colour. The Studio path passes a stage TYPE or a stage
 * name, and its colour must not move.
 */
import { describe, expect, it } from "vitest";

import { contrast, mapPalette, mix, parseColor, pointColor } from "./paint";
import type { MapToken } from "./types";

const TOKENS: Record<string, string> = {
  background: "#ffffff", foreground: "#111111", card: "#fafafa", "muted-foreground": "#777777", border: "#dddddd",
  primary: "#0a84ff", info: "#0000ee", success: "#00aa00", warning: "#ddaa00", destructive: "#cc0000", violet: "#8800cc",
  "cat-1": "#101010", "cat-2": "#202020", "cat-3": "#303030", "cat-4": "#404040", "cat-5": "#505050", "cat-6": "#606060", "cat-7": "#707070", "cat-8": "#808080",
};
const palette = mapPalette((n: MapToken) => TOKENS[n]);
const colour = (value: string) => pointColor({ id: "a", lat: 1, lng: 1, props: { k: value } }, { key: "k", scale: "status" }, palette);

describe("the status colour of a point", () => {
  it("is unchanged for a stage type and a stage name (the Studio path)", () => {
    expect(colour("won")).toBe(TOKENS.success);
    expect(colour("lost")).toBe(TOKENS.destructive);
    expect(colour("Closed Won")).toBe(TOKENS.success);
  });
  it("takes a hue name from the stage colour of the CRM", () => {
    expect(colour("green")).toBe(TOKENS.success);
    expect(colour("red")).toBe(TOKENS.destructive);
    expect(colour("amber")).toBe(TOKENS.warning);
    expect(colour("blue")).toBe(TOKENS.info);
    expect(colour("violet")).toBe(TOKENS.violet);
    expect(colour("gray")).toBe(TOKENS["muted-foreground"]);
  });
});

describe("the contrast of the region ramp (task 6429)", () => {
  const LIGHT_LAND = parseColor("#f5f4f0")!; // the `earth` fill of styles/light.json
  const DARK_LAND = parseColor("#1f1f1f")!; // the `earth` fill of styles/dark.json
  const DARK_TOKENS: Record<string, string> = { ...TOKENS, background: "#111111", foreground: "#f5f5f5", card: "#1f1f1f" };
  const ratios = (p: ReturnType<typeof mapPalette>, land: NonNullable<ReturnType<typeof parseColor>>) =>
    p.regionRamp.map((c) => contrast(parseColor(c)!, land));

  it("light mode: the weakest step is at least 1.5:1 against the land, and each step is stronger than the last", () => {
    const p = mapPalette((n: MapToken) => TOKENS[n]);
    const r = ratios(p, LIGHT_LAND);
    expect(Math.min(...r)).toBeGreaterThanOrEqual(1.5);
    for (let i = 1; i < r.length; i++) expect(r[i]).toBeGreaterThan(r[i - 1]);
    // The fill is drawn at 0.85 opacity, so the colour on screen is a little weaker.
    const drawn = p.regionRamp.map((c) => contrast(mix(LIGHT_LAND, parseColor(c)!, 0.85), LIGHT_LAND));
    expect(Math.min(...drawn)).toBeGreaterThanOrEqual(1.35);
    expect(p.regionEdge).not.toBeNull();
  });

  it("dark mode keeps its ramp and its contrast, and draws no edge", () => {
    const p = mapPalette((n: MapToken) => DARK_TOKENS[n]);
    expect(p.regionEdge).toBeNull();
    expect(p.mode).toBe("dark");
    expect(Math.max(...ratios(p, DARK_LAND))).toBeGreaterThan(12);
    expect(p.regionRamp[0]).toBe("#cbe1f7");
  });
});
