/**
 * The signup-off page in an Aroh build (task 6142, `aroh_look.md` §8.3).
 *
 * This test RENDERS the page. A source regex only held the order of the
 * branches in `SignupOff` before. The Aroh branch must come before the branch
 * of the onboarding frame: in an Aroh build `onboardingFrameOn()` is true too,
 * so with the two branches swapped the page gets the heading "Signup is off
 * here" and loses its notice and its act. This test then fails.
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
  it("Aroh: the title of the page, then the notice, then one act", async () => {
    const html = await signupOffPage("aroh");
    expect(html).toContain('data-aroh-onboarding="welcome"');
    expect(headingOf(html)).toBe("Create your organization");
    // The fact is a notice in the card, not the heading.
    const card = html.split('class="ao-card"')[1] ?? "";
    const notice = card.indexOf("data-onboarding-notice");
    expect(notice).toBeGreaterThan(-1);
    expect(card).toContain("Signup is off here. Ask your admin to invite you, then sign in.");
    // One act after the notice: it goes back to the start page.
    const act = card.indexOf('href="/"');
    expect(act).toBeGreaterThan(notice);
    expect(card.match(/\bao-act(?![-\w])/g)?.length).toBe(1);
    expect(card).toContain("Back to start");
  });

  it("Metorite: the card of before, with no Aroh class", async () => {
    const html = await signupOffPage("");
    expect(headingOf(html)).toBe("Self-serve signup is turned off here");
    expect(html).not.toContain("ao-");
    expect(html).not.toContain("data-onboarding-notice");
  });
});
