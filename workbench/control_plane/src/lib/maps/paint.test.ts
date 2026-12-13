/**
 * The colour of a point (`paint.ts`). CRX 11d lets a caller pass the hue name of its stage
 * (`green`) as the value of a `status` colour. The Studio path passes a stage TYPE or a stage
 * name, and its colour must not move.
 */
import { describe, expect, it } from "vitest";

import { mapPalette, pointColor } from "./paint";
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
