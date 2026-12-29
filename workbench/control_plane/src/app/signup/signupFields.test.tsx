/**
 * The fields of the sign-up form, in both positions of its flag (task 6341).
 *
 * This test RENDERS the form. Ishaan, 2026-12-16: the new form is Aroh only,
 * and the one-field form is Aroh's setting, `NEXT_PUBLIC_SIGNUP_ONE_FIELD=1`.
 * The default brand draws the form of before, whatever the flag, so it asks
 * the registered state, the team size and the GSTIN (D33.4a, D123.3). The
 * gateway is the fence for each value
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

import { readFileSync } from "node:fs";

import type { ConfiguredProvider } from "@/authPosture";

import SignUpForm, { ArohSignedOutStep, signupOneField } from "./SignUpForm";

const google = { id: "google", label: "Continue with Google" } as const;

/** Renders the Aroh form with the flag set to `flag`, or unset. */
function form(flag?: string, brand: "" | "aroh" = "aroh"): string {
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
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

/** The team size field: it starts at five (SGN-6), with the form's cap of ten (D123.3). */
const TEAM_SIZE_FIELD = /<input\b[^>]*type="number"[^>]*min="1"[^>]*max="10"[^>]*value="5"/;

describe("the default brand: the form of before, whatever the flag (task 6341)", () => {
  it("asks what it asked on main, and never the one field", () => {
    for (const flag of [undefined, "1"]) {
      const html = form(flag, "");
      expect(labels(html), String(flag)).toEqual([
        "Organization name",
        "Workspace address",
        "Registered state",
        "How many people will use Metorite?",
        "GSTIN (optional)",
      ]);
      expect(html, String(flag)).toContain("Create new organization");
      expect(html, String(flag)).not.toContain("What is your company called?");
      expect(html, String(flag)).toMatch(TEAM_SIZE_FIELD);
    }
  });
});

describe("the Aroh form without the flag", () => {
  it("asks the name, the registered state, the team size and the GSTIN", () => {
    const html = form();
    expect(signupOneField()).toBe(false);
    expect(labels(html)).toEqual([
      "What is your company called?",
      "Registered state",
      "How many people will use Aroh?",
      "GSTIN (optional)",
    ]);
    expect(fields(html)).toBe(4);
    // Every state of India is a choice, and none is chosen yet.
    expect(html).toMatch(/<select\b[^>]*aria-required="true"/);
    expect(html.match(/<option\b/g)?.length).toBe(37);
    expect(html).toMatch(/<option value="" disabled="" selected="">Select a state…<\/option>/);
    expect(html).toMatch(TEAM_SIZE_FIELD);
  });

  it("does the same for a flag value that is not exactly 1", () => {
    for (const value of ["", "0", "true"]) {
      expect(labels(form(value)), value).toContain("Registered state");
      expect(fields(form(value)), value).toBe(4);
    }
  });
});

describe("the Aroh form with the flag", () => {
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

describe("the signed-out step of the Aroh form is never empty (task 6341)", () => {
  // The hop answers 401 with no session, and the form then offers the doors.
  // Email is not a one-click provider, so with email alone the step showed
  // nothing. Now the email path is an act that goes to the sign-in page.
  const email = { id: "resend", label: "Email me a sign-in code", kind: "email" } as const;
  const step = (providers: ConfiguredProvider[]) => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    return renderToStaticMarkup(<ArohSignedOutStep providers={providers} pending={null} onPick={() => {}} />);
  };
  const acts = (html: string) =>
    [...html.matchAll(/<(a|button)\b[^>]*>([\s\S]*?)<\/\1>/g)].map((m) => m[2].replace(/<[^>]*>/g, "").trim());

  it("with email alone, offers Continue with email to the sign-in page, as the main act", () => {
    const html = step([email]);
    expect(acts(html)).toEqual(["Continue with email"]);
    expect(html).toContain('href="/signin?callbackUrl=%2Fsignup"');
    expect(html.match(/data-variant="primary"/g)?.length).toBe(1);
  });

  it("with a provider and email, offers both, of equal weight", () => {
    const html = step([google, email]);
    expect(acts(html)).toEqual(["Continue with Google", "Continue with email"]);
    expect(html).not.toContain('data-variant="primary"');
  });

  it("with no provider, says so", () => {
    expect(step([])).toContain("No sign-in provider is configured for this deployment.");
  });

  it("the Aroh form draws this step when it needs a sign-in", () => {
    const src = readFileSync(new URL("./SignUpForm.tsx", import.meta.url), "utf-8");
    const aroh = src.split("// ══ The Aroh form (task 6341)")[1] ?? "";
    expect(aroh).toMatch(/needsSignIn \? \(\s*<ArohSignedOutStep\b/);
  });
});

describe("a screen reader reads each field right, in both brands (QA-1, task 679)", () => {
  it("each label names one field, and no field or hint is inside a label", () => {
    for (const brand of ["", "aroh"] as const) {
      const html = form(undefined, brand);
      const names = [...html.matchAll(/<label\b[^>]*for="([^"]+)"[^>]*>([\s\S]*?)<\/label>/g)];
      expect(names.length, brand).toBe(labels(html).length);
      for (const [, id, inner] of names) {
        expect(html.match(new RegExp(`<(?:input|select)\\b[^>]*\\bid="${id}"`, "g")), id).toHaveLength(1);
        expect(inner).not.toMatch(/<(input|select|div|p)\b|text-destructive/);
      }
      // Each hint that a field points at is in the page.
      for (const [, id] of html.matchAll(/aria-describedby="([^"]+)"/g)) expect(html).toContain(`id="${id}"`);
    }
  });
});
