/**
 * The app half of the sign-in with a code and a passkey (OPC-PK-2b, APP in
 * `operator_passkey_signin.md` §9). Each real route runs over a fake Console.
 */
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

type Set = { name: string; value: string; options: Record<string, unknown> };
const jar = new Map<string, string>();
let sets: Set[] = [];
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) => (jar.has(name) ? { value: jar.get(name) } : undefined),
    set: (name: string, value: string, options: Record<string, unknown>) => {
      sets.push({ name, value, options });
      if (options.maxAge === 0) jar.delete(name);
      else jar.set(name, value);
    },
    // As a browser: an answer that is not `Secure` clears no `__Host-` cookie.
    delete: (name: string) => void (name.startsWith("__Host-") || jar.delete(name)),
  }),
}));

import { POST as sendCode } from "@/app/api/operator/signin/code/route";
import { POST as checkCode } from "@/app/api/operator/signin/code/verify/route";
import { POST as signinOptions } from "@/app/api/operator/signin/passkey/options/route";
import { POST as signinVerify } from "@/app/api/operator/signin/passkey/verify/route";
import { POST as setupOptions } from "@/app/api/operator/signin/passkey/register/options/route";
import { POST as setupVerify } from "@/app/api/operator/signin/passkey/register/verify/route";
import { GET as googleBack } from "@/app/api/operator/google/callback/route";
import { GET as googleStart } from "@/app/api/operator/google/start/route";
import { DELETE as signOut, POST as oldSignin } from "@/app/api/operator/session/route";
import { DELETE as removeOne } from "@/app/api/operator/passkeys/[id]/route";
import { POST as addOptions } from "@/app/api/operator/passkeys/register/options/route";
import { POST as addVerify } from "@/app/api/operator/passkeys/register/verify/route";
import { POST as reset } from "@/app/api/operator/operators/[id]/passkeys/reset/route";
import LoginPage from "@/app/login/page";
import { config as proxyConfig, proxy } from "@/proxy";
import { callConsole } from "./console";
import { gate } from "./route";
import { staffSession } from "./session";
import { answerOf, NO_ANSWER, post as send } from "./signinPost";
import { CODE_FLOW_COOKIE, clientHeaders, passkeyWord, PASSKEY_FLOW_COOKIE, SETUP_COOKIE, SETUP_FOR_COOKIE, consoleOrigin, waitWords, WORDS } from "./passkeySignin";

const ORIGIN = "https://operator.example.test";
const TICKET = `cc_setup_${"t".repeat(20)}`;
const SESSION = `cc_sess_${"s".repeat(20)}`;
const FLOW = "f".repeat(43);
const LATER = "2030-01-01T00:00:00Z";
const IN = { token: SESSION, expires_at: LATER, operator: { id: "1", email: "a@example.com", role: "admin" } };

type Call = { path: string; headers: Record<string, string>; body: Record<string, unknown> | null };
let calls: Call[] = [];
let answer: { status: number; body: unknown; headers?: Record<string, string> };
const say = (status: number, body: unknown, headers?: Record<string, string>) => (answer = { status, body, headers });

beforeEach(() => {
  jar.clear();
  sets = [];
  calls = [];
  vi.unstubAllEnvs();
  vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "on");
  vi.stubEnv("OPERATOR_IDENTITY_ENABLED", "1");
  vi.stubEnv("OPERATOR_CONSOLE_ORIGIN", ORIGIN);
  vi.stubEnv("OPERATOR_PASSPHRASE_FALLBACK", "");
  vi.stubEnv("OPERATOR_STAFF_SECRET", "");
  vi.stubEnv("OPERATOR_TOKEN_SOURCE", "");
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://127.0.0.1:1");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared-token");
  vi.stubGlobal("fetch", async (url: string, init: { headers: Record<string, string>; body?: string }) => {
    calls.push({ path: new URL(url).pathname, headers: init.headers, body: init.body ? JSON.parse(init.body) : null });
    return new Response(typeof answer.body === "string" ? answer.body : JSON.stringify(answer.body), { status: answer.status, headers: answer.headers });
  });
});

const post = (body: unknown = {}, headers: Record<string, string> = {}) =>
  new Request(`${ORIGIN}/api`, { method: "POST", headers: { origin: ORIGIN, ...headers }, body: typeof body === "string" ? body : JSON.stringify(body) });
