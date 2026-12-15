/**
 * The fields of the sign-up form, in both positions of its flag (task 6341).
 *
 * This test RENDERS the form. Ishaan, 2026-12-16: the one-field form is
 * Aroh's setting, `NEXT_PUBLIC_SIGNUP_ONE_FIELD=1`. Metorite builds without
 * it, so its form asks the registered state, the team size and the GSTIN, as
 * before (D33.4a, D123.3). The gateway is the fence for each value
 * (`tests/unit/test_signup_provision_route.py`).
 */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signup",
}));
vi.mock("next-auth/react", () => ({
  signIn: () => undefined,
  signOut: () => undefined,
  useSession: () => ({ data: { user: { email: "dana@example.com" } }, status: "authenticated" }),
}));

import SignUpForm, { signupOneField } from "./SignUpForm";

const google = { id: "google", label: "Continue with Google" } as const;

/** Renders the form with the flag set to `flag`, or unset. */
function form(flag?: string): string {
  if (flag !== undefined) vi.stubEnv("NEXT_PUBLIC_SIGNUP_ONE_FIELD", flag);
  return renderToStaticMarkup(<SignUpForm providers={[google]} />);
}

/** The text of each field label of the form, in order. */
const labels = (html: string) =>
  [...html.matchAll(/<label\b[^>]*>\s*<span\b[^>]*>([\s\S]*?)<\/span>/g)].map((m) =>
    m[1].replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim(),
  );

/** The number of fields a person can fill in. */
const fields = (html: string) => html.match(/<(input|select|textarea)\b/g)?.length ?? 0;

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the sign-up form without the flag (Metorite)", () => {
  it("asks the name, the registered state, the team size and the GSTIN", () => {
    const html = form();
    expect(signupOneField()).toBe(false);
    expect(labels(html)).toEqual([
      "What is your company called?",
      "Registered state",
      "How many people will use Metorite?",
      "GSTIN (optional)",
    ]);
    expect(fields(html)).toBe(4);
    // Every state of India is a choice, and none is chosen yet.
    expect(html).toMatch(/<select\b[^>]*aria-required="true"/);
    expect(html.match(/<option\b/g)?.length).toBe(37);
    expect(html).toMatch(/<option value="" disabled="" selected="">Select a state…<\/option>/);
    // The team size starts at one, with Metorite's cap of ten (D123.3).
    expect(html).toMatch(/<input\b[^>]*type="number"[^>]*min="1"[^>]*max="10"[^>]*value="1"/);
  });

  it("does the same for a flag value that is not exactly 1", () => {
    for (const value of ["", "0", "true"]) {
      expect(labels(form(value)), value).toContain("Registered state");
      expect(fields(form(value)), value).toBe(4);
    }
  });
});

describe("the sign-up form with the flag (Aroh)", () => {
  it("asks only the company name", () => {
    const html = form("1");
    expect(signupOneField()).toBe(true);
    expect(labels(html)).toEqual(["What is your company called?"]);
    expect(fields(html)).toBe(1);
    for (const gone of ["Registered state", "How many people", "GSTIN", "<select"]) {
      expect(html).not.toContain(gone);
    }
  });

  it("keeps the one main act in both positions", () => {
    for (const flag of [undefined, "1"]) {
      const html = form(flag);
      expect(html.match(/data-variant="primary"/g)?.length, String(flag)).toBe(1);
      expect(html, String(flag)).toContain("Create my company");
    }
  });
});
