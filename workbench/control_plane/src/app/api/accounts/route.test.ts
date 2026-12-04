/**
 * MT-1k slice A2, rule 2 and the swap: the `/api/accounts/*` routes, through
 * the real handlers, with real Auth.js tokens.
 *
 * The idiom of `invite.test.ts`: mock `@/auth`, stub the gateway `fetch`, call
 * the handler. Each case is written so the obvious wrong build fails it.
 */
import { encode } from "next-auth/jwt";
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SECRET = vi.hoisted(() => "route-test-secret-at-least-32-characters!");
/** Who Auth.js says is signed in. The GET route checks it against the cookie. */
const authed = vi.hoisted(() => ({ email: null as string | null }));

vi.mock("@/auth", () => ({
  auth: async () => (authed.email ? { user: { email: authed.email } } : null),
  isAuthEnabled: true,
  SESSION_SECRET: SECRET,
}));

import { GET } from "./route";
import { POST } from "./[action]/route";

const SESSION = "__Secure-authjs.session-token";
const HOST = "app.metorite.test";
const DAY = 86400;

/** ⚠️ `encode` sets `exp` from `maxAge`, as for a real sign-in. */
async function token(email: string, expInSeconds = DAY) {
  return encode({
    token: { email, name: email.split("@")[0] },
    salt: SESSION,
    secret: SECRET,
    maxAge: expInSeconds,
  });
}