const ROUTES = {
  "/operators/signin/code": () => sendCode(post({ email: "a@example.com" })),
  "/operators/signin/code/verify": () => checkCode(post({ email: "a@example.com", code: "123456" })),
  "/operators/signin/passkey/register/options": () => setupOptions(post()),
  "/operators/signin/passkey/register/verify": () => setupVerify(post({ credential: { id: "c" } })),
  "/operators/signin/passkey/options": () => signinOptions(post()),
  "/operators/signin/passkey/verify": () => signinVerify(post({ credential: { id: "c" } })),
};
const held = () => {
  jar.set(SETUP_COOKIE, TICKET);
  jar.set(SETUP_FOR_COOKIE, "a@example.com");
  jar.set(PASSKEY_FLOW_COOKIE, FLOW);
  jar.set(CODE_FLOW_COOKIE, FLOW);
};
const html = async (params: { use?: string; error?: string } = {}) =>
  renderToStaticMarkup(await LoginPage({ searchParams: Promise.resolve(params) }));

describe("the setting", () => {
  it("reads the word by the rule of the Console: a typing error is never off", () => {
    for (const off of [undefined, "", "off", " OFF "]) expect(passkeyWord({ OPERATOR_PASSKEY_SIGNIN: off })).toBe("off");
    expect(passkeyWord({ OPERATOR_PASSKEY_SIGNIN: " On " })).toBe("on");
    for (const bad of ["1", "true", "yes", "of"]) expect(passkeyWord({ OPERATOR_PASSKEY_SIGNIN: bad })).toBe("wrong");
  });

  it("🔴 off: no route exists, no call leaves, and no frame header is sent", async () => {
    vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "");
    held();
    for (const go of Object.values(ROUTES)) expect((await go()).status).toBe(404);
    expect(calls).toEqual([]);
    expect(proxy({} as never).headers.get("content-security-policy")).toBeNull();
    // The page of before, with its own way in and none of the new words.
    const page = await html({ use: "code" });
    expect(page).toContain("Sign-in is not configured on this deployment");
    expect(page).not.toMatch(/passkey/i);
  });

  it("🔴 test_the_signin_pages_forbid_a_frame", () => {
    for (const word of ["on", "yes"]) {
      vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", word);
      expect(proxy({} as never).headers.get("content-security-policy")).toBe("frame-ancestors 'none'");
    }
    // The own passkeys open on each page, so the header is on each page too.
    const on = new RegExp(`^${proxyConfig.matcher[0]}$`);
    for (const path of ["/", "/login", "/login/callback", "/team/staff", "/customers/acme"]) expect(on.test(path), path).toBe(true);
    for (const path of ["/api/operator/orgs", "/_next/static/a.js"]) expect(on.test(path), path).toBe(false);
  });

  it("a wrong word or a missing part says which setting, on the page and in each route", async () => {
    for (const [name, value] of [["OPERATOR_PASSKEY_SIGNIN", "yes"], ["OPERATOR_IDENTITY_ENABLED", ""], ["OPERATOR_CONSOLE_ORIGIN", "https://x.test/login"]]) {
      vi.stubEnv(name, value);
      const page = await html();
      expect(page).toContain("Sign-in is not configured");
      expect(page).toContain(name);
      expect(page).not.toContain("Sign in with a passkey");
      expect((await sendCode(post({ email: "a@example.com" }))).status).toBe(503);
      vi.stubEnv(name, name === "OPERATOR_CONSOLE_ORIGIN" ? ORIGIN : name === "OPERATOR_PASSKEY_SIGNIN" ? "on" : "1");
    }
    expect(calls).toEqual([]);
  });
});

