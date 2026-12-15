/**
 * "Start my company" and the signup flag (tasks 6206, 6232, and 6341).
 *
 * Task 6341 (2026-12-15) changed the rule. A real prospect got stuck on a
 * screen whose way to start a company was hidden. Now:
 *
 * - The screen hides "Start my company" only when `GET /api/signup/status`
 *   says, in so many words, that signup is off.
 * - On any error, the card shows. The `/signup` page itself says so when
 *   signup is off.
 * - While the answer waits, the card is an invisible placeholder of the same
 *   size, with no link and a disabled act. So nothing draws and then vanishes
 *   under the cursor (review of task 6341).
 * - With signup off, "Copy a message for your admin" is the main act, so the
 *   view still has one.
 * - No brand check (task 6217: Aroh is Metorite with a skin).
 */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null }), signOut: vi.fn() }));
vi.mock("@/components/AccountSwitcher", () => ({ OrglessAccounts: () => null }));

import { NoMembership, NoMembershipActs } from "./NoMembership";
import { SIGNUP_PENDING, SIGNUP_STATUS_PATH, offersSignup, readSignupOpen } from "@/lib/signupStatus";
import { readFileSync } from "node:fs";

const CREATE = /<a [^>]*href="\/signup"[^>]*>[\s\S]*?Create my company/;
const noop = async () => {};

afterEach(() => vi.unstubAllEnvs());

describe("Start my company follows the signup flag (tasks 6206, 6232, 6341)", () => {
  it("is absent with signup off and present with signup on", () => {
    const off = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup="hide" />);
    const on = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup="show" />);
    expect(off).not.toMatch(CREATE);
    expect(off).not.toContain('href="/signup"');
    expect(off).not.toContain("Start my company");
    expect(on).toMatch(CREATE);
    // The acts that still work stay, in both.
    for (const html of [off, on]) {
      for (const act of ["Not you?", "Copy a message for your admin", "Sign out", "I was invited — check again"]) {
        expect(html, act).toContain(act);
      }
    }
  });

  it("with signup off, the copy act is the main act, so the view keeps one", () => {
    const off = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup="hide" />);
    const on = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup="show" />);
    const mainOf = (html: string) =>
      [...html.matchAll(/<(?:button|a)\b[^>]*data-variant="primary"[^>]*>([\s\S]*?)<\/(?:button|a)>/g)].map((m) =>
        m[1].replace(/<[^>]*>/g, "").trim(),
      );
    expect(mainOf(on)).toEqual(["Create my company"]);
    expect(mainOf(off)).toEqual(["Copy a message for your admin"]);
  });

  it("while the answer waits, Start is a same-size placeholder with no link", () => {
    const html = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup="pending" />);
    const on = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup="show" />);
    expect(html).not.toMatch(CREATE);
    expect(html).not.toContain('href="/signup"');
    // The place is kept: the same two-column grid and the same card, drawn
    // invisible and hidden from assistive tech, with the act disabled.
    expect(html).toMatch(/<div aria-busy="true" class="[^"]*sm:grid-cols-2/);
    expect(html).toMatch(/<div data-signup-start="pending" aria-hidden="true" class="invisible h-full">/);
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>[\s\S]*?Create my company/);
    expect(on).toContain('data-signup-start="ready"');
    expect(on).not.toContain("aria-busy");
    // Join keeps its look, so it does not change when Start appears.
    const joinOf = (h: string) => h.slice(h.indexOf("Join my company"));
    expect(joinOf(html)).toBe(joinOf(on));
  });

  for (const brand of ["", "aroh"]) {
    it(`brand "${brand || "default"}": before the server answers, the screen holds the placeholder`, () => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
      // The first render has no answer yet (an effect asks).
      const html = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={noop} />);
      expect(html).toContain('data-signup-start="pending"');
      expect(html).not.toMatch(CREATE);
      expect(html).toContain("Not you?");
      expect(html).toContain("I was invited — check again");
    });
  }
});

describe("offersSignup: the one rule from the answer to the act", () => {
  it("hides the card only on an explicit off, and holds its place while it waits", () => {
    expect(offersSignup(true)).toBe("show");
    expect(offersSignup(false)).toBe("hide");
    // No answer (an error) still shows the card (task 6341).
    expect(offersSignup(null)).toBe("show");
    expect(offersSignup(SIGNUP_PENDING)).toBe("pending");
  });

  it("NoMembership passes the hook's answer through offersSignup, with no brand check", () => {
    // The verifier of task 6206 proved that a wrong wiring passed every render
    // test, because a static render never runs the effect. This pins the
    // wiring to the rule tested above.
    const src = readFileSync(new URL("./NoMembership.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/const signupOpen = useSignupOpen\(\);/);
    expect(src).toMatch(/offerSignup=\{offersSignup\(signupOpen\)\}/);
    expect(src.match(/offerSignup=/g)?.length).toBe(1);
    expect(src).not.toContain("arohLook");
    const lib = readFileSync(new URL("../../lib/signupStatus.ts", import.meta.url), "utf8");
    expect(lib).not.toMatch(/aroh/i);
  });
});

describe("readSignupOpen: open, off, or no answer", () => {
  const answer = (status: number, body: unknown) =>
    (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

  it("reads off only from a 200 with open === false, and no answer from anything odd", async () => {
    expect(await readSignupOpen(answer(200, { open: true }))).toBe(true);
    expect(await readSignupOpen(answer(200, { open: false }))).toBe(false);
    expect(await readSignupOpen(answer(200, { open: "true" }))).toBe(null);
    expect(await readSignupOpen(answer(200, null))).toBe(null);
    expect(await readSignupOpen(answer(401, { open: false }))).toBe(null);
    expect(await readSignupOpen(answer(500, {}))).toBe(null);
    const broken = (async () => {
      throw new Error("offline");
    }) as unknown as typeof fetch;
    expect(await readSignupOpen(broken)).toBe(null);
  });

  it("asks the one route, with no cache", async () => {
    const seen: Array<[string, RequestInit | undefined]> = [];
    const spy = (async (url: string, init?: RequestInit) => {
      seen.push([url, init]);
      return new Response(JSON.stringify({ open: true }), { status: 200 });
    }) as unknown as typeof fetch;
    await readSignupOpen(spy);
    expect(seen).toEqual([[SIGNUP_STATUS_PATH, { cache: "no-store" }]]);
    expect(SIGNUP_STATUS_PATH).toBe("/api/signup/status");
  });
});