function request(
  path: string,
  cookies: Record<string, string>,
  init: { method?: string; body?: unknown; fetchSite?: string | null } = {},
) {
  const headers = new Headers();
  if (init.fetchSite !== null) headers.set("sec-fetch-site", init.fetchSite ?? "same-origin");
  headers.set("cookie", Object.entries(cookies).map(([k, v]) => `${k}=${v}`).join("; "));
  return new NextRequest(`https://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

const post = (action: string, cookies: Record<string, string>, init: Parameters<typeof request>[2] = {}) =>
  POST(request(`/api/accounts/${action}`, cookies, { method: "POST", ...init }), {
    params: Promise.resolve({ action }),
  });

/** name → value of every cookie a response sets. An empty value is a delete. */
function setCookies(res: Response): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of res.headers.getSetCookie()) {
    const [pair] = line.split(";");
    const i = pair.indexOf("=");
    out[pair.slice(0, i)] = pair.slice(i + 1);
  }
  return out;
}

beforeEach(() => {
  process.env.ACCOUNT_SWITCHER_ENABLED = "true";
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      const who = new Headers(init?.headers).get("X-User-Email");
      return Response.json({
        organization: { id: `id-of-${who}`, slug: `slug-of-${who}`, display_name: `Org of ${who}` },
      });
    }),
  );
});

afterEach(() => {
  authed.email = null;
  delete process.env.ACCOUNT_SWITCHER_ENABLED;
  vi.unstubAllGlobals();
});

describe("the flag", () => {
  it("answers enabled:false and refuses every write while it is off", async () => {
    delete process.env.ACCOUNT_SWITCHER_ENABLED;
    const cookies = { [SESSION]: await token("a@one.test") };
    expect(await (await GET(request("/api/accounts", cookies))).json()).toEqual({ enabled: false });
    expect((await post("stash", cookies)).status).toBe(404);
  });
});

describe("rule 2: same origin and a good session", () => {
  it("refuses a write from another site", async () => {
    const cookies = { [SESSION]: await token("a@one.test") };
    const res = await post("stash", cookies, { fetchSite: "cross-site" });
    expect(res.status).toBe(403);
    expect(setCookies(res)).toEqual({});
  });

  it("refuses a write from a sibling subdomain, such as the operator console", async () => {
    const cookies = { [SESSION]: await token("a@one.test") };
    expect((await post("stash", cookies, { fetchSite: "same-site" })).status).toBe(403);
  });

  it("refuses a write with no Sec-Fetch-Site", async () => {
    const cookies = { [SESSION]: await token("a@one.test") };
    expect((await post("stash", cookies, { fetchSite: null })).status).toBe(403);
  });

  it("refuses a request whose session does not decode", async () => {
    expect((await post("stash", { [SESSION]: "forged" })).status).toBe(401);
    expect((await GET(request("/api/accounts", {}))).status).toBe(401);
  });
});

describe("stash, list and switch", () => {
  it("stash keeps the active token, unchanged, in a slot", async () => {
    const a = await token("a@one.test");
    const res = await post("stash", { [SESSION]: a });
    expect(res.status).toBe(200);
    expect(setCookies(res)).toEqual({ "__Host-mt-acct-0": a });
    const line = res.headers.getSetCookie()[0];
    expect(line).toMatch(/HttpOnly/i);
    expect(line).toMatch(/Secure/i);
    expect(line).toMatch(/SameSite=lax/i);
  });

  it("lists the other accounts with their organizations, never the active one", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const res = await GET(
      request("/api/accounts?orgs=1", { [SESSION]: a, "__Host-mt-acct-0": a, "__Host-mt-acct-2": b }),
    );
    // R7 fence `accounts-orgs-shape`: with `?orgs=1`, each account carries
    // the id an org-aware link names, read AS that account.
    expect(await res.json()).toEqual({
      enabled: true,
      active: {
        email: "a@one.test",
        name: "a",
        organization_id: "id-of-a@one.test",
        organization_slug: "slug-of-a@one.test",
      },
      others: [
        {
          slot: 2,
          email: "b@two.test",
          name: "b",
          organization: "Org of b@two.test",
          organization_id: "id-of-b@two.test",
          organization_slug: "slug-of-b@two.test",
        },
      ],
    });
  });

  it("keeps the plain list as it was, and asks the gateway nothing", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const res = await GET(request("/api/accounts", { [SESSION]: a, "__Host-mt-acct-2": b }));
    expect(await res.json()).toEqual({
      enabled: true,
      active: { email: "a@one.test", name: "a" },
      others: [{ slot: 2, email: "b@two.test", name: "b", organization: null }],
    });
    expect(fetch).not.toHaveBeenCalled();
  });

  it("names no organization for an account whose read fails", async () => {
    authed.email = "a@one.test";
    vi.stubGlobal("fetch", vi.fn(async () => new Response("down", { status: 502 })));
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const body = await (await GET(request("/api/accounts?orgs=1", { [SESSION]: a, "__Host-mt-acct-1": b }))).json();
    expect(body.others).toEqual([
      { slot: 1, email: "b@two.test", name: "b", organization: null, organization_id: null, organization_slug: null },
    ]);
    expect(body.active).toEqual({ email: "a@one.test", name: "a", organization_id: null, organization_slug: null });
  });

  it("refuses the list when Auth.js names someone other than the cookie", async () => {
    authed.email = "someone@else.test";
    const res = await GET(request("/api/accounts", { [SESSION]: await token("a@one.test") }));
    expect(res.status).toBe(401);
  });

  it("switch swaps the two tokens and clears a leftover copy", async () => {
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const res = await post(
      "switch",
      { [SESSION]: a, "__Host-mt-acct-0": a, "__Host-mt-acct-1": b },
      { body: { slot: 1 } },
    );
    expect(await res.json()).toEqual({ ok: true, email: "b@two.test" });
    expect(setCookies(res)).toEqual({
      [SESSION]: b,
      "__Host-mt-acct-1": a,
      "__Host-mt-acct-0": "",
    });
  });

  it("switch refuses an empty slot, an expired one, and a slot out of range", async () => {
    const a = await token("a@one.test");
    const old = await token("c@three.test", -60);
    const cookies = { [SESSION]: a, "__Host-mt-acct-1": old };
    expect((await post("switch", cookies, { body: { slot: 0 } })).status).toBe(409);
    expect((await post("switch", cookies, { body: { slot: 1 } })).status).toBe(409);
    expect((await post("switch", cookies, { body: { slot: 9 } })).status).toBe(409);
    expect((await post("switch", cookies, { body: { slot: "1" } })).status).toBe(409);
  });

  it("signout-all clears every slot and names every account it held", async () => {
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const res = await post("signout-all", { [SESSION]: a, "__Host-mt-acct-3": b });
    expect(await res.json()).toEqual({ ok: true, emails: ["a@one.test", "b@two.test"] });
    const set = setCookies(res);
    for (let i = 0; i < 4; i++) expect(set[`__Host-mt-acct-${i}`]).toBe("");
    expect(set[SESSION]).toBeUndefined();
  });
});

describe("remove forgets the removed account's push row of this browser (WS-66 PN-1)", () => {
  const ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-1";

  /** The gateway calls of the stub, as (method, url, acting email, body). */
  function gatewayCalls() {
    return vi.mocked(fetch).mock.calls.map(([url, init]) => ({
      method: init?.method ?? "GET",
      url: String(url),
      who: new Headers(init?.headers).get("X-User-Email"),
      body: init?.body ? JSON.parse(String(init.body)) : null,
    }));
  }

  it("deletes the slot account's row AS that account, then clears the slot", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const res = await post("remove", { [SESSION]: a, "__Host-mt-acct-2": b }, {
      body: { slot: 2, push_endpoint: ENDPOINT },
    });
    expect(res.status).toBe(200);
    expect(setCookies(res)).toEqual({ "__Host-mt-acct-2": "" });
    const calls = gatewayCalls();
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ method: "DELETE", who: "b@two.test", body: { endpoint: ENDPOINT } });
    expect(calls[0].url).toMatch(/\/push\/subscriptions$/);
  });

  it("never acts for the active account, sends nothing without an endpoint, and still removes on a gateway fault", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    // A leftover slot that holds the ACTIVE account: its row is mine, and I stay.
    await post("remove", { [SESSION]: a, "__Host-mt-acct-1": a }, { body: { slot: 1, push_endpoint: ENDPOINT } });
    // No endpoint, or one that is not https: nothing goes to the gateway.
    const b = await token("b@two.test");
    await post("remove", { [SESSION]: a, "__Host-mt-acct-2": b }, { body: { slot: 2 } });
    await post("remove", { [SESSION]: a, "__Host-mt-acct-2": b }, {
      body: { slot: 2, push_endpoint: "http://10.0.0.5/x" },
    });
    expect(gatewayCalls()).toEqual([]);
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new Error("gateway down");
    }));
    const res = await post("remove", { [SESSION]: a, "__Host-mt-acct-2": b }, {
      body: { slot: 2, push_endpoint: ENDPOINT },
    });
    expect(res.status).toBe(200);
    expect(setCookies(res)).toEqual({ "__Host-mt-acct-2": "" });
  });
});

describe("a stash that overwrites the oldest full slot forgets that account's push row (WS-66 PN-1)", () => {
  const ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-1";

  function gatewayCalls() {
    return vi.mocked(fetch).mock.calls.map(([url, init]) => ({
      method: init?.method ?? "GET",
      url: String(url),
      who: new Headers(init?.headers).get("X-User-Email"),
      body: init?.body ? JSON.parse(String(init.body)) : null,
    }));
  }

  /** Four full slots. Slot 2 holds the token that ends first, so it is the oldest. */
  async function fullSlots() {
    return {
      "__Host-mt-acct-0": await token("b@two.test", 4 * DAY),
      "__Host-mt-acct-1": await token("c@three.test", 3 * DAY),
      "__Host-mt-acct-2": await token("d@four.test", DAY),
      "__Host-mt-acct-3": await token("e@five.test", 2 * DAY),
    };
  }

  it("deletes the overwritten account's row AS that account, then stashes", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const res = await post("stash", { [SESSION]: a, ...(await fullSlots()) }, { body: { push_endpoint: ENDPOINT } });
    expect(res.status).toBe(200);
    expect(setCookies(res)).toEqual({ "__Host-mt-acct-2": a });
    const calls = gatewayCalls();
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ method: "DELETE", who: "d@four.test", body: { endpoint: ENDPOINT } });
    expect(calls[0].url).toMatch(/\/push\/subscriptions$/);
  });

  it("forgets nobody for an empty slot, the active account's own slot, or no endpoint", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    // A free slot: nobody leaves.
    await post("stash", { [SESSION]: a, "__Host-mt-acct-0": b }, { body: { push_endpoint: ENDPOINT } });
    // A slot that already holds the active email: the row is mine, and I stay.
    await post("stash", { [SESSION]: a, "__Host-mt-acct-0": a, "__Host-mt-acct-1": b }, {
      body: { push_endpoint: ENDPOINT },
    });
    // Full slots, but no endpoint (the browser holds no subscription), or no body at all.
    await post("stash", { [SESSION]: a, ...(await fullSlots()) }, { body: {} });
    await post("stash", { [SESSION]: a, ...(await fullSlots()) });
    expect(gatewayCalls()).toEqual([]);
  });

  it("still stashes when the gateway call fails", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new Error("gateway down");
    }));
    const res = await post("stash", { [SESSION]: a, ...(await fullSlots()) }, { body: { push_endpoint: ENDPOINT } });
    expect(res.status).toBe(200);
    expect(setCookies(res)).toEqual({ "__Host-mt-acct-2": a });
  });
});

describe("push-status reads each account's push reach AS that account (PUSH-ASK)", () => {
  const ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-1";

  /** A gateway where `interrupts` and `registered` follow the acting email. */
  function gateway(flagged: string[], registered: string[]) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const who = new Headers(init?.headers).get("X-User-Email") ?? "";
        if (String(url).endsWith("/push/public-key")) {
          return Response.json({ public_key: "k", prompt: false, interrupts: flagged.includes(who) });
        }
        if (String(url).endsWith("/push/subscriptions/status")) {
          return Response.json({ registered: registered.includes(who) });
        }
        return new Response(null, { status: 404 });
      }),
    );
  }
  const calls = () =>
    vi.mocked(fetch).mock.calls.map(([url, init]) => ({
      url: String(url).replace(/^.*\/push\//, "/push/"),
      who: new Headers(init?.headers).get("X-User-Email"),
      body: init?.body ? JSON.parse(String(init.body)) : null,
    }));

  it("answers the active account first, then each slot, each read as that account", async () => {
    authed.email = "a@one.test";
    gateway(["a@one.test", "b@two.test"], ["a@one.test"]);
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const c = await token("c@three.test");
    const res = await post("push-status", { [SESSION]: a, "__Host-mt-acct-1": b, "__Host-mt-acct-3": c }, {
      body: { push_endpoint: ENDPOINT },
    });
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({
      accounts: [
        { email: "a@one.test", slot: null, interrupts: true, registered: true },
        { email: "b@two.test", slot: 1, interrupts: true, registered: false },
        { email: "c@three.test", slot: 3, interrupts: false, registered: false },
      ],
    });
    // The status read goes only for a flagged account, AS that account, with this endpoint.
    const status = calls().filter((x) => x.url === "/push/subscriptions/status");
    expect(status.map((x) => x.who).sort()).toEqual(["a@one.test", "b@two.test"]);
    for (const x of status) expect(x.body).toEqual({ endpoint: ENDPOINT });
  });

  it("with no endpoint, reads only the flag, and every account reads not registered", async () => {
    authed.email = "a@one.test";
    gateway(["a@one.test"], ["a@one.test"]);
    const a = await token("a@one.test");
    const res = await post("push-status", { [SESSION]: a }, { body: {} });
    expect(await res.json()).toEqual({ accounts: [{ email: "a@one.test", slot: null, interrupts: true, registered: false }] });
    expect(calls().map((x) => x.url)).toEqual(["/push/public-key"]);
  });

  it("a gateway fault reads off, and push off (404) reads off", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 404 })));
    expect(await (await post("push-status", { [SESSION]: a }, { body: { push_endpoint: ENDPOINT } })).json()).toEqual({
      accounts: [{ email: "a@one.test", slot: null, interrupts: false, registered: false }],
    });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("down"); }));
    expect(await (await post("push-status", { [SESSION]: a }, { body: { push_endpoint: ENDPOINT } })).json()).toEqual({
      accounts: [{ email: "a@one.test", slot: null, interrupts: false, registered: false }],
    });
  });

  it("refuses when Auth.js names another account than the cookie, and from another site", async () => {
    authed.email = "z@evil.test";
    const a = await token("a@one.test");
    expect((await post("push-status", { [SESSION]: a }, { body: {} })).status).toBe(401);
    authed.email = "a@one.test";
    expect((await post("push-status", { [SESSION]: a }, { body: {}, fetchSite: "cross-site" })).status).toBe(403);
    expect(vi.mocked(fetch)).not.toHaveBeenCalled();
  });
});

describe("push-enable saves this browser for a slot account AS that account (PUSH-ASK)", () => {
  const SUB = {
    endpoint: "https://fcm.googleapis.com/fcm/send/device-1",
    expirationTime: null,
    keys: { p256dh: "p", auth: "a" },
    user_agent: "Firefox",
  };
  const calls = () =>
    vi.mocked(fetch).mock.calls.map(([url, init]) => ({
      method: init?.method ?? "GET",
      url: String(url),
      who: new Headers(init?.headers).get("X-User-Email"),
      body: init?.body ? JSON.parse(String(init.body)) : null,
    }));

  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ ok: true }, { status: 201 })));
  });

  it("posts the subscription AS the slot account, and drops every other field", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    const res = await post("push-enable", { [SESSION]: a, "__Host-mt-acct-2": b }, {
      body: { slot: 2, subscription: { ...SUB, member_email: "z@evil.test", organization_id: "x" }, email: "z@evil.test" },
    });
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    const [call] = calls();
    expect(calls()).toHaveLength(1);
    expect(call).toMatchObject({ method: "POST", who: "b@two.test" });
    expect(call.url).toMatch(/\/push\/subscriptions$/);
    expect(call.body).toEqual({ endpoint: SUB.endpoint, keys: SUB.keys, user_agent: "Firefox" });
  });

  it("refuses the active account, an empty slot, a bad slot and a bad subscription, and sends nothing", async () => {
    authed.email = "a@one.test";
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    // A leftover slot of the active account: it saves through /api/push as itself.
    expect((await post("push-enable", { [SESSION]: a, "__Host-mt-acct-1": a }, { body: { slot: 1, subscription: SUB } })).status).toBe(409);
    expect((await post("push-enable", { [SESSION]: a }, { body: { slot: 1, subscription: SUB } })).status).toBe(409);
    expect((await post("push-enable", { [SESSION]: a, "__Host-mt-acct-1": b }, { body: { slot: 9, subscription: SUB } })).status).toBe(409);
    for (const bad of [null, { ...SUB, endpoint: "http://10.0.0.5/x" }, { ...SUB, keys: null }, { endpoint: SUB.endpoint }]) {
      expect((await post("push-enable", { [SESSION]: a, "__Host-mt-acct-1": b }, { body: { slot: 1, subscription: bad } })).status).toBe(400);
    }
    expect(vi.mocked(fetch)).not.toHaveBeenCalled();
  });

  it("refuses when Auth.js names another account, and passes a gateway refusal on", async () => {
    const a = await token("a@one.test");
    const b = await token("b@two.test");
    authed.email = "z@evil.test";
    expect((await post("push-enable", { [SESSION]: a, "__Host-mt-acct-1": b }, { body: { slot: 1, subscription: SUB } })).status).toBe(401);
    expect(vi.mocked(fetch)).not.toHaveBeenCalled();
    authed.email = "a@one.test";
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "x" }, { status: 422 })));
    const res = await post("push-enable", { [SESSION]: a, "__Host-mt-acct-1": b }, { body: { slot: 1, subscription: SUB } });
    expect(res.status).toBe(422);
    expect(await res.json()).toEqual({ ok: false });
  });
});