describe("what goes to the Console", () => {
  it("🔴 test_the_app_sends_no_x_forwarded_for_to_the_console, and X-Real-IP is the one source", async () => {
    const sent = { "x-real-ip": "203.0.113.7", "x-forwarded-for": "1.1.1.1", "x-operator-client-ip": "2.2.2.2", forwarded: "for=3.3.3.3" };
    const go = [
      () => sendCode(post({ email: "a@example.com" }, sent)),
      () => checkCode(post({ email: "a@example.com", code: "123456" }, sent)),
      () => setupOptions(post({}, sent)),
      () => setupVerify(post({}, sent)),
      () => signinOptions(post({}, sent)),
      () => signinVerify(post({}, sent)),
    ];
    say(401, { detail: "not accepted" });
    for (const g of go) {
      held();
      await g();
    }
    expect(calls).toHaveLength(6);
    for (const c of calls) {
      const names = Object.keys(c.headers).map((h) => h.toLowerCase());
      expect(names).not.toContain("x-forwarded-for");
      expect(names).not.toContain("forwarded");
      expect(c.headers["X-Operator-Client-IP"]).toBe("203.0.113.7");
      expect(JSON.stringify(c.headers)).not.toMatch(/1\.1\.1\.1|2\.2\.2\.2|3\.3\.3\.3/);
    }
  });

  it("🔴 an added header never replaces the credential", async () => {
    say(200, {});
    await callConsole("/x", { method: "GET" }, { authToken: SESSION, headers: { Authorization: "Bearer other", "X-More": "1" } });
    expect(calls[0].headers).toMatchObject({ Authorization: `Bearer ${SESSION}`, "X-More": "1" });
  });

  it("a false address is no address", () => {
    const of = (ip: string) => clientHeaders(new Request(ORIGIN, { headers: { "x-real-ip": ip } }));
    expect(of("2001:db8::1")).toEqual({ "X-Operator-Client-IP": "2001:db8::1" });
    for (const bad of ["", "1.2.3.4, 5.6.7.8", "localhost", "1.2.3"]) expect(of(bad)).toEqual({});
  });

  it("🔴 only the ticket is ever a credential, and never the shared key", async () => {
    say(401, { detail: "not accepted" });
    for (const [path, go] of Object.entries(ROUTES)) {
      held();
      jar.set("operator_session", SESSION);
      await go();
      const c = calls.at(-1)!;
      expect(c.path).toBe(path);
      expect(c.headers.Authorization).toBe(path.includes("register") ? `Bearer ${TICKET}` : undefined);
    }
    // With no ticket, no call leaves.
    const before = calls.length;
    for (const bad of [null, "", "cc_sess_x"]) {
      jar.clear();
      if (bad !== null) jar.set(SETUP_COOKIE, bad);
      expect((await setupOptions(post())).status).toBe(401);
      expect((await setupVerify(post())).status).toBe(401);
    }
    expect(calls).toHaveLength(before);
  });

  it("refuses a POST of another site, before a try is spent", async () => {
    held();
    for (const from of ["https://evil.test", "null", `${ORIGIN}.evil.test`]) {
      expect((await checkCode(post({ email: "a@example.com", code: "123456" }, { origin: from }))).status).toBe(403);
    }
    for (const site of ["cross-site", "same-site", "none"]) {
      expect((await checkCode(post({ email: "a@example.com", code: "123456" }, { "sec-fetch-site": site }))).status).toBe(403);
    }
    expect(calls).toEqual([]);
    // A caller that is no browser sends neither. The Console decides.
    say(401, { detail: "not accepted" });
    const bare = new Request(`${ORIGIN}/api`, { method: "POST", body: JSON.stringify({ email: "a@example.com", code: "123456" }) });
    expect(bare.headers.get("origin")).toBeNull();
    expect((await checkCode(bare)).status).toBe(401);
    expect((await checkCode(post({ email: "a@example.com", code: "123456" }, { "sec-fetch-site": "same-origin" }))).status).toBe(401);
    expect(calls).toHaveLength(2);
  });

  it("takes an origin only in the form that a browser sends", () => {
    const of = (o: string) => consoleOrigin({ OPERATOR_CONSOLE_ORIGIN: o });
    for (const good of ["https://operator.example.test", "https://operator.example.test:8443", "http://localhost:3450"]) expect(of(good)).toBe(good);
    for (const bad of ["", "https://x.test:443", "http://localhost:80", "https://x.test:99999", "https://a..b", "https://x.test/", "http://x.test", "https://X.test"]) expect(of(bad), bad).toBeNull();
  });

  it("a bad form spends no try, and spaces in a code are fine", async () => {
    for (const code of ["", "12345", "1234567", "abcdef", 123456, null]) {
      expect((await checkCode(post({ email: "a@example.com", code }))).status).toBe(400);
    }
    for (const email of ["", "nobody", 5]) expect((await sendCode(post({ email }))).status).toBe(400);
    for (const body of ["[]", "null", "{", "x".repeat(20_000)]) expect((await sendCode(post(body))).status).toBe(400);
    expect(calls).toEqual([]);
    say(401, { detail: "not accepted" });
    jar.set(CODE_FLOW_COOKIE, FLOW);
    await checkCode(post({ email: " a@example.com ", code: "123 456" }));
    expect(calls[0].body).toEqual({ email: "a@example.com", code: "123456", flow: FLOW });
  });
});

