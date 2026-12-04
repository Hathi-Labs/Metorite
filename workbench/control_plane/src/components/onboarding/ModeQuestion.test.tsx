import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MODE_QUESTION, ModeTiles, modeQuestionLead } from "./ModeQuestion";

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
});
