/**
 * SGN-5 (task 6618): the line "People with an @acmelabs.com address can join" of
 * both sign-up forms, and the offer that decides it.
 *
 * The gateway owns the flag, the public list and the claim
 * (`tests/unit/test_signup_domain_route.py` and `test_signup_domain_r8.py`). The
 * press in a browser is in `e2e/signup-domain.spec.ts`.
 */
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

const gateway = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw",
  gatewayFetch: gateway.fetch,
  gatewayHeaders: async () => ({ "X-User-Email": "priya@acmelabs.com" }),
}));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signup",
}));
vi.mock("next-auth/react", () => ({
  signIn: () => undefined,
  signOut: () => undefined,
  useSession: () => ({ data: { user: { email: "priya@acmelabs.com" } }, status: "authenticated" }),
}));

import { DomainJoinLine } from "./DomainJoinLine";
import { domainOffer } from "./domainOffer";
import SignUpForm from "./SignUpForm";

const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf-8");
const BRANDS = [["", undefined], ["aroh", undefined], ["aroh", "1"]] as const;

function form(brand: string, oneField: string | undefined, joinDomain?: string | null): string {
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
  if (oneField) vi.stubEnv("NEXT_PUBLIC_SIGNUP_ONE_FIELD", oneField);
  return renderToStaticMarkup(<SignUpForm providers={[]} joinDomain={joinDomain} />);
}

afterEach(() => {
  vi.unstubAllEnvs();
  gateway.fetch.mockReset();
});

describe.each(BRANDS)("the form of brand '%s', one field %s", (brand, oneField) => {
  it("with no offer, draws the form of before", () => {
    const before = form(brand, oneField);
    expect(before).not.toContain('role="switch"');
    expect(before).not.toContain("can join");
    expect(form(brand, oneField, null)).toBe(before);
  });

  it("with an offer, draws one line with one switch that is ON", () => {
    const page = form(brand, oneField, "acmelabs.com");
    expect(page.match(/role="switch"/g)).toHaveLength(1);
    expect(page).toMatch(/role="switch" aria-checked="true"/);
    // No name is typed yet.
    expect(page).toContain("People with an @acmelabs.com address can join your company as members.");
    // It is before the main act, so nobody submits past it.
    expect(page.indexOf('role="switch"')).toBeLessThan(page.indexOf('type="submit"'));
  });
});

describe("the line", () => {
  const line = (company: string, checked = true) =>
    renderToStaticMarkup(<DomainJoinLine domain="acmelabs.com" company={company} checked={checked} onChange={() => {}} />);

  it("names the company as typed", () => {
    expect(line("  Acme Labs ")).toContain("address can join Acme Labs as members.");
    expect(line("   ")).toContain("address can join your company as members.");
  });

  it("names the switch by its label, and the hint describes it", () => {
    const html = line("Acme Labs", false);
    const id = html.match(/<label for="([^"]+)"/)?.[1];
    expect(html).toContain(`id="${id}" role="switch" aria-checked="false"`);
    const hint = html.match(/aria-describedby="([^"]+)"/)?.[1];
    expect(html).toMatch(new RegExp(`id="${hint}"[^>]*>They need no invitation, and each one takes a seat`));
    // `aria-label` would hide the text of the label.
    expect(html).not.toContain("aria-label=");
  });
});

describe("what the browser sends", () => {
  const src = read("./SignUpForm.tsx");
  const hop = read("../api/signup/route.ts");

  it("sends the choice only with the line, and never a domain", () => {
    expect(src.match(/\.\.\.\(joinDomain \? \{ domain_join: domainJoin \} : \{\}\),/g)).toHaveLength(2);
    expect(src).not.toMatch(/\bdomain: /);
    const forward = hop.slice(hop.indexOf("const forward"), hop.indexOf("gatewayFetch("));
    expect(forward).toMatch(/domain_join: body\.domain_join,/);
    expect(forward).not.toMatch(/^\s*domain:/m);
    expect(forward).not.toContain("body.domain,");
  });
});

describe("the offer of the gateway", () => {
  const answer = (status: number, body: unknown) =>
    gateway.fetch.mockResolvedValueOnce(new Response(JSON.stringify(body), { status }));

  it("gives the domain, and asks as the person of the session", async () => {
    answer(200, { domain: "acmelabs.com" });
    expect(await domainOffer()).toBe("acmelabs.com");
    const [url, init, opts] = gateway.fetch.mock.calls[0];
    expect(url).toBe("http://gw/signup/domain-offer");
    expect(init.headers).toEqual({ "X-User-Email": "priya@acmelabs.com" });
    expect(opts).toEqual({ retry: false });
  });

  it("reads each other answer as no line, and never stops the page", async () => {
    for (const [status, body] of [[200, { domain: null }], [200, { domain: "" }], [200, null],
      [200, { domain: 5 }], [404, { detail: "Not Found" }], [401, {}], [500, { domain: "a.com" }]] as const) {
      answer(status, body);
      expect(await domainOffer(), String(status)).toBeNull();
    }
    gateway.fetch.mockRejectedValueOnce(new Error("ECONNREFUSED"));
    expect(await domainOffer()).toBeNull();
  });

  it("is asked only after the session and the sign-up flag", () => {
    const page = read("./page.tsx");
    const call = page.indexOf("await domainOffer()");
    expect(call).toBeGreaterThan(page.indexOf('redirect("/signin");\n'));
    expect(call).toBeGreaterThan(page.indexOf("return <SignupOff />"));
  });
});