describe("the cookies", () => {
  it("🔴 test_the_ticket_and_the_flow_live_in_httponly_cookies, and no answer holds one", async () => {
    const read: string[] = [];
    const run = async (go: () => Promise<Response>) => read.push(await (await go()).text());
    say(202, { ok: true, more: "never passes" });
    await run(ROUTES["/operators/signin/code"]);
    say(200, { setup_token: TICKET, expires_at: LATER });
    await run(ROUTES["/operators/signin/code/verify"]);
    say(200, { challenge: "abc" });
    await run(ROUTES["/operators/signin/passkey/register/options"]);
    say(200, IN);
    await run(ROUTES["/operators/signin/passkey/register/verify"]);
    say(200, { flow: FLOW, options: { challenge: "abc" } });
    await run(ROUTES["/operators/signin/passkey/options"]);
    say(200, IN);
    await run(ROUTES["/operators/signin/passkey/verify"]);
    expect(read).toEqual(['{"ok":true}', '{"ok":true}', '{"options":{"challenge":"abc"}}', '{"ok":true}', '{"options":{"challenge":"abc"}}', '{"ok":true}']);
    const secret = sets.filter((x) => x.value !== "");
    expect(new Set(secret.map((x) => x.name))).toEqual(new Set([CODE_FLOW_COOKIE, SETUP_COOKIE, SETUP_FOR_COOKIE, PASSKEY_FLOW_COOKIE, "operator_session"]));
    for (const x of secret) expect(x.options, x.name).toMatchObject({ httpOnly: true, secure: true, sameSite: "lax" });
    // `__Host-` needs `Secure`, the path `/` and no domain, on a clear too.
    for (const name of [CODE_FLOW_COOKIE, PASSKEY_FLOW_COOKIE, SETUP_COOKIE, SETUP_FOR_COOKIE]) {
      const mine = sets.filter((x) => x.name === name);
      expect(name).toMatch(/^__Host-/);
      expect(mine.some((x) => x.options.maxAge === 0), name).toBe(true);
      for (const x of mine) {
        expect(x.options).toMatchObject({ secure: true, path: "/" });
        expect(x.options).not.toHaveProperty("domain");
      }
    }
    for (const name of [SETUP_COOKIE, SETUP_FOR_COOKIE]) {
      expect(secret.find((x) => x.name === name)!.options.expires).toEqual(new Date(LATER));
    }
    // Signed in: no part of the way in is left.
    expect([...jar.keys()]).toEqual(["operator_session"]);
  });

  it("🔴 a refused send keeps the flow, because the live code belongs to it", async () => {
    say(202, { ok: true });
    await ROUTES["/operators/signin/code"]();
    const flow = jar.get(CODE_FLOW_COOKIE);
    expect(flow).toMatch(/^[\w-]{43}$/);
    say(429, { detail: "Too many requests." }, { "retry-after": "3600" });
    await ROUTES["/operators/signin/code"]();
    expect(calls.map((c) => c.body?.flow)).toEqual([flow, flow]);
    jar.set(CODE_FLOW_COOKIE, "short");
    await ROUTES["/operators/signin/code"]();
    expect(calls[2].body?.flow).toMatch(/^[\w-]{43}$/);
  });

  it("🔴 a ticket opens no page: the older ways in go, and each gate says no", async () => {
    vi.stubEnv("OPERATOR_PASSPHRASE_FALLBACK", "1");
    vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", "a-long-passphrase");
    jar.set("operator_session", SESSION);
    jar.set("operator_staff", "a-long-passphrase");
    say(200, { setup_token: TICKET, expires_at: LATER });
    await ROUTES["/operators/signin/code/verify"]();
    expect([...jar.keys()]).toEqual([SETUP_COOKIE, SETUP_FOR_COOKIE]);
    // The old session ends on the Console too, with its own token.
    expect(calls.at(-1)).toMatchObject({ path: "/operators/session", headers: { Authorization: `Bearer ${SESSION}` } });
    expect((await gate()).ok).toBe(false);
    expect((await staffSession()).ok).toBe(false);
    // Each page sends the person to the sign-in page, and it draws this step only.
    const page = await html({ use: "code" });
    expect(page).toContain("Set up a passkey");
    expect(page).toContain("a@example.com");
    expect(page).not.toMatch(/Email me a code|Staff passphrase|Sign in with a passkey/);
  });

  it("🔴 a Console that cannot end the old session stops nobody", async () => {
    const real = globalThis.fetch;
    for (const end of [() => Promise.reject(new TypeError("network")), async () => new Response("{}", { status: 500 })]) {
      vi.stubGlobal("fetch", (url: string, init: { method?: string }) => (init.method === "DELETE" ? end() : real(url, init)));
      jar.clear();
      jar.set("operator_session", SESSION);
      say(200, { setup_token: TICKET, expires_at: LATER });
      expect((await ROUTES["/operators/signin/code/verify"]()).status).toBe(200);
      expect([...jar.keys()]).toEqual([SETUP_COOKIE, SETUP_FOR_COOKIE]);
    }
  });

  it("🔴 a sign-in over a live session ends the old one on the Console, with its own token", async () => {
    const older = `cc_sess_${"o".repeat(20)}`;
    const real = globalThis.fetch;
    for (const path of ["/operators/signin/passkey/verify", "/operators/signin/passkey/register/verify"] as const) {
      for (const works of [true, false]) {
        vi.stubGlobal("fetch", async (url: string, init: { method?: string }) => {
          const res = await real(url, init as RequestInit);
          if (init.method === "DELETE" && !works) throw new TypeError("network");
          return res;
        });
        calls = [];
        held();
        jar.set("operator_session", older);
        say(200, IN);
        expect((await ROUTES[path]()).status).toBe(200);
        expect(calls.map((c) => c.path)).toEqual([path, "/operators/session"]);
        expect(calls[1].headers.Authorization).toBe(`Bearer ${older}`);
        expect(jar.get("operator_session")).toBe(SESSION);
      }
    }
    // A refused passkey ends nothing: the person stays signed in.
    calls = [];
    held();
    say(401, { detail: "not accepted" });
    await ROUTES["/operators/signin/passkey/verify"]();
    expect(calls.map((c) => c.path)).toEqual(["/operators/signin/passkey/verify"]);
    expect(jar.get("operator_session")).toBe(SESSION);
  });

  it("🔴 off: a sign-out sets no cookie of the new sign-in", async () => {
    vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "");
    say(200, {});
    held();
    await signOut();
    expect(sets.filter((x) => x.name.startsWith("__Host-"))).toEqual([]);
  });

  it("the flow of a code lives one hour, and the flow of a passkey 5 minutes", async () => {
    say(202, { ok: true });
    await ROUTES["/operators/signin/code"]();
    say(200, { flow: FLOW, options: { challenge: "abc" } });
    await ROUTES["/operators/signin/passkey/options"]();
    expect(sets.filter((x) => x.value).map((x) => [x.name, x.options.maxAge])).toEqual([[CODE_FLOW_COOKIE, 3600], [PASSKEY_FLOW_COOKIE, 300]]);
  });

  it("a flow of a passkey works one time, and a late answer says so", async () => {
    jar.set(PASSKEY_FLOW_COOKIE, FLOW);
    say(401, { detail: "not accepted" });
    expect(await (await ROUTES["/operators/signin/passkey/verify"]()).json()).toEqual({ kind: "try", error: WORDS.signin });
    expect(calls[0].body).toEqual({ flow: FLOW, credential: { id: "c" } });
    expect(await (await ROUTES["/operators/signin/passkey/verify"]()).json()).toEqual({ kind: "try", error: WORDS.slow });
    expect(calls).toHaveLength(1);
  });

  it("a sign-out and the passphrase end the set-up", async () => {
    held();
    await signOut();
    expect(jar.has(SETUP_COOKIE)).toBe(false);
    expect(jar.has(SETUP_FOR_COOKIE)).toBe(false);
    held();
    vi.stubEnv("OPERATOR_PASSPHRASE_FALLBACK", "1");
    vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", "a-long-passphrase");
    expect((await oldSignin(post({ secret: "a-long-passphrase" }))).status).toBe(200);
    expect(jar.has(SETUP_COOKIE)).toBe(false);
  });
});

