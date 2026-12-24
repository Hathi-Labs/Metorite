// SGN-1 (task 6614): the landing call, and the fence on who may make it.
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { gatewayUrlEscape } from "./gatewayPath";
import {
  LANDING_OFF,
  landingAddress,
  landingClaims,
  landingIsOn,
  landingVerdict,
} from "./signinClaims";

const SRC = fileURLToPath(new URL("..", import.meta.url));

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return sources(p);
    return /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [p] : [];
  });
}

/** The code without its comments, so prose may name the route. */
function code(path: string): string {
  return readFileSync(path, "utf-8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");
}

describe("the flag", () => {
  it("is on only for the exact string true", () => {
    expect(landingIsOn({ SIGNIN_LANDING_ENABLED: "true" })).toBe(true);
    for (const v of [undefined, "", "false", "1", "TRUE", " true"]) {
      expect(landingIsOn({ SIGNIN_LANDING_ENABLED: v })).toBe(false);
    }
  });
});

describe("the claims", () => {
  it("sends a boolean true only for a boolean true", () => {
    expect(landingClaims("google", { email_verified: true })).toEqual({
      provider: "google",
      email_verified: true,
      xms_edov: false,
    });
    for (const v of ["true", 1, null, undefined, {}]) {
      const c = landingClaims("google", { email_verified: v, xms_edov: v });
      expect([c.email_verified, c.xms_edov]).toEqual([false, false]);
    }
  });

  it("carries no address and no org", () => {
    const sent = landingClaims("google", {
      email: "a@x.example", organization_id: "o", org_slug: "s", email_verified: true,
    });
    expect(Object.keys(sent).sort()).toEqual(["email_verified", "provider", "xms_edov"]);
  });

  it("survives a missing provider and a missing profile", () => {
    expect(landingClaims(undefined, null)).toEqual({
      provider: "", email_verified: false, xms_edov: false,
    });
  });
});

describe("the address", () => {
  it("is the email claim for Google and Microsoft, never user.email", () => {
    for (const p of ["google", "microsoft-entra-id"]) {
      expect(landingAddress(p, { email: "a@x.example" }, { email: "b@x.example" })).toBe("a@x.example");
      expect(landingAddress(p, {}, { email: "b@x.example" })).toBe("");
    }
  });

  it("is user.email for the email code", () => {
    expect(landingAddress("resend", undefined, { email: "b@x.example" })).toBe("b@x.example");
  });
});

describe("the verdict", () => {
  it("admits, refuses with the reason, or hands back to the old path", () => {
    expect(landingVerdict({ landing: "open", admit: true })).toBe(true);
    expect(landingVerdict({ landing: "refused", admit: false, code: "AccessDenied" })).toBe(
      "/signin?error=AccessDenied",
    );
    expect(landingVerdict({ landing: LANDING_OFF, admit: false })).toBeNull();
  });

  it("refuses an answer that it cannot read", () => {
    for (const a of [null, "x", {}, { admit: true }, { landing: 1, admit: true },
      { landing: "open", admit: "true" }, { landing: "refused" }]) {
      expect(landingVerdict(a)).toBe("/signin?error=ConsoleUnavailable");
    }
  });

  it("never opens the sign-up funnel from a refusal", () => {
    expect(
      landingVerdict({ landing: "refused", admit: false, code: "AccessDenied", signup_eligible: true }),
    ).toBe("/signin?error=AccessDenied");
  });

  it("encodes a code from the other service", () => {
    expect(landingVerdict({ landing: "refused", code: "A&b=#" })).toBe("/signin?error=A%26b%3D%23");
  });
});

