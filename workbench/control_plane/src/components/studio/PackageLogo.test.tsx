// STU-LOGO (task 5588): the logo of an app is the picture when it has a stamp, and the tile when it has none.
// Mutation: draw the picture with no stamp, and the first test fails. Drop the `size-*` box, and the third fails.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { logoUrl, refusalText } from "@/lib/studio/logoApi";
import { PackageLogo } from "./PackageLogo";

const PKG = "6f1f7a3e-2b0f-4f43-a3a5-0d3f8f6f9c11";
const STAMP = "0123456789ab";
const html = (props: Partial<Parameters<typeof PackageLogo>[0]> = {}) =>
  renderToStaticMarkup(createElement(PackageLogo, { pkg: PKG, name: "Purchase tracker", ...props }));

describe("PackageLogo", () => {
  it("draws the icon tile for an app with no logo", () => {
    const out = html();
    expect(out).toContain("data-package-logo-fallback");
    expect(out).not.toContain("<img");
  });
  it("draws the picture, with its stamp in the URL, for an app with a logo", () => {
    const out = html({ stamp: STAMP });
    expect(out).toContain("<img");
    expect(out).toContain(`/api/studio/packages/${PKG}/logo?size=64&amp;v=${STAMP}`);
    expect(out).toContain('alt="Purchase tracker logo"');
  });
  it("takes the 256 px picture for the large size", () => {
    expect(html({ stamp: STAMP, size: "lg" })).toContain("size=256");
  });
  it("reserves its space, so a slow load moves nothing", () => {
    const out = html({ stamp: STAMP, size: "md" });
    expect(out).toMatch(/width="36"/);
    expect(out).toMatch(/height="36"/);
  });
  it("lets a surface keep its own tile colours", () => {
    expect(html({ tile: "bg-secondary text-primary" })).toContain("bg-secondary text-primary");
  });
  it("refuses a stamp that is no 12-digit stamp", () => {
    expect(logoUrl(PKG, "https://x.test/a.png")).toBeNull();
    expect(html({ stamp: "https://x.test/a.png" })).not.toContain("<img");
  });
  it("is the one logo that the card and the bar draw, and names no colour", () => {
    const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
    expect(read("../../app/studio/components/AppsGallery.tsx")).toContain("<PackageLogo");
    expect(read("./LogoMenu.tsx")).toContain("<PackageLogo");
    expect(read("./PackageLogo.tsx")).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:bg|text|border)-(?:sky|red|blue|green)-\d/i);
  });
  it("the library card draws the logo, the two-line name and the purpose only on the code-first fact (STU-LAND)", () => {
    // Mutation: draw the logo, the purpose or the wrapped name with the fact off -> red. Off, the card is main's.
    const gallery = readFileSync(new URL("../../app/studio/components/AppsGallery.tsx", import.meta.url), "utf8");
    const card = gallery.slice(gallery.indexOf("function PackageCard("), gallery.indexOf("{/* A package has no duplicate route"));
    expect(card).toContain("const codeFirst = useStudioCodeFirstOn();");
    expect(card).toMatch(/\{codeFirst \? \(\s*<PackageLogo /);
    expect(card).toMatch(/<Icon name="Boxes" className="w-4 h-4 text-primary" \/>/);
    expect(card).toMatch(/<h3 className="text-sm font-semibold text-foreground truncate">\{card\.name\}<\/h3>/);
    expect(card).toMatch(/\{codeFirst \? \(\s*<p data-package-purpose/);
  });
});

describe("the sentence of a refusal", () => {
  it("reads the message of the detail, else a plain detail, else the fallback", () => {
    expect(refusalText({ detail: { message: "Out of credits." } })).toBe("Out of credits.");
    expect(refusalText({ detail: "Not found" })).toBe("Not found");
    expect(refusalText({})).toContain("could not be made");
  });
});
