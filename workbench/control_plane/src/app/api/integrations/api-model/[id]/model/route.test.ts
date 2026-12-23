// SEM-18b-2 (task 6385, semantic_model.md §10.15): the four BFF relays of the
// model panel of an API connection. It RUNS each handler. Each one sends the
// id and the version to the gateway path of the API row, passes the answer on
// with its status, and refuses an unsafe segment with 400 before any request.
import { NextRequest, NextResponse } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const identity = vi.hoisted(() => ({ signedIn: true }));

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "dana@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "api-model-relay-test-secret-32-chars!!",
}));

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  gatewayHeaders: async (extra?: Record<string, string>) => ({ "X-User-Email": "dana@example.com", ...extra }),
  requireIdentity: async () =>
    identity.signedIn
      ? { email: "dana@example.com" }
      : NextResponse.json({ error: "Sign in to continue" }, { status: 401 }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const ID = "3f2a91c4-0b1d-4e2a-9c3f-5a6b7c8d9e0f";
let calls: { url: string; init?: RequestInit }[] = [];

function stubGateway(status: number, body: unknown) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }),
  );
}

const req = (path: string, init?: { method?: string; body?: string }) =>
  new NextRequest(`http://localhost:3001/api/integrations/api-model/${path}`, init);
const one = (id: string) => ({ params: Promise.resolve({ id }) });
const two = (id: string, version: string) => ({ params: Promise.resolve({ id, version }) });

beforeEach(() => {
  vi.unstubAllGlobals();
  identity.signedIn = true;
});

describe("the relays of the model of an API connection", () => {
  it("GET reads the gateway path of the row and passes the answer on", async () => {
    const { GET } = await import("./route");
    stubGateway(200, { connection_id: ID, state: "off" });
    const res = await GET(req(`${ID}/model`), one(ID));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ connection_id: ID, state: "off" });
    expect(calls.map((c) => c.url)).toEqual([`http://gw.test/integrations/api/${ID}/model`]);
  });

  it("GET passes a 404 of another org on, with its detail", async () => {
    const { GET } = await import("./route");
    stubGateway(404, { detail: "API connection not found." });
    const res = await GET(req(`${ID}/model`), one(ID));
    expect(res.status).toBe(404);
    expect((await res.json()).detail).toBe("API connection not found.");
  });

  it("part sends the body as it came, to the path of the version", async () => {
    const { POST } = await import("./[version]/part/route");
    stubGateway(200, { ok: true, version: 2 });
    const body = JSON.stringify({ section: "code", key: "fields", item_id: "0".repeat(16), verdict: "reject" });
    const res = await POST(req(`${ID}/model/2/part`, { method: "POST", body }), two(ID, "2"));
    expect(res.status).toBe(200);
    expect(calls[0].url).toBe(`http://gw.test/integrations/api/${ID}/model/2/part`);
    expect(calls[0].init?.method).toBe("POST");
    expect(calls[0].init?.body).toBe(body);
  });

  it("approve and read-again send no body, and pass a 403 on", async () => {
    const approve = (await import("./[version]/approve/route")).POST;
    const again = (await import("./read-again/route")).POST;
    stubGateway(403, { detail: "Forbidden" });
    expect((await approve(req(`${ID}/model/2/approve`, { method: "POST" }), two(ID, "2"))).status).toBe(403);
    expect((await again(req(`${ID}/model/read-again`, { method: "POST" }), one(ID))).status).toBe(403);
    expect(calls.map((c) => c.url)).toEqual([
      `http://gw.test/integrations/api/${ID}/model/2/approve`,
      `http://gw.test/integrations/api/${ID}/model/read-again`,
    ]);
    expect(calls.every((c) => c.init?.body === undefined)).toBe(true);
  });

  it("an unsafe id or version is 400, and no request goes out", async () => {
    const { GET } = await import("./route");
    const { POST } = await import("./[version]/approve/route");
    stubGateway(200, {});
    for (const bad of ["a/b", "..", "a?b", ""]) {
      expect((await GET(req("x/model"), one(bad))).status).toBe(400);
      expect((await POST(req("x/model/1/approve", { method: "POST" }), two(ID, bad))).status).toBe(400);
    }
    expect(calls).toEqual([]);
  });

  it("a request with no session gets 401, and no request goes out", async () => {
    identity.signedIn = false;
    const { GET } = await import("./route");
    stubGateway(200, {});
    expect((await GET(req(`${ID}/model`), one(ID))).status).toBe(401);
    expect(calls).toEqual([]);
  });
});
