/**
 * The signup-off page in an Aroh build (task 6142, AROH-11d task 6222).
 *
 * This test RENDERS the page. Aroh is Metorite with a skin (task 6217): an
 * Aroh build draws the page of Metorite, with the same words and acts. Only
 * the brand name differs. The refresh flag alone picks the frame or the card.
 *
 * Task 6341: an Aroh build adds two acts, "Back to start", a link to `/`,
 * and "Sign out". The default brand keeps the page with no act (Ishaan,
 * 2026-12-16: the new onboarding is Aroh only).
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

/** The text of each link and button, in order. */
const acts = (html: string) =>
  [...html.matchAll(/<(a|button)\b[^>]*>([\s\S]*?)<\/\1>/g)].map((m) => m[2].replace(/<[^>]*>/g, "").trim());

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
    // Metorite keeps the page with no act. Aroh adds two, and nothing else.
    expect(metorite).not.toMatch(/<(a|button)\b/);
    expect(acts(aroh)).toEqual(["Back to start", "Sign out"]);
    const withoutActs = aroh.replace(/<div class="mt-6"><div data-signup-off-acts[\s\S]*$/, "");
    expect(withoutActs.replaceAll("Aroh", "Metorite")).toBe(metorite.replace(/<\/div><\/div>$/, ""));
    expect(aroh).toMatch(/<a [^>]*href="\/"[^>]*>[\s\S]*?Back to start/);
  });

  it("with the refresh flag on: the same frame page in both brands, and the acts in Aroh only", async () => {
    // The Aroh test stack and app.aroh.si build with the flag on
    // (`deploy/gcp/env/workbench.env.local.template`), so this is the page that Aroh ships.
    vi.resetModules();
    vi.doMock("@/lib/designRefresh", async (original) => ({
      ...(await original<typeof import("@/lib/designRefresh")>()),
      DESIGN_REFRESH: true,
      onboardingFrameOn: () => true,
    }));
    const { default: FramedSignUp } = await import("./page");
    const render = async (brand: "" | "aroh") => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
      vi.stubEnv("SELF_SERVE_SIGNUP_ENABLED", "");
      return renderToStaticMarkup(await FramedSignUp());
    };
    const metorite = await render("");
    const aroh = await render("aroh");
    expect(headingOf(aroh)).toBe("Signup is off here");
    expect(headingOf(metorite)).toBe("Signup is off here");
    expect(aroh).toContain('class="rf-frame');
    expect(aroh).not.toContain("data-onboarding-notice");
    expect(acts(aroh)).toEqual(["Back to start", "Sign out"]);
    expect(aroh).toMatch(/<a [^>]*href="\/"[^>]*>[\s\S]*?Back to start/);
    // In the frame, "Back to start" is the one main act.
    expect(aroh.match(/data-variant="primary"/g)?.length ?? 0).toBe(1);
    // Metorite keeps the frame page with no act, as on main.
    expect(metorite).not.toMatch(/<(a|button)\b/);
    vi.doUnmock("@/lib/designRefresh");
  });
});