describe("the refusals", () => {
  const read = async (go: () => Promise<Response>) => {
    const res = await go();
    return { status: res.status, ...((await res.json()) as object) };
  };

  it("a dead ticket starts again, and a refused passkey keeps the ticket", async () => {
    say(401, { detail: "not accepted" });
    held();
    expect(await read(ROUTES["/operators/signin/passkey/register/verify"])).toEqual({ status: 401, kind: "try", error: WORDS.setup });
    expect(jar.get(SETUP_COOKIE)).toBe(TICKET);
    expect(await read(ROUTES["/operators/signin/passkey/register/options"])).toEqual({ status: 401, kind: "again", error: WORDS.ended });
    expect(jar.has(SETUP_COOKIE)).toBe(false);
  });

  it("each status has words, and the text of the Console never passes", async () => {
    const go = ROUTES["/operators/signin/code/verify"];
    say(401, { detail: "not accepted" });
    expect(await read(go)).toMatchObject({ status: 401, error: WORDS.code });
    say(429, { detail: "x" }, { "retry-after": "600" });
    expect(await read(go)).toMatchObject({ status: 429, kind: "wait", error: "Too many tries. Try again in 10 minutes." });
    say(404, { detail: "Not Found" });
    expect(await read(go)).toMatchObject({ status: 503, kind: "setup", error: "Sign-in is not configured on this deployment. Set OPERATOR_PASSKEY_SIGNIN." });
    say(503, { detail: "OPERATOR_MAIL_FROM has no value, or a wrong value. The sign-in is not configured" });
    expect(await read(go)).toMatchObject({ kind: "setup", error: "Sign-in is not configured on this deployment. Set OPERATOR_MAIL_FROM." });
    for (const [status, body] of [[503, { detail: "the sign-in does not work now" }], [500, "<html>secret-words"], [200, "not json 123456"], [200, {}], [200, { setup_token: SESSION, expires_at: LATER }], [200, { setup_token: TICKET, expires_at: "soon" }]] as const) {
      say(status, body);
      expect(await read(go)).toEqual({ status: 503, kind: "try", error: WORDS.broken });
    }
    expect(jar.has(SETUP_COOKIE)).toBe(false);
  });

  it("🔴 no cache keeps an answer, good or refused", async () => {
    const good: Record<string, unknown> = {
      "/operators/signin/code": { ok: true },
      "/operators/signin/code/verify": { setup_token: TICKET, expires_at: LATER },
      "/operators/signin/passkey/register/options": { challenge: "abc" },
      "/operators/signin/passkey/options": { flow: FLOW, options: { challenge: "abc" } },
    };
    for (const [path, go] of Object.entries(ROUTES)) {
      for (const [status, body] of [[200, good[path] ?? IN], [401, {}], [503, {}]] as const) {
        held();
        say(path.endsWith("/code") && status === 200 ? 202 : status, body);
        const res = await go();
        expect(res.ok, `${path} ${status}`).toBe(status === 200);
        expect(res.headers.get("cache-control"), `${path} ${status}`).toBe("no-store");
      }
    }
  });

  it("🔴 the answer to a send does not depend on the address", async () => {
    for (const [status, body] of [[202, { ok: true }], [429, {}], [503, {}]] as const) {
      const seen = [];
      for (const email of ["staff@example.com", "nobody@example.net"]) {
        say(status, body, { "retry-after": "60" });
        jar.set(CODE_FLOW_COOKIE, FLOW);
        sets = [];
        const res = await sendCode(post({ email }));
        seen.push({ status: res.status, headers: [...res.headers], body: await res.text(), sets });
      }
      expect(seen[0]).toEqual(seen[1]);
    }
  });

  it("a session route takes only a session token", async () => {
    held();
    say(200, { ...IN, token: TICKET });
    expect((await ROUTES["/operators/signin/passkey/register/verify"]()).status).toBe(503);
    expect((await ROUTES["/operators/signin/passkey/verify"]()).status).toBe(503);
    expect(jar.has("operator_session")).toBe(false);
  });

  it("a Console that is away, or not set, is no crash", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new Error("ECONNREFUSED a@example.com");
    });
    expect(await read(ROUTES["/operators/signin/code"])).toEqual({ status: 503, kind: "try", error: WORDS.broken });
    vi.stubEnv("CUSTOMER_CONSOLE_URL", "");
    expect(await read(ROUTES["/operators/signin/code"])).toMatchObject({ status: 503, kind: "setup" });
  });

  it("the wait is in minutes", () => {
    expect(waitWords("60")).toBe("Too many tries. Try again in 1 minute.");
    expect(waitWords("601")).toBe("Too many tries. Try again in 11 minutes.");
    for (const none of [undefined, null, "", "soon", "-5"]) expect(waitWords(none)).toBe("Too many tries. Wait, then try again.");
  });

  it("🔴 no code and no ticket goes to a log", async () => {
    const said: unknown[] = [];
    for (const name of ["log", "info", "warn", "error"] as const) vi.spyOn(console, name).mockImplementation((...a) => void said.push(...a));
    for (const [status, body] of [[401, {}], [500, "123456"], [200, "123456"], [200, { setup_token: TICKET, expires_at: LATER }]] as const) {
      say(status, body);
      for (const go of Object.values(ROUTES)) {
        held();
        await go();
      }
    }
    vi.restoreAllMocks();
    expect(said).toEqual([]);
  });
});

