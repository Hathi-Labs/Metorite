import { describe, expect, it } from "vitest";

import { homePictures } from "./OnboardingFrame";

describe("homePictures", () => {
  it("gives Aroh a light and a dark picture", () => {
    const p = homePictures("aroh");
    expect(p.light).toBe("/onboarding/aroh-home.webp");
    expect(p.dark).toBe("/onboarding/aroh-home-dark.webp");
  });

  it("gives Metorite its own picture for both modes", () => {
    const p = homePictures("metorite");
    expect(p.light).toBe("/onboarding/metorite.webp");
    expect(p.dark).toBe(p.light);
  });
});