// The gateway trusts the claims, because it trusts the internal bearer. So a
// browser must never reach `/signin/` on the gateway (§4.3).
// It reads the whole tree, so a loaded runner needs more than five seconds.
describe("no route passes a browser body to /signin/ on the gateway", { timeout: 60_000 }, () => {
  const files = sources(SRC);

  it("only auth.ts names the route", () => {
    expect(files.length).toBeGreaterThan(500);
    const named = files.filter((f) => code(f).includes("signin/resolve"));
    expect(named.map((f) => relative(SRC, f))).toEqual(["auth.ts"]);
  });

  it("no file builds another gateway path below /signin", () => {
    const bad = files.filter((f) =>
      /(GATEWAY_URL\}|proxyToGateway\(\s*["'`])\/?signin(?!\/resolve)/.test(code(f)));
    expect(bad.map((f) => relative(SRC, f))).toEqual([]);
  });

  it("no API route names /signin/, and none forwards a bare path of the browser", () => {
    const routes = files.filter((f) => relative(SRC, f).startsWith(join("app", "api")));
    expect(routes.length).toBeGreaterThan(100);
    // A catch-all with no fixed first segment would forward `/signin/resolve`.
    const open = /(GATEWAY_URL\}|proxyToGateway\(\s*`)\/?\$\{[^}]*(path|slug|segments|params)\b[^}]*(join|map)/;
    for (const f of routes) {
      expect(code(f), relative(SRC, f)).not.toContain("/signin/");
      expect(code(f), relative(SRC, f)).not.toMatch(open);
    }
  });

  it("a proxy cannot climb out of its own prefix into /signin", () => {
    for (const p of ["../signin/resolve", "%2e%2e/signin/resolve", "..%2fsignin%2fresolve"]) {
      expect(gatewayUrlEscape(`http://gw:8080/tasks/${p}`), p).not.toBeNull();
    }
  });
});

describe("the callback", () => {
  const auth = code(join(SRC, "auth.ts"));

  it("asks once, after the send leg and before the older checks", () => {
    expect(auth.match(/await askLanding\(/g)).toHaveLength(1);
    const body = auth.slice(auth.indexOf("async signIn("), auth.indexOf("async jwt("));
    const send = body.indexOf("if (emailFlow?.verificationRequest) return true;");
    const flag = body.indexOf("if (landingIsOn(process.env)) {");
    const ask = body.indexOf("await askLanding(");
    const google = body.indexOf("refusesUnverifiedGoogleEmail(");
    expect(send).toBeGreaterThan(-1);
    expect(flag).toBeGreaterThan(send);
    expect(ask).toBeGreaterThan(flag);
    expect(google).toBeGreaterThan(ask);
    expect(body).toContain("if (landed !== null) return landed;");
  });

  it("does not link accounts by address", () => {
    expect(auth).not.toContain("allowDangerousEmailAccountLinking");
  });
});

// ── The callback itself, in the four combinations of the flag ───────────────
//
// `import("@/auth")` dies inside next-auth, so next-auth is a stub here that
// keeps the config. The callback that runs is the real one.
type SignInCallback = (args: Record<string, unknown>) => Promise<true | string>;
const captured = vi.hoisted(() => ({ config: null as null | { callbacks: Record<string, unknown> } }));
const gateway = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("next-auth", () => ({
  default: (config: { callbacks: Record<string, unknown> }) => {
    captured.config = config;
    return { handlers: {}, auth: () => null, signIn: () => null, signOut: () => null };
  },
}));
vi.mock("next-auth/providers/microsoft-entra-id", () => ({ default: (o: object) => o }));
vi.mock("next-auth/providers/google", () => ({ default: (o: object) => o }));
vi.mock("next-auth/providers/resend", () => ({ default: (o: object) => o }));
vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw",
  headersActingAs: (email: string, extra: object) => ({ "X-User-Email": email, ...extra }),
  gatewayFetch: gateway.fetch,
}));

describe("the signIn callback", () => {
  let run: SignInCallback;
  const google = (claims: object = { email_verified: true }) => ({
    account: { provider: "google" },
    profile: { email: "a@x.example", ...claims },
    user: { email: "a@x.example", name: "A" },
  });
  const bodies = () => gateway.fetch.mock.calls.map((c) => JSON.parse(c[1].body));
  const answer = (body: object, ok = true) =>
    gateway.fetch.mockResolvedValue({ ok, json: async () => body });
  /** A gateway that answers each call as its own flag says. */
  const gatewayWith = (landing: boolean, old: object) =>
    gateway.fetch.mockImplementation(async (_u: string, init: { body: string }) => ({
      ok: true,
      json: async () =>
        !JSON.parse(init.body).landing ? old
          : landing ? { admit: true, landing: "open" }
            : { admit: false, code: "ConsoleUnavailable", landing: "off" },
    }));

  beforeAll(async () => {
    await import("@/auth");
    run = captured.config!.callbacks.signIn as SignInCallback;
  });
  beforeEach(() => {
    gateway.fetch.mockReset();
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  const env = (landing: string, resolve: string) => {
    vi.stubEnv("SIGNIN_LANDING_ENABLED", landing);
    vi.stubEnv("CUSTOMER_CONSOLE_RESOLVE_ENABLED", resolve);
    vi.stubEnv("AUTH_GOOGLE_REQUIRE_EMAIL_VERIFIED", "");
    vi.stubEnv("AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN", "");
    vi.stubEnv("SELF_SERVE_SIGNUP_ENABLED", "true");
  };

  it("off here: no landing call, whatever the gateway has", async () => {
    for (const onGateway of [true, false]) {
      gateway.fetch.mockReset();
      env("", "false");
      expect(await run(google({}))).toBe(true);
      expect(gateway.fetch).not.toHaveBeenCalled();
      env("", "true");
      gatewayWith(onGateway, { admit: true });
      expect(await run(google({}))).toBe(true);
      expect(bodies()).toEqual([{ display_name: "A" }]);
    }
  });

  it("on here and off on the gateway: the old path, with no forced proof", async () => {
    env("true", "false");
    gatewayWith(false, { admit: true });
    expect(await run(google({}))).toBe(true);
    expect(bodies()).toHaveLength(1);

    gateway.fetch.mockReset();
    env("true", "true");
    gatewayWith(false, { admit: false, code: "AccessDenied" });
    expect(await run(google({}))).toBe("/signin?error=AccessDenied");
    expect(bodies()[1]).toEqual({ display_name: "A" });
  });

  it("on on both sides: one call, with the claims and the proved address", async () => {
    env("true", "true");
    gatewayWith(true, { admit: false });
    expect(await run(google())).toBe(true);
    expect(bodies()).toEqual([
      { display_name: "A", landing: { provider: "google", email_verified: true, xms_edov: false } },
    ]);
    expect(gateway.fetch.mock.calls[0][1].headers["X-User-Email"]).toBe("a@x.example");
  });

  it("a refusal never falls through to the old path or the sign-up funnel", async () => {
    env("true", "false");
    answer({ admit: false, code: "AccessDenied", signup_eligible: true, landing: "refused" });
    expect(await run(google())).toBe("/signin?error=AccessDenied");
    answer({}, false);
    expect(await run(google())).toBe("/signin?error=ConsoleUnavailable");
    gateway.fetch.mockRejectedValue(new Error("down"));
    expect(await run(google())).toBe("/signin?error=ConsoleUnavailable");
  });

  it("the send leg of the email code asks nothing, and the completion leg asks", async () => {
    env("true", "true");
    gatewayWith(true, { admit: false });
    const code = { account: { provider: "resend" }, user: { email: "c@x.example" } };
    expect(await run({ ...code, email: { verificationRequest: true } })).toBe(true);
    expect(gateway.fetch).not.toHaveBeenCalled();
    expect(await run(code)).toBe(true);
    expect(gateway.fetch.mock.calls[0][1].headers["X-User-Email"]).toBe("c@x.example");
  });

  it("a Microsoft sign-in with no email claim is refused with no call", async () => {
    env("true", "true");
    const entra = { account: { provider: "microsoft-entra-id" }, profile: { xms_edov: true },
      user: { email: "victim@x.example" } };
    expect(await run(entra)).toBe("/signin?error=ConsoleUnavailable");
    expect(gateway.fetch).not.toHaveBeenCalled();
  });
});
