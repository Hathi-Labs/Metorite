/**
 * Tasks 6206 and 6232: with signup off, the no-company screen does not offer
 * "Create a new organization", in both brands. That act led to the signup-off
 * page, which has no way back.
 *
 * - The screen offers the act only when `GET /api/signup/status` says open.
 *   Until the answer comes, and on any error, the act stays hidden.
 * - The acts that still work stay: sign in with another address, ask an admin,
 *   sign out, and check again.
 * - Task 6341 (Ishaan, 2026-12-16): an Aroh build draws its own chooser,
 *   which fails open (`noMembershipChooserSignup.aroh.test.tsx`). This file
 *   holds the default brand to the rule above, unchanged.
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
import { SIGNUP_STATUS_PATH, offersSignup, readSignupOpen } from "@/lib/signupStatus";
import { readFileSync } from "node:fs";

const CREATE = /<a [^>]*href="\/signup"[^>]*>[\s\S]*?Create a new organization/;
const noop = async () => {};

afterEach(() => vi.unstubAllEnvs());

describe("the act Create a new organization follows the signup flag (tasks 6206, 6232)", () => {
  it("is absent with signup off and present with signup on", () => {
    const off = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup={false} />);
    const on = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup />);
    expect(off).not.toMatch(CREATE);
    expect(off).not.toContain('href="/signup"');
    expect(on).toMatch(CREATE);
    // The acts that still work stay, in both.
    for (const html of [off, on]) {
      for (const act of ["Sign in with another address", "Ask an admin", "Sign out", "I was invited. Check again"]) {
        expect(html, act).toContain(act);
      }
    }
  });

  // Task 6341: the default brand only. An Aroh build draws its own chooser.
  for (const brand of [""]) {
    it(`brand "${brand || "default"}": the act stays hidden until the server says signup is open`, () => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
      // The first render has no answer yet (an effect asks), so the act is hidden.
      const html = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={noop} />);
      expect(html).not.toContain('href="/signup"');
      expect(html).toContain("Sign in with another address");
      expect(html).toContain("I was invited. Check again");
    });
  }
});

describe("offersSignup: the one rule from the answer to the act", () => {
  it("offers the act only on open", () => {
    expect(offersSignup(true)).toBe(true);
    expect(offersSignup(false)).toBe(false);
    expect(offersSignup(null)).toBe(false);
  });

  it("NoMembership passes the hook's answer through offersSignup, with no brand check", () => {
    // The verifier of task 6206 proved that a wrong wiring passed every render
    // test, because a static render never runs the effect. This pins the
    // wiring to the rule tested above.
    const src = readFileSync(new URL("./NoMembership.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/const signupOpen = useSignupOpen\(\);/);
    expect(src).toMatch(/offerSignup=\{offersSignup\(signupOpen\)\}/);
    // Task 6341: two wirings, one for each arm of the one brand check. The
    // default brand passes `offersSignup`, and the Aroh chooser `signupOffer`.
    expect(src.match(/offerSignup=/g)?.length).toBe(2);
    expect(src).toMatch(/offerSignup=\{signupOffer\(answer\)\}/);
    expect(src.match(/arohLook\(\)/g)?.length).toBe(1);
    // The fail-closed reader of the default brand reads no brand.
    const lib = readFileSync(new URL("../../lib/signupStatus.ts", import.meta.url), "utf8");
    const failClosed = lib.slice(0, lib.indexOf("export async function readSignupAnswer"));
    expect(failClosed).not.toMatch(/arohLook|brand\(/);
  });
});

describe("readSignupOpen fails closed", () => {
  const answer = (status: number, body: unknown) =>
    (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

  it("reads open only from a 200 with open === true", async () => {
    expect(await readSignupOpen(answer(200, { open: true }))).toBe(true);
    expect(await readSignupOpen(answer(200, { open: false }))).toBe(false);
    expect(await readSignupOpen(answer(200, { open: "true" }))).toBe(false);
    expect(await readSignupOpen(answer(200, null))).toBe(false);
    expect(await readSignupOpen(answer(401, { open: true }))).toBe(false);
    expect(await readSignupOpen(answer(500, {}))).toBe(false);
    const broken = (async () => {
      throw new Error("offline");
    }) as unknown as typeof fetch;
    expect(await readSignupOpen(broken)).toBe(false);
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
