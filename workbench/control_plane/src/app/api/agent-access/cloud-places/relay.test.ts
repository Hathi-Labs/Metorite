// The two BFF routes of a cloud place (CLD-3b), through the real handlers. They
// follow the rules of `../connections/relay.ts`.
//
// Mutations, each one red here:
// - drop `sameOrigin` in `relayAddCloudPlace` or `relayRevoke`: the cross-site cases;
// - send the body of the browser as it came: the "kind only" case;
// - pass a gateway 3xx through: the 3xx cases;
// - drop `NO_STORE`: the `no-store` lines;
// - drop the check of the id: the dot-dot case;
// - drop the check of the length: the 411 and 413 cases.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "a@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "relay-test-secret-at-least-32-characters!",
}));

vi.mock("@/lib/gateway", () => {
  class NoIdentityError extends Error {}
  return {
    GATEWAY_URL: "http://gw.test",
    NoIdentityError,
    requireIdentity: async () => ({ email: "a@example.com" }),
    gatewayHeaders: async (extra: Record<string, string> = {}) => ({ ...extra, "X-User-Email": "a@example.com" }),
    gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
  };
});

import { MAX_CHANGE_BODY } from "../connections/relay";
import { DELETE } from "./[id]/route";
import { POST } from "./route";

const ID = "11111111-2222-4333-8444-555555555555";
const asked: { url: string; init?: RequestInit }[] = [];

function stubGateway(reply: () => Response) {
  asked.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      asked.push({ url: String(input), init });
      return reply();
    }),
  );
}

function post(body: string, over: Record<string, string | null> = {}) {
  const headers = new Headers({ "sec-fetch-site": "same-origin", "content-length": String(body.length) });
  for (const [name, value] of Object.entries(over)) {
    if (value === null) headers.delete(name);
    else headers.set(name, value);
  }
  return POST(new NextRequest("http://app.test/api/agent-access/cloud-places", { method: "POST", headers, body }));
}

function del(site: string | null, id = ID) {
  const headers: Record<string, string> = site === null ? {} : { "sec-fetch-site": site };
  const req = new NextRequest(`http://app.test/api/agent-access/cloud-places/${ID}`, { method: "DELETE", headers });
  return DELETE(req, { params: Promise.resolve({ id }) });
}

const KIND = JSON.stringify({ kind: "claude_cloud" });

beforeEach(() => stubGateway(() => Response.json({ cloud_place_id: ID }, { status: 201 })));

describe("the add", () => {
  it.each([["cross-site"], ["same-site"], ["none"], [null]])(
    "refuses Sec-Fetch-Site %s with 403, and never calls the gateway",
    async (site) => {
      const res = await post(KIND, { "sec-fetch-site": site });
      expect(res.status).toBe(403);
      expect(res.headers.get("cache-control")).toBe("no-store");
      expect(asked).toEqual([]);
    },
  );

  it("sends the kind only: a member and an organization stay here", async () => {
    const res = await post(JSON.stringify({ kind: "claude_cloud", member_email: "b@x.test", organization_id: "o" }));
    expect(res.status).toBe(201);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(asked.map((a) => [a.url, a.init?.method, a.init?.body])).toEqual([
      ["http://gw.test/agent-access/cloud-places", "POST", KIND],
    ]);
    expect(asked[0].init?.redirect).toBe("manual");
  });

  it("refuses a body with no length, a long one, and one that is no object", async () => {
    expect((await post(KIND, { "content-length": null })).status).toBe(411);
    expect((await post(KIND, { "content-length": String(MAX_CHANGE_BODY + 1) })).status).toBe(413);
    expect((await post("x".repeat(MAX_CHANGE_BODY + 1), { "content-length": "9" })).status).toBe(413);
    for (const bad of ["[]", "null", "nope"]) expect((await post(bad)).status).toBe(400);
    expect(asked).toEqual([]);
  });

  it("gives back the 200 of a repeat and the 404 of the flag", async () => {
    stubGateway(() => Response.json({ cloud_place_id: ID }, { status: 200 }));
    expect((await post(KIND)).status).toBe(200);
    stubGateway(() => Response.json({ detail: "Not Found" }, { status: 404 }));
    expect((await post(KIND)).status).toBe(404);
  });

  it("turns a gateway 3xx into a 502", async () => {
    stubGateway(() => new Response(null, { status: 302, headers: { location: "https://evil.example" } }));
    expect((await post(KIND)).status).toBe(502);
  });
});

describe("the remove", () => {
  beforeEach(() => stubGateway(() => new Response(null, { status: 204 })));

  it.each([["cross-site"], ["same-site"], ["none"], [null]])("refuses Sec-Fetch-Site %s with 403", async (site) => {
    expect((await del(site)).status).toBe(403);
    expect(asked).toEqual([]);
  });

  it("passes a same-origin DELETE to the gateway route, and its 204 back", async () => {
    const res = await del("same-origin");
    expect(res.status).toBe(204);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(asked.map((a) => [a.url, a.init?.method])).toEqual([
      [`http://gw.test/agent-access/cloud-places/${ID}`, "DELETE"],
    ]);
  });

  it("refuses a dot-dot id before any fetch", async () => {
    expect((await del("same-origin", "..")).status).toBe(400);
    expect(asked).toEqual([]);
  });

  it("turns a gateway 3xx into a 502", async () => {
    stubGateway(() => new Response(null, { status: 302, headers: { location: "https://evil.example" } }));
    expect((await del("same-origin")).status).toBe(502);
  });
});
