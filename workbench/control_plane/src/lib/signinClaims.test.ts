// SGN-1 (task 6614): the landing call, and the fence on who may make it.
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { encode } from "next-auth/jwt";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { gatewayUrlEscape } from "./gatewayPath";
import {
  LANDING_OFF,
  landingAddress,
  landingClaims,
  landingIsOn,
  landingVerdict,
  proofOfToken,
  signInProof,
} from "./signinClaims";

const SRC = fileURLToPath(new URL("..", import.meta.url));

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return sources(p);
    return /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [p] : [];
  });
}

/** Each file of `src` that can hold code, without the tests. */
function everyFile(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return everyFile(p);
    return /\.[cm]?[jt]sx?$/.test(e.name) && !/\.test\.[cm]?[jt]sx?$/.test(e.name) ? [p] : [];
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

  // SGN-4d-1. One server file calls the list and the press. The proof that it
  // sends comes from the signed token. `signinJoin.test.ts` proves each body.
  const JOIN = join("lib", "signinJoin.ts");

  it("one file builds two other gateway paths below /signin, and both are fixed", () => {
    const built = files.filter((f) =>
      /(GATEWAY_URL\}|proxyToGateway\(\s*["'`])\/?signin(?!\/resolve)/.test(code(f)));
    expect(built.map((f) => relative(SRC, f))).toEqual([JOIN]);
    const named = files.filter((f) => /signin\/(companies|join)\b/.test(code(f)));
    expect(named.map((f) => relative(SRC, f))).toEqual([JOIN]);

    const src = code(join(SRC, JOIN));
    expect([...src.matchAll(/`\$\{GATEWAY_URL\}([^`]*)`/g)].map((m) => m[1])).toEqual([
      "/signin/companies", "/signin/join",
    ]);
    expect(src.match(/GATEWAY_URL/g)).toHaveLength(3); // the import, and the two paths
    expect(src.match(/\b(gatewayFetch|fetch|proxyToGateway)\(/g)).toEqual(["gatewayFetch(", "gatewayFetch("]);
  });

  /**
   * Does this code name the module in a way that can run it? Any string that ends
   * with its name counts: an import, a re-export, `import()`, `require()` and a
   * mock. Only `import type { … } from` is free, because it is gone after the build.
   */
  const runsJoin = (src: string) =>
    /["'`][^"'`\n]*\bsigninJoin(\.[cm]?[jt]sx?)?["'`]/.test(
      src.replace(/\bimport\s+type\s*\{[^}]*\}\s*from\s*["'][^"'\n]*["']/g, ""));

  it("only the two join routes run that file", () => {
    const uses = everyFile(SRC).filter((f) => runsJoin(code(f)));
    expect(uses.map((f) => relative(SRC, f)).sort()).toEqual([
      join("app", "api", "join", "companies", "route.ts"), join("app", "api", "join", "route.ts"),
    ]);
  });

  it.each([
    'import { joinCompany } from "@/lib/signinJoin";', "import * as j from './signinJoin'",
    'import "@/lib/signinJoin";', 'import {\n  joinCompany,\n} from "@/lib/signinJoin";',
    'import { type JoinWord, joinCompany } from "@/lib/signinJoin";',
    'export { joinCompany } from "./signinJoin";', 'export * from "../lib/signinJoin.ts";',
    'const j = await import("@/lib/signinJoin");', "import(`@/lib/signinJoin`)",
    'require("./signinJoin.js")',
    'import type { A } from "x"; import { joinCompany } from "@/lib/signinJoin";',
  ])("sees the form %s", (src) => {
    expect(runsJoin(src)).toBe(true);
  });

  it("lets a component take a type", () => {
    expect(runsJoin('import type { JoinWord } from "@/lib/signinJoin";')).toBe(false);
    expect(runsJoin('import type {\n  JoinWord,\n} from "@/lib/signinJoin";')).toBe(false);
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

// ── The proof in the session token (SGN-4d-1, task 7269) ────────────────────

type JwtCallback = (args: Record<string, unknown>) => Promise<Record<string, unknown>>;
type SessionCallback = (args: Record<string, unknown>) => Promise<unknown>;

describe("the proof in the token", () => {
  let jwt: JwtCallback;
  let session: SessionCallback;
  const AT = 1_800_000_000;
  /** A completed sign-in. Auth.js starts from a new token with `user.email`. */
  const signInAs = (provider: string, profile: unknown, userEmail: string) =>
    jwt({
      token: { name: "A", email: userEmail, sub: "s" },
      account: { provider },
      profile,
      user: { email: userEmail, name: "A" },
      trigger: "signIn",
    });

  beforeAll(async () => {
    await import("@/auth");
    jwt = captured.config!.callbacks.jwt as JwtCallback;
    session = captured.config!.callbacks.session as SessionCallback;
  });
  beforeEach(() => {
    vi.useFakeTimers({ now: AT * 1000 + 999, toFake: ["Date"] });
    vi.stubEnv("SIGNIN_LANDING_ENABLED", "true");
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it("holds the claims of Google, of Microsoft and of the code, with the time", async () => {
    const google = await signInAs("google", { email: "a@x.example", email_verified: true }, "a@x.example");
    expect(google).toEqual({
      name: "A", sub: "s", email: "a@x.example", provider: "google",
      proof: { provider: "google", email_verified: true, xms_edov: false, at: AT },
    });
    const entra = await signInAs("microsoft-entra-id", { email: "a@x.example", xms_edov: true }, "a@x.example");
    expect(entra.proof).toEqual({
      provider: "microsoft-entra-id", email_verified: false, xms_edov: true, at: AT,
    });
    const otp = await signInAs("resend", undefined, "a@x.example");
    expect(otp.proof).toEqual({ provider: "resend", email_verified: false, xms_edov: false, at: AT });
  });

  it("keeps a claim that is not a proof as false, so the gateway refuses it", async () => {
    const t = await signInAs("google", { email: "a@x.example", email_verified: "true" }, "a@x.example");
    expect(t.proof).toMatchObject({ email_verified: false });
  });

  it("gives no proof for an address that the claims do not cover", async () => {
    // A Microsoft profile with no email: the token takes `user.email`.
    const t = await signInAs("microsoft-entra-id", { xms_edov: true }, "victim@x.example");
    expect(t.email).toBe("victim@x.example");
    expect(t).not.toHaveProperty("proof");
    for (const email of ["", " ", 1, null]) {
      expect(await signInAs("microsoft-entra-id", { email, xms_edov: true }, "victim@x.example"))
        .not.toHaveProperty("proof");
    }
    // The code proves `user.email`, and a profile would name another address.
    expect(await signInAs("resend", { email: "victim@x.example" }, "a@x.example"))
      .not.toHaveProperty("proof");
  });

  it("removes an older proof at a sign-in with none, and with the landing off", async () => {
    const old = { provider: "google", email_verified: true, xms_edov: false, at: 1 };
    const again = (extra: object) =>
      jwt({ token: { email: "victim@x.example", proof: old }, user: { email: "victim@x.example" }, ...extra });
    const entra = { account: { provider: "microsoft-entra-id" }, profile: { xms_edov: true } };
    expect(await again(entra)).not.toHaveProperty("proof");
    expect(await again({ account: {} })).not.toHaveProperty("proof");
    vi.stubEnv("SIGNIN_LANDING_ENABLED", "");
    const google = { account: { provider: "google" }, profile: { email: "a@x.example", email_verified: true } };
    expect(await again(google)).not.toHaveProperty("proof");
  });

  it("a refresh keeps the proof, and an update of a browser cannot set one", async () => {
    const proof = { provider: "google", email_verified: false, xms_edov: false, at: 1 };
    const forged = { ...proof, email_verified: true, at: 9 };
    const kept = await jwt({ token: { email: "a@x.example", proof } });
    expect(kept.proof).toEqual(proof);
    for (const token of [{ email: "a@x.example", proof }, { email: "a@x.example" }]) {
      const before = structuredClone(token);
      const after = await jwt({
        token, trigger: "update",
        session: { proof: forged, email: "victim@x.example", user: { email: "victim@x.example" } },
      });
      expect(after).toEqual(before);
    }
    const src = code(join(SRC, "auth.ts"));
    expect(src).toContain("async jwt({ token, profile, account, user }) {");
  });

  it("never throws, so it never stops a sign-in", async () => {
    // The profile fails only when the proof reads it: the callback above it reads
    // the address too, and it did that before SGN-4d-1.
    const claims = { email: "a@x.example", get email_verified() { throw new Error("no"); } };
    const t = await signInAs("google", claims, "a@x.example");
    expect(t).toMatchObject({ email: "a@x.example", provider: "google" });
    expect(t).not.toHaveProperty("proof");
    for (const profile of [undefined, null, {}, [], "x", 1]) {
      expect(await signInAs("google", profile, "a@x.example")).toMatchObject({ email: "a@x.example" });
    }
    const symbol = Symbol("p") as unknown as string;
    expect(signInProof(symbol, { email: "a@x.example" }, null, "a@x.example", NaN)).toBeDefined();
  });

  it("does not reach the answer of the session", async () => {
    const token = await signInAs("google", { email: "a@x.example", email_verified: true }, "a@x.example");
    const said = await session({ session: { user: {}, expires: "x" }, token });
    expect(said).toEqual({ user: { email: "a@x.example", name: "A" }, expires: "x" });
    expect(JSON.stringify(said)).not.toMatch(/proof|email_verified|xms_edov/);
  });

  it("stays small: Auth.js cuts a token of 3936 characters into chunks", async () => {
    // A chunked session turns the account switcher off (`accountSlots.ts`).
    const long = (n: number) => "a".repeat(n);
    const email = `${long(64)}@${long(180)}.example`;
    const token = await signInAs("microsoft-entra-id", { email, xms_edov: true }, email);
    const size = async (t: object) =>
      (await encode({ token: { ...t, name: long(200) }, salt: "s", secret: "x".repeat(32) })).length;
    expect(await size(token)).toBeLessThan(2_000);
    expect((await size(token)) - (await size({ ...token, proof: undefined }))).toBeLessThan(200);
  });

  describe("the photo of Microsoft", () => {
    // Auth.js reads the 48x48 photo of Graph and puts it in `token.picture`.
    const photo = (bytes: number) => `data:image/jpeg, ${Buffer.alloc(bytes, 7).toString("base64")}`;
    const CHUNK = 3_936;
    const size = async (t: object) =>
      (await encode({ token: t, salt: "s", secret: "x".repeat(32) })).length;
    const old = (bytes: number) => ({
      name: "A", email: "a@x.example", sub: "s", provider: "microsoft-entra-id", picture: photo(bytes),
    });

    it.each([2_048, 3_072])("leaves a photo of %i bytes out at a sign-in and at a refresh", async (bytes) => {
      expect(await size(old(bytes))).toBeGreaterThan(CHUNK);
      for (const landing of ["true", ""]) {
        vi.stubEnv("SIGNIN_LANDING_ENABLED", landing);
        const signIn = await jwt({
          token: old(bytes), account: { provider: "microsoft-entra-id" }, trigger: "signIn",
          profile: { email: "a@x.example", xms_edov: true }, user: { email: "a@x.example", image: photo(bytes) },
        });
        // An older session: only the token comes in.
        const refresh = await jwt({ token: old(bytes) });
        for (const t of [signIn, refresh]) {
          expect(t).not.toHaveProperty("picture");
          expect(await size(t)).toBeLessThan(1_000);
        }
      }
    });

    it("keeps a link, and does not throw on another value", async () => {
      for (const picture of ["https://lh3.example/a.png", null, undefined, 1, {}]) {
        expect((await jwt({ token: { email: "a@x.example", picture } })).picture).toBe(picture);
      }
    });
  });

  it("reads back from a token only in its own shape", () => {
    const proof = { provider: "google", email_verified: true, xms_edov: false, at: 1 };
    expect(proofOfToken({ proof: { ...proof, email: "x", extra: 1 } })).toEqual(proof);
    expect(proofOfToken({ proof: { ...proof, email_verified: "true" } })).toMatchObject({ email_verified: false });
    for (const p of [undefined, null, "x", {}, { ...proof, at: "1" }, { ...proof, provider: "" }]) {
      expect(proofOfToken({ proof: p })).toBeNull();
    }
  });
});