describe("a tab of before the flip", () => {
  it("🔴 reads \"Sign-in changed\", in the old script", async () => {
    // The old form writes its own words over a 403, and it prints `detail` else.
    for (const word of ["on", "yes"]) {
      vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", word);
      for (const source of ["", "google"]) {
        vi.stubEnv("OPERATOR_TOKEN_SOURCE", source);
        const res = await oldSignin(post({ access_token: "t" }));
        expect([res.status, await res.json()]).toEqual([409, { detail: "Sign-in changed. Load this page again." }]);
      }
    }
    expect(calls).toEqual([]);
    // The Console was turned on first.
    vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "");
    vi.stubEnv("OPERATOR_TOKEN_SOURCE", "");
    say(403, { detail: "signin_moved" });
    expect((await oldSignin(post({ access_token: "t" }))).status).toBe(409);
    say(403, { detail: "not on the list" });
    expect((await oldSignin(post({ access_token: "t" }))).status).toBe(403);
  });
});

describe("the Google door", () => {
  const google = () => {
    vi.stubEnv("OPERATOR_TOKEN_SOURCE", "google");
    vi.stubEnv("OPERATOR_GOOGLE_CLIENT_ID", "client.apps.googleusercontent.com");
    vi.stubEnv("OPERATOR_GOOGLE_CLIENT_SECRET", "made-up");
  };
  const moved = `/login?error=${encodeURIComponent(WORDS.moved)}`;

  it("🔴 is shut by the setting of this app, also when the Console has it off", async () => {
    google();
    say(200, IN);
    for (const word of ["on", "yes"]) {
      vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", word);
      for (const go of [googleStart(), googleBack(new Request(`${ORIGIN}/api/operator/google/callback?code=c&state=s`))]) {
        expect((await go).headers.get("location")).toBe(ORIGIN + moved);
      }
    }
    expect(calls).toEqual([]);
    expect([...jar.keys()]).toEqual([]);
  });

  it("says the same when the Console was turned on first", async () => {
    google();
    vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "");
    await googleStart();
    const flow = sets.find((x) => x.name === "operator_google_flow")!;
    jar.set(flow.name, flow.value);
    const state = flow.value.split(".")[0];
    vi.stubGlobal("fetch", async (url: string) =>
      String(url).includes("googleapis") ? Response.json({ id_token: "made-up" }) : Response.json({ detail: "signin_moved" }, { status: 403 }));
    const res = await googleBack(new Request(`${ORIGIN}/api/operator/google/callback?code=c&state=${state}`));
    expect(res.headers.get("location")).toBe(ORIGIN + moved);
    expect(jar.has("operator_session")).toBe(false);
  });
});

