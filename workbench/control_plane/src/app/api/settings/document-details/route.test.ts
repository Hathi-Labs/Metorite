// OI-6a (task 7092): the relay of the company details. The gateway decides, and
// this route never turns a refusal or a fault into an empty form.
//
// Mutation: answer `{ details: {} }` with 200 on a failed GET, as the branding
// route does -> the first two tests are red. Mutation: drop `If-Match` -> red.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  NoIdentityError: class extends Error {},
  requireIdentity: async () => ({ email: "admin@example.com" }),
  unauthenticated: () => new Response(null, { status: 401 }),
  gatewayHeaders: async () => ({}),
  gatewayFetch: vi.fn(),
  proxyToGateway: (path: string, init: RequestInit) => proxy(path, init),
}));

const proxy = vi.fn<(path: string, init: RequestInit) => Promise<Response>>();

beforeEach(() => {
  proxy.mockReset();
});

const URL_ = "http://app.test/api/settings/document-details";
const put = (body: string, headers: Record<string, string> = {}) =>
  new NextRequest(URL_, { method: "PUT", body, headers });

describe("/api/settings/document-details", () => {
  it.each([200, 403, 404, 503])("relays a GET %i with its body", async (status) => {
    proxy.mockResolvedValue(new Response(JSON.stringify({ detail: { code: "c" } }), { status }));
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(status);
    expect(await res.json()).toEqual({ detail: { code: "c" } });
    expect(res.headers.get("cache-control")).toBe("no-store");
  });

  it("answers 503 and no details when the gateway does not answer", async () => {
    proxy.mockRejectedValue(new TypeError("fetch failed"));
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(503);
    const body = await res.json();
    expect(body.details).toBeUndefined();
    expect(body.detail.code).toBe("gateway_unreachable");
  });

  it.each([200, 409, 412, 422])("sends the body, If-Match and the organization of the form, and relays a PUT %i", async (status) => {
    proxy.mockResolvedValue(new Response(JSON.stringify({ x: 1 }), { status }));
    const { PUT } = await import("./route");
    const res = await PUT(put('{"company":{}}', {
      "If-Match": "2026-12-01T00:00:00+00:00",
      "X-Expected-Organization": "org-a",
      "X-Org": "evil",
    }));
    expect(res.status).toBe(status);
    expect(await res.json()).toEqual({ x: 1 });
    const [path, init] = proxy.mock.calls[0];
    expect(path).toBe("/settings/document-details");
    expect(init.method).toBe("PUT");
    expect(init.body).toBe('{"company":{}}');
    expect(init.headers).toEqual({
      "If-Match": "2026-12-01T00:00:00+00:00",
      "X-Expected-Organization": "org-a",
    });
  });

  // Mutation: fill the organization from the session when the page sends none -> red.
  it("adds no header that the page did not send", async () => {
    proxy.mockResolvedValue(new Response("{}", { status: 200 }));
    const { PUT } = await import("./route");
    await PUT(put("{}"));
    expect(proxy.mock.calls[0][1].headers).toEqual({});
  });

  it("refuses a body over the cap and sends nothing", async () => {
    const { PUT } = await import("./route");
    expect((await PUT(put("x".repeat(128 * 1024 + 1)))).status).toBe(413);
    expect(proxy).not.toHaveBeenCalled();
  });
});
