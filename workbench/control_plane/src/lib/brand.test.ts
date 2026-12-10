/**
 * AROH-3 (task 4240): the brand layer. With no `BRAND`, every public word is
 * Metorite and none is Aroh. With `BRAND=aroh`, no public word is Metorite.
 * `tests/unit/test_brand_layer.py` fences the table copy and the source of
 * the listed screens. This file fences what those screens render.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { brandFor, brandKey } from "./brand";

// The root layout loads its fonts through next/font, which only runs in a
// Next build. The test needs its metadata, not its fonts.
vi.mock("next/font/google", () => {
  const font = () => ({ variable: "", className: "" });
  return { Geist: font, Geist_Mono: font, Inter: font, Source_Serif_4: font, DM_Sans: font };
});

async function words(raw: string | undefined) {
  vi.resetModules();
  if (raw === undefined) vi.stubEnv("NEXT_PUBLIC_BRAND", "");
  else vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  const { COPY } = await import("@/lib/shell/UpdateNotice");
  const { APPROVED_COPY } = await import("@/app/oauth/approved/view");
  const { SCOPE_COPY } = await import("@/app/connect/authorize/consent");
  const manifest = (await import("@/app/manifest")).default;
  const { metadata } = await import("@/app/layout");
  const { signInErrorMessage } = await import("@/app/signin/errorCopy");
  const { ProductMark } = await import("@/components/ProductMark");
  return JSON.stringify([
    COPY,
    APPROVED_COPY,
    SCOPE_COPY,
    manifest(),
    metadata,
    signInErrorMessage("InvalidTeamSize"),
    renderToStaticMarkup(createElement(ProductMark, { size: 14 })),
  ]);
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("brandKey", () => {
  it("reads empty, unknown and Metorite values as Metorite", () => {
    for (const raw of [undefined, null, "", " ", "metorite", "Metorite", "arohh", "dewin"]) {
      expect(brandKey(raw)).toBe("metorite");
    }
  });
  it("reads aroh in any case", () => {
    expect(brandKey(" AROH ")).toBe("aroh");
    expect(brandFor("aroh").legal_name).toBe("Dewin");
  });
});

describe("the public words", () => {
  it("with no BRAND, say Metorite and never Aroh, and draw the comet", async () => {
    const text = await words(undefined);
    expect(text).toContain("Metorite is updating");
    expect(text).toContain("Metorite, the AI company operating system.");
    expect(text).toContain("data-metorite-mark");
    expect(text).not.toMatch(/\bAroh\b|data-aroh-mark/);
  }, 30_000);

  it("with BRAND=aroh, say Aroh and never Metorite, and draw no comet", async () => {
    const text = await words("aroh");
    expect(text).toContain("Aroh is updating");
    expect(text).toContain("data-aroh-mark");
    expect(text).not.toMatch(/Metorite|data-metorite-mark/);
  }, 30_000);
});
