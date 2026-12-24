import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("aProduct", () => {
  it.each([
    ["", "a Metorite"],
    ["aroh", "an Aroh"],
  ])("with BRAND=%j reads %j", async (raw, want) => {
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
    const { aProduct } = await import("./brandArticle");
    expect(aProduct()).toBe(want);
  });
});
