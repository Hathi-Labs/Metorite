// One console, two brands (operator_console_redesign.md §4.5).
//
// The two brands share every screen. Only words, the theme layer and the sample
// data differ. A file that reads the brand is on this list with its reason, so
// a brand fork is a choice that a reviewer sees.

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { code, files, rel } from "./walk.testkit";

// Each brand has its own first theme, so this one button differs by design.
vi.mock("../app/ui/ThemeToggle", () => ({ default: () => null }));
vi.mock("next/navigation", () => ({ usePathname: () => "/ai", useRouter: () => ({}) }));

const READS_BRAND: Record<string, string> = {
  "lib/brand.ts": "the table of the brands",
  "lib/theme.ts": "the default theme of a brand",
  "lib/format.ts": "the product name in a sentence",
  "lib/seatAssign.ts": "the first seat of a member on the Aroh sign-in",
  "lib/seatTiers.ts": "the product name of the base tier",
  "lib/makeOwner.ts": "WS-31 make-owner is an act of the Aroh sign-in",
  "app/layout.tsx": "the page title and the brand attribute",
  "app/ProductMark.tsx": "the logo",
  "app/ui/Sidebar.tsx": "the product name beside the logo",
  "app/NewCustomer.tsx": "the sign-in address of a new customer",
  "app/customers/[slug]/HeadActs.tsx": "the product name, for the Core plan",
  "app/customers/[slug]/People.tsx": "make-owner and a seat for a new address are acts of the Aroh sign-in",
  "app/forms/CloseForm.tsx": "the address of a public form, as an example",
  "app/login/page.tsx": "the sign-in address of the customers",
  "app/login/SignIn.tsx": "the product name beside the logo",
  "app/api/operator/seats/route.ts": "the seat plans of this brand",
  "app/api/operator/members/make-owner/route.ts": "WS-31 make-owner is an act of the Aroh sign-in",
};

const all = [...files("app", /\.tsx?$/), ...files("lib", /\.tsx?$/)];
const BRANDED = /from\s*["'][^"']*\/brand["']|import\(\s*["'][^"']*\/brand["']|NEXT_PUBLIC_BRAND|data-brand|[=!]==?\s*["'](aroh|metorite)["']|DEFAULT_THEME\s*[=!]==?|[=!]==?\s*DEFAULT_THEME/;

describe("the brand is read in few places", () => {
  it("🔴 no other file reads it", () => {
    const readers = all.filter((f) => BRANDED.test(code(f))).map(rel);
    expect(readers.sort()).toEqual(Object.keys(READS_BRAND).sort());
  });

  it("no file, folder or style is of one brand", () => {
    for (const f of [...all, ...files("app", /\.css$/)]) expect(rel(f)).not.toMatch(/aroh|metorite/i);
    for (const f of files("app", /\.css$/)) {
      const css = code(f).replace(/\r/g, "");
      if (rel(f) !== "app/globals.css") expect(css, rel(f)).not.toMatch(/data-brand|--aroh/);
    }
  });
});

describe("both brands draw one menu", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });
  const menu = async (brand: string) => {
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
    const { default: Sidebar } = await import("../app/ui/Sidebar");
    return renderToStaticMarkup(createElement(Sidebar));
  };

  it("🔴 the same entries, icons and controls, letter for letter", async () => {
    const [m, a] = [await menu("metorite"), await menu("aroh")];
    expect(m).toContain("Metorite");
    expect(a).toContain("Aroh");
    // After the first link, which holds the logo and the name, nothing differs.
    const rest = (html: string) => html.slice(html.indexOf("</a>"));
    expect(rest(m)).toBe(rest(a));
    expect(rest(m).match(/<a /g)).toHaveLength(4);
  });
});
