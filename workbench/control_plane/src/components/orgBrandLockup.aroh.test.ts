/**
 * The Aroh branch of BrandMark (AROH-10c, Metorite task 6047).
 *
 * Under BRAND=aroh a logo-less organization sees the lockup in the open bar
 * and the mark alone in the folded rail, and still sees its own name (D51.2).
 * A Metorite build draws neither. Fence for `OrgBrandLockup.tsx`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

async function html(brandEnv: string, orgName: string, compact: boolean) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", brandEnv);
  const { BrandMark } = await import("./OrgBrandLockup");
  return renderToStaticMarkup(
    createElement(BrandMark, { branding: null, fallbackCaption: "Control Plane", orgName, height: 24, compact }),
  );
}

afterEach(() => vi.unstubAllEnvs());

describe("BrandMark under BRAND=aroh", () => {
  it("draws the lockup beside the mark-only slot the folded rail shows", async () => {
    for (const compact of [true, false]) {
      const out = await html("aroh", "Acme Ltd", compact);
      expect(out).toContain("data-aroh-lockup");
      expect(out).toContain('data-brand-mark=""');
      expect(out).toContain('data-brand-wide=""');
      expect(out.indexOf("data-brand-mark")).toBeLessThan(out.indexOf("data-brand-wide"));
    }
  });

  // The fold hides the wide form with `display: none`. Without this name, a
  // screen reader met an unnamed home link (review of PR 4264).
  it("names the mark that stands alone in the folded rail", async () => {
    const slot = (out: string) => out.slice(out.indexOf("data-brand-mark"), out.indexOf("data-brand-wide"));
    const named = slot(await html("aroh", "Acme Ltd", true));
    expect(named).toContain('role="img"');
    expect(named).toContain('aria-label="Aroh, Acme Ltd"');
    expect(named).not.toContain("aria-hidden");
    expect(slot(await html("aroh", " ", true))).toContain('aria-label="Aroh"');
  });

  it("keeps the name of a logo-less organization (D51.2)", async () => {
    expect(await html("aroh", "Acme Ltd", true)).toContain("Acme Ltd");
    expect(await html("aroh", "  ", true)).not.toContain("truncate text-sm");
  });
});

describe("BrandMark with the default brand", () => {
  it("draws no lockup and no mark-only slot", async () => {
    const out = await html("", "Acme Ltd", true);
    expect(out).not.toContain("data-aroh-lockup");
    expect(out).not.toContain("data-brand-mark");
    expect(out).toContain("Acme Ltd");
  });
});
