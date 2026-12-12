/**
 * The signup-off page in an Aroh build (task 6142, AROH-11d task 6222).
 *
 * This test RENDERS the page. Aroh is Metorite with a skin (task 6217): an
 * Aroh build draws the page of Metorite, with the same words and acts. Only
 * the brand name differs. The refresh flag alone picks the frame or the card.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

// A signed-in member reaches the page. The page reads no other request state.
vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    throw new Error(`redirect ${to}`);
  },
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signup",
}));
vi.mock("next-auth/react", () => ({
  signIn: () => undefined,
  signOut: () => undefined,
  useSession: () => ({ data: { user: { email: "dana@example.com" } }, status: "authenticated" }),
}));
vi.mock("@/lib/gateway", () => ({
  currentIdentity: async () => ({ email: "dana@example.com" }),
}));

import SignUp from "./page";

/** Renders the page with self-serve signup off, under the given brand. */
async function signupOffPage(brand: "" | "aroh"): Promise<string> {
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
  vi.stubEnv("SELF_SERVE_SIGNUP_ENABLED", "");
  return renderToStaticMarkup(await SignUp());
}

const headingOf = (html: string) => html.split(/<h1\b[^>]*>/)[1]?.split("</h1>")[0] ?? "";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the signup-off page", () => {
  it("Metorite: the card of before, with no Aroh class", async () => {
    const html = await signupOffPage("");
    expect(headingOf(html)).toBe("Self-serve signup is turned off here");
    expect(html).not.toContain("ao-");
    expect(html).not.toContain("data-onboarding-notice");
  });

  it("Aroh: the page of Metorite, with only the product name changed", async () => {
    const metorite = await signupOffPage("");
    const aroh = await signupOffPage("aroh");
    expect(aroh).toContain("If your company already uses Aroh");
    expect(aroh.replaceAll("Aroh", "Metorite")).toBe(metorite);
    // No act leads back to the start page: the page has no act, as in Metorite.
    expect(aroh).not.toContain("Back to start");
    expect(aroh).not.toMatch(/<(a|button)\b/);
  });
});