describe("the page", () => {
  it("has one main act on each step", async () => {
    const mains = (page: string) => (page.match(/<button[^>]*class="[^"]*main/g) ?? []).length;
    expect(await html()).toContain("Sign in with a passkey");
    expect(await html()).toContain('href="/login?use=code"');
    expect(await html({ use: "code" })).toContain("Email me a code");
    for (const p of [{}, { use: "code" }]) expect(mains(await html(p))).toBe(1);
    jar.set(SETUP_COOKIE, TICKET);
    // With no address, the step cannot say whose passkey it is.
    expect(await html()).toContain("Sign in with a passkey");
    jar.set(SETUP_FOR_COOKIE, "a@example.com");
    expect(await html()).toContain("Set up a passkey");
    expect(mains(await html())).toBe(1);
  });

  it("🔴 test_the_passphrase_works_with_passkey_signin_on, and it does not take the focus", async () => {
    expect(await html()).not.toContain("Staff passphrase");
    vi.stubEnv("OPERATOR_PASSPHRASE_FALLBACK", "1");
    vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", "a-long-passphrase");
    const page = await html();
    expect(page).toContain("Staff passphrase");
    expect(page).not.toContain("autofocus");
    expect((await oldSignin(post({ secret: "a-long-passphrase" }))).status).toBe(200);
    expect((await staffSession()).ok).toBe(true);
    // On a box with no staff sessions it is the one door, so it stays.
    vi.stubEnv("OPERATOR_PASSPHRASE_FALLBACK", "");
    vi.stubEnv("OPERATOR_IDENTITY_ENABLED", "");
    expect(await html()).toContain("Staff passphrase");
  });

  it("🔴 no page script reads a ticket, a flow id or a token", () => {
    for (const f of ["app/login/PasskeyIn.tsx", "app/login/CodeIn.tsx", "app/login/PasskeySetup.tsx", "app/ui/MyPasskeys.tsx", "lib/passkeySetup.ts", "lib/myPasskeys.ts"]) {
      const src = readFileSync(new URL(`../${f}`, import.meta.url), "utf-8");
      if (f.startsWith("app/")) expect(src).toContain('"use client"');
      expect(src, f).not.toMatch(/document\.cookie|localStorage|sessionStorage|setup_token|\bflow\b|console\.\w+\(|lib\/passkeySignin/);
    }
  });

  it("reads a refusal, also one that is not JSON", async () => {
    expect(await answerOf(new Response('{"kind":"again","error":"E"}', { status: 401 }))).toEqual({ ok: false, error: "E", again: true });
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("network");
    });
    expect(await send("/x")).toEqual({ ok: false, error: NO_ANSWER, again: false });
    expect(await answerOf(new Response("<html>", { status: 502 }))).toEqual({ ok: false, error: "Sign-in failed (502).", again: false });
  });
});

