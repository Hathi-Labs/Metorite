/**
 * "Start my company" and the signup flag (tasks 6206, 6232, and 6341).
 *
 * Task 6341 (2026-12-15) changed the rule. A real prospect got stuck on a
 * screen whose way to start a company was hidden. Now:
 *
 * - The screen hides "Start my company" only when `GET /api/signup/status`
 *   says, in so many words, that signup is off.
 * - While the answer waits, and on any error, the card shows. The `/signup`
 *   page itself says so when signup is off.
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
import { SIGNUP_STATUS_PATH, offersSignup, readSignupOpen } from "@/lib/signupStatus";
import { readFileSync } from "node:fs";

const CREATE = /<a [^>]*href="\/signup"[^>]*>[\s\S]*?Create my company/;
const noop = async () => {};

afterEach(() => vi.unstubAllEnvs());

describe("Start my company follows the signup flag (tasks 6206, 6232, 6341)", () => {
  it("is absent with signup off and present with signup on", () => {
    const off = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup={false} />);
    const on = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup />);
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
    const off = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup={false} />);
    const on = renderToStaticMarkup(<NoMembershipActs email="dana@example.com" onCheckAgain={noop} offerSignup />);
    const mainOf = (html: string) =>
      [...html.matchAll(/<(?:button|a)\b[^>]*data-variant="primary"[^>]*>([\s\S]*?)<\/(?:button|a)>/g)].map((m) =>
        m[1].replace(/<[^>]*>/g, "").trim(),
      );
    expect(mainOf(on)).toEqual(["Create my company"]);
    expect(mainOf(off)).toEqual(["Copy a message for your admin"]);
  });

  for (const brand of ["", "aroh"]) {
    it(`brand "${brand || "default"}": the card shows before the server answers`, () => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
      // The first render has no answer yet (an effect asks), so the card shows.
      const html = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={noop} />);
      expect(html).toMatch(CREATE);
      expect(html).toContain("Not you?");
      expect(html).toContain("I was invited — check again");
    });
  }
});

describe("offersSignup: the one rule from the answer to the act", () => {
  it("hides the card only on an explicit off", () => {
    expect(offersSignup(true)).toBe(true);
    expect(offersSignup(false)).toBe(false);
    expect(offersSignup(null)).toBe(true);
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
