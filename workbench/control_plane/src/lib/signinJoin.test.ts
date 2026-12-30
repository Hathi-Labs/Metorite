// SGN-4d-1 (task 7269): the list and the press, through the real route handlers,
// with real Auth.js tokens. Only the network is a stub.
import { encode } from "next-auth/jwt";
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SECRET = vi.hoisted(() => "join-test-secret-at-least-32-characters!");
vi.mock("@/auth", () => ({ auth: async () => null, isAuthEnabled: true, SESSION_SECRET: SECRET }));

import { GET } from "@/app/api/join/companies/route";
import { POST } from "@/app/api/join/route";

const SESSION = "__Secure-authjs.session-token";
const GOOGLE = { provider: "google", email_verified: true, xms_edov: false };
const ACME = { id: "org-1", name: "Acme", owner: "o@acme.example", members: 3 };
const net = vi.fn();

const token = (email: string, proof: unknown = { ...GOOGLE, at: 1 }, name = "Ada") =>
  encode({ token: { email, name, ...(proof ? { proof } : {}) }, salt: SESSION, secret: SECRET, maxAge: 3600 });

function request(cookies: Record<string, string>, init: { body?: unknown; site?: string | null } = {}) {
  const headers = new Headers({
    cookie: Object.entries(cookies).map(([k, v]) => `${k}=${v}`).join("; "),
    // A browser may send these. No route may read them.
    "X-User-Email": "victim@acme.example",
  });
  if (init.site !== null) headers.set("sec-fetch-site", init.site ?? "same-origin");
  return new NextRequest("https://app.metorite.test/api/join?company=q&email=victim@acme.example", {
    method: init.body === undefined ? "GET" : "POST",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}
const list = async (cookies: Record<string, string>) => GET(request(cookies));
const press = async (cookies: Record<string, string>, body: unknown = { company: "org-1" }, site?: string | null) =>
  POST(request(cookies, { body, site }));
const both = [
  ["the list", "answer", list],
  ["the press", "join", press],
] as const;
const answered = (body: unknown, status = 200) =>
  net.mockImplementation(async () => Response.json(body, { status }));
/** The one call that went out: the path, the person and the body. */
function sent() {
  expect(net).toHaveBeenCalledTimes(1);
  const [url, init] = net.mock.calls[0];
  return {
    path: new URL(url).pathname,
    who: new Headers(init.headers).get("X-User-Email"),
    body: JSON.parse(init.body),
  };
}

beforeEach(() => {
  net.mockReset();
  vi.stubGlobal("fetch", net);
  vi.stubEnv("SIGNIN_LANDING_ENABLED", "true");
  vi.stubEnv("GATEWAY_RETRY_DEADLINE_MS", "0");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("what goes to the gateway", () => {
  it("the list sends the proof of the token, and nothing of the browser", async () => {
    answered({ answer: "choose", companies: [{ ...ACME, secret: "x" }] });
    const res = await list({ [SESSION]: await token("ada@acme.example") });
    expect(res.status).toBe(200);
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(await res.json()).toEqual({ answer: "choose", companies: [ACME] });
    expect(sent()).toEqual({ path: "/signin/companies", who: "ada@acme.example", body: { landing: GOOGLE } });
  });

  it("the press sends the company, and drops each other key of the body", async () => {
    answered({ join: "open", detail: "x" });
    const res = await press({ [SESSION]: await token("ada@acme.example", undefined, "A".repeat(300)) }, {
      company: " org-1 ", email: "victim@acme.example", display_name: "Boss", role: "owner",
      landing: { provider: "google", email_verified: true }, proof: { provider: "resend", at: 2 },
    });
    expect(await res.json()).toEqual({ join: "open" });
    expect(sent()).toEqual({
      path: "/signin/join",
      who: "ada@acme.example",
      body: { company: "org-1", display_name: "A".repeat(200), landing: GOOGLE },
    });
  });

  it.each(both)("%s takes the address and the proof of ONE account of the switcher", async (_n, _k, call) => {
    answered({ answer: "none", join: "open" });
    const code = { provider: "resend", email_verified: false, xms_edov: false };
    const jar = {
      [SESSION]: await token("active@one.example", { ...code, at: 5 }),
      "__Host-mt-acct-0": await token("other@two.example"),
      "__Host-mt-acct-1": await token("active@one.example"),
      "mt-acct-2": await token("third@three.example"),
    };
    await call(jar);
    expect(sent()).toMatchObject({ who: "active@one.example", body: { landing: code } });
  });

  it.each(both)("%s of an account with no proof never borrows the proof of a slot", async (_n, key, call) => {
    const jar = {
      [SESSION]: await token("active@one.example", null),
      "__Host-mt-acct-0": await token("active@one.example"),
    };
    answered({ answer: "sign-in-again", companies: [] });
    const res = await call(jar);
    expect(await res.json()).toEqual({ [key]: "sign-in-again" });
    expect(res.status).toBe(200);
    // SGN-4d-2: the list asks with empty claims. The press asks nothing.
    if (key === "join") expect(net).not.toHaveBeenCalled();
    else expect(sent()).toEqual({ path: "/signin/companies", who: "active@one.example", body: { landing: {} } });
  });

  it("the list with no proof reads a 404 as off, and passes no other word on", async () => {
    const jar = { [SESSION]: await token("ada@acme.example", null) };
    answered({ detail: "Not Found" }, 404);
    expect(await (await list(jar)).json()).toEqual({ answer: "off" });
    // A gateway that names a company with no proof is a fault, and never a list.
    for (const body of [{ answer: "choose", companies: [ACME] }, { answer: "none", companies: [] }]) {
      answered(body);
      expect(await (await list(jar)).json()).toEqual({ answer: "could-not-check" });
    }
    net.mockRejectedValue(new TypeError("fetch failed"));
    expect((await list(jar)).status).toBe(503);
  });
});

describe("who may ask", () => {
  it.each(both)("%s needs a good session", async (_n, _k, call) => {
    for (const jar of [{}, { [SESSION]: "forged" }, { "__Host-mt-acct-0": await token("a@x.example") }]) {
      expect((await call(jar as Record<string, string>)).status).toBe(401);
    }
    expect(net).not.toHaveBeenCalled();
  });

  it.each(both)("%s tells a session in chunks to sign in again, and never 401", async (_n, key, call) => {
    // A Microsoft session from before task 7269 holds a photo, so Auth.js cut it.
    const raw = await token("ada@acme.example");
    const slot = await token("other@two.example");
    for (const name of [SESSION, "authjs.session-token"]) {
      const jar = { [`${name}.0`]: raw.slice(0, 99), [`${name}.1`]: raw.slice(99), "__Host-mt-acct-0": slot };
      const res = await call(jar);
      expect([res.status, await res.json()]).toEqual([200, { [key]: "sign-in-again" }]);
      vi.stubEnv("SIGNIN_LANDING_ENABLED", "");
      expect(await (await call(jar)).json()).toEqual({ [key]: "off" });
      vi.stubEnv("SIGNIN_LANDING_ENABLED", "true");
    }
    expect(net).not.toHaveBeenCalled();
    // A chunk that stayed beside a whole cookie changes nothing.
    answered({ answer: "none", join: "open" });
    await call({ [SESSION]: raw, [`${SESSION}.0`]: "old", "authjs.session-token.0": "old" });
    expect(sent().who).toBe("ada@acme.example");
  });

  it.each(["cross-site", "same-site", "none", null])("the press refuses the origin %s", async (site) => {
    const res = await press({ [SESSION]: await token("ada@acme.example") }, undefined, site);
    expect(res.status).toBe(403);
    expect(net).not.toHaveBeenCalled();
  });

  it.each([{}, { company: "" }, { company: "  " }, { company: 1 }, { company: ["org-1"] },
    { company: "x".repeat(65) }, []])("the press refuses the body %j", async (body) => {
    const res = await press({ [SESSION]: await token("ada@acme.example") }, body);
    expect(res.status).toBe(400);
    expect(net).not.toHaveBeenCalled();
  });
});

describe("the answers that are not an answer", () => {
  it.each(both)("%s reads a 404 as off, and asks nothing with the flag off here", async (_n, key, call) => {
    const jar = { [SESSION]: await token("ada@acme.example") };
    answered({ detail: "Not Found" }, 404);
    expect(await (await call(jar)).json()).toEqual({ [key]: "off" });
    expect(net).toHaveBeenCalledTimes(1);
    vi.stubEnv("SIGNIN_LANDING_ENABLED", "");
    expect(await (await call(jar)).json()).toEqual({ [key]: "off" });
    expect(net).toHaveBeenCalledTimes(1);
  });

  it.each(both)("%s says could-not-check for each fault, and never an empty list", async (_n, key, call) => {
    const jar = { [SESSION]: await token("ada@acme.example") };
    const faults: (() => unknown)[] = [
      ...[500, 502, 503, 401, 403, 422, 429].map((s) => () => answered({ answer: "none", join: "open" }, s)),
      () => net.mockRejectedValue(new TypeError("fetch failed")),
      () => net.mockResolvedValue(new Response("<html>", { status: 200 })),
      ...[null, [], {}, { answer: "x", join: "x" }, { answer: 1, join: 1 }].map((b) => () => answered(b)),
    ];
    for (const fault of faults) {
      net.mockReset();
      fault();
      const res = await call(jar);
      expect([res.status, await res.json()]).toEqual([503, { [key]: "could-not-check" }]);
      expect(net).toHaveBeenCalledTimes(1);
    }
  });

  it("a list with a row that we cannot read is a fault, and not a shorter list", async () => {
    const jar = { [SESSION]: await token("ada@acme.example") };
    for (const companies of [undefined, [], [ACME, { ...ACME, owner: null }], [ACME, null]]) {
      answered({ answer: "choose", companies });
      expect((await list(jar)).status).toBe(503);
    }
  });

  it("passes each word of the gateway", async () => {
    const jar = { [SESSION]: await token("ada@acme.example") };
    for (const word of ["none", "sign-in-again"]) {
      answered({ answer: word, companies: [] });
      expect(await (await list(jar)).json()).toEqual({ answer: word });
    }
    for (const word of ["open", "seat-waiting", "requested", "ask-admin", "try-again", "not-ready",
      "not-open", "sign-in-again"]) {
      answered({ join: word });
      expect(await (await press(jar)).json()).toEqual({ join: word });
    }
  });
});
