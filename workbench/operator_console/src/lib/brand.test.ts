/**
 * AROH-3 (task 4240): the console's brand words. With no `BRAND` they are
 * Metorite. With `BRAND=aroh` no word is Metorite.
 * `tests/unit/test_brand_layer.py` fences the table copy.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

// The layout loads Geist through next/font, which runs only inside a Next
// build (AROH-10b). The tests need its metadata and its markup, not its font.
vi.mock("next/font/google", () => ({ Geist: () => ({ variable: "geist-variable", className: "" }) }));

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

describe("the sidebar mark (AROH-3e, task 4689)", () => {
  async function mark(raw: string) {
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { ProductMark } = await import("@/app/ProductMark");
    return renderToStaticMarkup(createElement(ProductMark));
  }

  it("keeps the Metorite letter tile with no BRAND", async () => {
    const html = await mark("");
    expect(html).toBe('<span class="mark" aria-hidden="true">M</span>');
  });

  it("draws the Aroh figure in the text colour with BRAND=aroh", async () => {
    const html = await mark("aroh");
    expect(html).toContain("data-aroh-mark");
    expect(html).toContain('fill="currentColor"');
    expect(html).not.toMatch(/>A</);
  });

  it("copies the path of brand/aroh-logo.svg verbatim", async () => {
    const { readFileSync } = await import("node:fs");
    const { fileURLToPath } = await import("node:url");
    const master = readFileSync(fileURLToPath(new URL("../../../../brand/aroh-logo.svg", import.meta.url)), "utf8");
    const { AROH_FIGURE_PATH } = await import("@/app/ProductMark");
    expect(/\sd="([^"]+)"/.exec(master)?.[1]).toBe(AROH_FIGURE_PATH);
  });
});
