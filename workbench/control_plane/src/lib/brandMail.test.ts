/** AROH-3b (task 4244): the words of the sign-in code and invite mail. */
import { afterEach, describe, expect, it, vi } from "vitest";

async function words(raw: string): Promise<string> {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  const { otpEmail } = await import("./emailOtp");
  const { inviteEmail } = await import("./inviteEmail");
  return JSON.stringify([otpEmail("123456"), inviteEmail("Acme", "https://x.example/signin")]);
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the mail words", () => {
  it("with no BRAND, say Metorite and never Aroh", async () => {
    const text = await words("");
    expect(text).toContain("Your Metorite sign-in code");
    expect(text).toContain("added to Acme on Metorite");
    expect(text).not.toMatch(/Aroh/);
  });

  it("with BRAND=aroh, say Aroh and never Metorite", async () => {
    const text = await words("aroh");
    expect(text).toContain("Your Aroh sign-in code");
    expect(text).toContain("added to Acme on Aroh");
    expect(text).not.toMatch(/Metorite/);
  });
});
