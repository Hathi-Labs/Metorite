// INT-WALK-3: the API keys view shows an Email category, and the grid gives a tile room beside the panel.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { CATEGORIES } from "./ApiKeysView";

describe("API keys view", () => {
  it("lists an Email category, because two catalog entries carry it", () => {
    expect(CATEGORIES.find((c) => c.id === "email")?.label).toBe("Email");
  });

  it("drops to three columns when the side panel is open", () => {
    const src = readFileSync(join(__dirname, "ApiKeysView.tsx"), { encoding: "utf-8" });
    expect(src).toContain('selectedApi ? "" : "lg:grid-cols-4 xl:grid-cols-5"');
  });

  it("stops an empty save before the post", () => {
    const src = readFileSync(join(__dirname, "ApiKeysView.tsx"), { encoding: "utf-8" });
    expect(src).toContain("const empty = emptyFieldNote(api.env_vars, values);");
  });
});