describe("the passkeys of a person who is signed in (part 2)", () => {
  const ADD = [() => addOptions(post()), () => addVerify(post({ credential: { id: "c" } }))];
  const ctx = { params: Promise.resolve({ id: "x/1" }) };

  it("🔴 an add goes with the own session, and it changes no cookie", async () => {
    jar.set("operator_session", SESSION);
    say(200, { challenge: "AQ" });
    for (const add of ADD) expect((await add()).status).toBe(200);
    expect(calls.map((c) => c.path)).toEqual(["/operators/signin/passkey/register/options", "/operators/signin/passkey/register/verify"]);
    for (const c of calls) expect(JSON.stringify(c.headers)).toContain(SESSION);
    expect(sets).toEqual([]);
  });

  it("the name of the passkey goes with it, and a bad name stops nothing", async () => {
    jar.set("operator_session", SESSION);
    say(200, { passkey: { id: "1" } });
    for (const [label, sent] of [["Chrome on Mac", "Chrome on Mac"], ["x".repeat(99), "x".repeat(60)], [7, undefined], [" ", undefined], ["a\nb", undefined], ["a\u2028b", undefined], ["José’s Mac", "José’s Mac"]]) {
      calls = [];
      expect((await addVerify(post({ credential: { id: "c" }, label }))).status).toBe(200);
      expect(calls[0].body).toEqual({ credential: { id: "c" }, ...(sent ? { label: sent } : {}) });
    }
  });

  it("🔴 with no person, nothing goes to the Console, and never the shared key", async () => {
    for (const add of ADD) expect((await add()).status).toBe(401);
    // The passphrase names nobody.
    vi.stubEnv("OPERATOR_PASSPHRASE_FALLBACK", "1");
    vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", "a-long-secret-for-a-test");
    jar.set("operator_staff", "a-long-secret-for-a-test");
    for (const add of ADD) expect((await add()).status).toBe(403);
    expect(calls).toEqual([]);
  });

  it("🔴 another site and an off setting add nothing", async () => {
    jar.set("operator_session", SESSION);
    expect((await addOptions(post({}, { origin: "https://evil.example" }))).status).toBe(403);
    vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "off");
    for (const add of ADD) expect((await add()).status).toBe(404);
    expect(calls).toEqual([]);
  });

  it("🔴 a removal and a reset start on a page of this console only", async () => {
    jar.set("operator_session", SESSION);
    say(200, {});
    for (const act of [removeOne, reset]) {
      calls = [];
      expect((await act(post({ reason: "r" }, { origin: "https://other.example" }), ctx)).status).toBe(403);
      expect((await act(post({ reason: "r" }, { "sec-fetch-site": "same-site" }), ctx)).status).toBe(403);
      expect(calls).toEqual([]);
      expect((await act(post({ reason: "r" }, { "sec-fetch-site": "same-origin" }), ctx)).status).toBe(200);
    }
  });

  it("🔴 an old session keeps its cookie, and the page hears \"again\"", async () => {
    jar.set("operator_session", SESSION);
    say(401, { detail: "not accepted" });
    for (const add of ADD) {
      const res = await add();
      expect(res.status).toBe(401);
      expect(await res.json()).toEqual({ kind: "again", error: WORDS.fresh });
    }
    const gone = await removeOne(post(), ctx);
    expect([gone.status, await gone.json()]).toEqual([401, { detail: "not accepted" }]);
    expect(jar.get("operator_session")).toBe(SESSION);
  });

  it("a reset sends the reason with the own session, and the id stays one part of the path", async () => {
    jar.set("operator_session", SESSION);
    say(200, { removed: 1, sessions_ended: 1, setup_open_until: LATER });
    expect((await reset(post({ reason: "lost phone" }), ctx)).status).toBe(200);
    expect(calls[0]).toMatchObject({ path: "/operators/x%2F1/passkeys/reset", body: { reason: "lost phone" } });
    expect(JSON.stringify(calls[0].headers)).toContain(SESSION);
  });
});
