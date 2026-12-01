/**
 * AROH-3 (task 4240): the console's brand words. With no `BRAND` they are
 * Metorite. With `BRAND=aroh` no word is Metorite.
 * `tests/unit/test_brand_layer.py` fences the table copy.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

async function words(raw: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  const { metadata } = await import("@/app/layout");
  const { statusHelp } = await import("@/lib/format");
  return JSON.stringify([metadata, statusHelp("trial")]);
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the console's brand words", () => {
  it("with no BRAND, are the Metorite words of before", async () => {
    const text = await words("");
    expect(text).toContain("Metorite Operator Console");
    expect(text).toContain("Trying Metorite for free.");
    expect(text).not.toMatch(/\bAroh\b/);
  }, 30_000);

  it("with BRAND=aroh, never say Metorite", async () => {
    const text = await words("aroh");
    expect(text).toContain("Aroh Operator Console");
    expect(text).not.toContain("Metorite");
  }, 30_000);
});

describe("the brand attribute (AROH-3d, task 4568)", () => {
  it("is absent for Metorite, so the console's <html> does not change", async () => {
    const { brandAttributes, brandFor } = await import("@/lib/brand");
    for (const raw of ["", "metorite", "dewin"]) expect(brandAttributes(brandFor(raw))).toEqual({});
    expect(brandAttributes(brandFor("aroh"))).toEqual({ "data-brand": "aroh" });
  });
});
