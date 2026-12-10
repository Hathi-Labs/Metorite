// `/api/team-chats/[[...path]]` (TC-2b): the seven calls reach the gateway, an
// upload passes byte-exact, and an error of the proxy holds no URL.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const gateway = vi.hoisted(() => ({
  calls: [] as { url: string; init: RequestInit }[],
  answer: () => new Response("{}", { status: 200 }) as Response | Promise<Response>,
  signedIn: true,
}));

vi.mock("@/lib/gateway", async () => {
  const { NextResponse } = await import("next/server");
  return {
    GATEWAY_URL: "http://gw.test",
    requireIdentity: async () =>
      gateway.signedIn ? { email: "a@x.test" } : NextResponse.json({}, { status: 401 }),
    gatewayHeaders: async (extra: Record<string, string> = {}) => ({
      ...extra,
      "X-User-Email": "a@x.test",
    }),
    gatewayFetch: async (url: string, init: RequestInit) => {
      gateway.calls.push({ url, init });
      return gateway.answer();
    },
  };
});

import { DELETE, GET, PATCH, POST } from "./route";

const ID = "3f2a9c1e-0000-4000-8000-000000000000";
const handlers = { GET, POST, PATCH, DELETE };

function call(method: keyof typeof handlers, path: string[], query = "", init: RequestInit = {}) {
  const req = new NextRequest(`http://app.test/api/team-chats/${path.join("/")}${query}`, {
    method,
    ...(init as object),
  });
  return handlers[method](req, { params: Promise.resolve(path.length ? { path } : {}) });
}

const BOUNDARY = { "content-type": "multipart/form-data; boundary=x" };

beforeEach(() => {
  gateway.calls = [];
  gateway.signedIn = true;
  gateway.answer = () => new Response(JSON.stringify({ ok: 1 }), { status: 200 });
});

describe("/api/team-chats", () => {
  it.each([
    ["GET", [], "", "/team-chats"],
    ["GET", ["search"], "?q=a%20b&after=2026-01-01", "/team-chats/search?q=a+b&after=2026-01-01"],
    ["GET", [ID, "messages"], "?limit=5", `/team-chats/${ID}/messages?limit=5`],
    ["PATCH", [ID], "", `/team-chats/${ID}`],
    ["DELETE", [ID], "", `/team-chats/${ID}`],
    ["POST", [], "", "/team-chats"],
    ["POST", [ID, "import"], "", `/team-chats/${ID}/import`],
  ] as const)("%s %j goes to the gateway as the member", async (method, path, query, want) => {
    const upload = { body: "abc", headers: { ...BOUNDARY, "content-length": "3" } };
    const change = { body: '{"keep_days":null}' };
    const init = method === "POST" ? upload : method === "PATCH" ? change : {};
    const res = await call(method, [...path], query, init);
    expect([res.status, await res.json()]).toEqual([200, { ok: 1 }]);
    expect(gateway.calls.map((c) => c.url)).toEqual([`http://gw.test${want}`]);
    const sent = gateway.calls[0].init;
    expect(sent.method).toBe(method);
    const headers = sent.headers as Record<string, string>;
    expect(headers["X-User-Email"]).toBe("a@x.test");
    if (method === "POST") {
      expect(headers["Content-Type"]).toBe(BOUNDARY["content-type"]);
      expect(Buffer.from(sent.body as Buffer).toString()).toBe("abc");
    }
    if (method === "PATCH") expect(sent.body).toBe('{"keep_days":null}');
  });

  it("waits 180 seconds for an upload and 30 for the rest", async () => {
    const wait = vi.spyOn(AbortSignal, "timeout");
    await call("POST", [], "", { body: "a", headers: { ...BOUNDARY, "content-length": "1" } });
    await call("GET", []);
    await call("DELETE", [ID]);
    expect(wait.mock.calls.map((c) => c[0])).toEqual([180_000, 30_000, 30_000]);
    wait.mockRestore();
  });

  it("passes the status and the words of a refusal", async () => {
    const body = { detail: { code: "date_order_unknown", message: "Which?" } };
    gateway.answer = () => new Response(JSON.stringify(body), { status: 409 });
    const res = await call("GET", []);
    expect([res.status, await res.json()]).toEqual([409, body]);
  });

  it("refuses a signed-out caller, a path that leaves the prefix, and a body with no size", async () => {
    gateway.signedIn = false;
    expect((await call("GET", [])).status).toBe(401);
    gateway.signedIn = true;
    expect((await call("GET", ["..", "internal", "drain"])).status).toBe(400);
    expect((await call("POST", [], "", { body: "a", headers: BOUNDARY })).status).toBe(411);
    const big = { ...BOUNDARY, "content-length": String(31 * 1024 * 1024) };
    const res = await call("POST", [], "", { body: "a", headers: big });
    expect([res.status, (await res.json()).detail.code]).toEqual([413, "too_large"]);
    expect(gateway.calls).toEqual([]);
  });

  it("gives an error that holds no URL and no word of the search", async () => {
    gateway.answer = () => Promise.reject(new Error("connect http://gw.test/?q=secret"));
    const res = await call("GET", ["search"], "?q=secret");
    expect(res.status).toBe(502);
    const text = await res.text();
    expect(text).not.toContain("secret");
    expect(text).not.toContain("gw.test");
    gateway.answer = () => new Response("Internal Server Error", { status: 500 });
    expect((await call("GET", [])).status).toBe(500);
  });

  it("says that a slow import can still finish", async () => {
    gateway.answer = () => Promise.reject(new DOMException("timed out", "TimeoutError"));
    const res = await call("POST", [], "", {
      body: "a",
      headers: { ...BOUNDARY, "content-length": "1" },
    });
    expect([res.status, (await res.json()).detail.code]).toEqual([504, "timeout"]);
    expect((await call("GET", [])).status).toBe(502);
  });
});
