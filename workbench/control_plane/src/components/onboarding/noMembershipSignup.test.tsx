/**
 * Task 6206: with signup off, the no-company screen of an Aroh build does not
 * offer "Create a new organization". That act led to the signup-off page, and
 * its one act led back here: a circle.
 *
 * - An Aroh build offers the act only when `GET /api/signup/status` says open.
 *   Until the answer comes, and on any error, the act stays hidden.
 * - The acts that still work stay: sign in with another address, ask an admin,
 *   sign out, and check again.
 * - The default brand never asks, and keeps the act (a Metorite build does not
 *   change).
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

describe("the act Create a new organization follows the signup flag (task 6206)", () => {
  it("is absent with signup off and present with signup on", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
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

  it("an Aroh build hides the act until the server says signup is open", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    // The first render has no answer yet (an effect asks), so the act is hidden.
    const html = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={noop} />);
    expect(html).toContain("ao-frame");
    expect(html).not.toContain('href="/signup"');
    expect(html).toContain("Sign in with another address");
  });

  it("the default brand keeps the act and never asks", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const html = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={noop} />);
    expect(html).toMatch(CREATE);
    expect(html).not.toContain("ao-frame");
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});

describe("offersSignup: the one rule from the answer to the act", () => {
  it("an Aroh build offers the act only on open, and the default brand always", () => {
    expect(offersSignup(true, true)).toBe(true);
    expect(offersSignup(true, false)).toBe(false);
    expect(offersSignup(true, null)).toBe(false);
    expect(offersSignup(false, true)).toBe(true);
    expect(offersSignup(false, false)).toBe(true);
    expect(offersSignup(false, null)).toBe(true);
  });

  it("NoMembership passes the hook's answer through offersSignup, and no other rule", () => {
    // The verifier of task 6206 proved that `offerSignup={!aroh}` passed every
    // render test, because a static render never runs the effect. This pins the
    // wiring to the rule tested above.
    const src = readFileSync(new URL("./NoMembership.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/const signupOpen = useSignupOpen\(aroh\);/);
    expect(src).toMatch(/offerSignup=\{offersSignup\(aroh, signupOpen\)\}/);
    expect(src.match(/offerSignup=/g)?.length).toBe(1);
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
