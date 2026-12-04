import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MODE_QUESTION, ModeTiles, modeQuestionLead, radioKeyTarget } from "./ModeQuestion";

/**
 * THEME-1 (task 4966): "Light or dark?" names the brand, and light comes
 * first. The mode rule itself is fenced in `lib/theme/defaultMode.test.ts`.
 */

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the mode question", () => {
  it("asks the owner's question", () => {
    expect(MODE_QUESTION).toBe("Light or dark?");
  });

  it("names Metorite by default, and Aroh on the Aroh brand", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(modeQuestionLead()).toContain("Metorite");
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    expect(modeQuestionLead()).toContain("Aroh");
    expect(modeQuestionLead()).not.toContain("Metorite");
  });

  it("draws light first, and marks the chosen tile as checked", () => {
    const html = renderToStaticMarkup(<ModeTiles value="light" onChange={() => {}} />);
    expect(html.indexOf('data-mode="light"')).toBeLessThan(html.indexOf('data-mode="dark"'));
    expect(html).toMatch(/aria-checked="true"[^>]*data-mode="light"|data-mode="light"[^>]*aria-checked="true"/);
    expect(html).toContain('role="radiogroup"');
  });

  it("P2-7: only the checked tile is a tab stop (roving tab index)", () => {
    const html = renderToStaticMarkup(<ModeTiles value="dark" onChange={() => {}} />);
    const tiles = html.match(/<button[^>]*>/g) ?? [];
    expect(tiles).toHaveLength(2);
    const stop = (mode: string) => tiles.find((t) => t.includes(`data-mode="${mode}"`))?.match(/tabindex="(-?\d)"/)?.[1];
    expect(stop("dark")).toBe("0");
    expect(stop("light")).toBe("-1");
  });

  it("P2-7: each arrow key moves the check, and both ends wrap", () => {
    expect(radioKeyTarget("ArrowRight", 0, 2)).toBe(1);
    expect(radioKeyTarget("ArrowDown", 0, 2)).toBe(1);
    expect(radioKeyTarget("ArrowRight", 1, 2)).toBe(0);
    expect(radioKeyTarget("ArrowLeft", 0, 2)).toBe(1);
    expect(radioKeyTarget("ArrowUp", 1, 2)).toBe(0);
    expect(radioKeyTarget("Enter", 0, 2)).toBeNull();
    expect(radioKeyTarget("ArrowRight", 0, 0)).toBeNull();
  });

  it("THEME-1c: each tile draws a picture of its own mode, hidden from a screen reader", () => {
    const html = renderToStaticMarkup(<ModeTiles value="light" onChange={() => {}} />);
    for (const mode of ["light", "dark"]) {
      const tile = html.split("<button").find((t) => t.includes(`data-mode="${mode}"`)) ?? "";
      expect(tile).toMatch(new RegExp(`aria-hidden="true"[^>]*data-mode-preview="${mode}"|data-mode-preview="${mode}"[^>]*aria-hidden="true"`));
    }
    // The picture carries no text: the label under it names the mode.
    expect(html.match(/data-mode-preview/g)).toHaveLength(2);
  });
});
