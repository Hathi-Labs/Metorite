// `/api/shell/feed/open-item` passes the key of a WhatsApp link on, and keeps
// the status of a refusal (WN-4, `proactive_reach.md` §9.4).
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const identity = { value: { email: "a@example.com" } as unknown };

vi.mock("@/lib/gateway", async () => {
  const { NextResponse } = await import("next/server");
  return {
    GATEWAY_URL: "http://gw.test",
    requireIdentity: async () =>
      identity.value ?? NextResponse.json({ error: "Sign in to continue" }, { status: 401 }),
    gatewayHeaders: async (extra: Record<string, string> = {}) => ({
      ...extra,
      "X-User-Email": "a@example.com",
    }),
    gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
  };
});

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

const BODY = JSON.stringify({ item: "0123456789abcdef0123456789abcdef" });

const post = async (body: string = BODY) => {
  const { POST } = await import("./route");
  return POST(new NextRequest("http://app.test/api/shell/feed/open-item", { method: "POST", body }));
};

describe("/api/shell/feed/open-item", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    identity.value = { email: "a@example.com" };
  });

  it("forwards the body as sent, and the gateway's answer unchanged", async () => {
    stubGateway(() => new Response(JSON.stringify({ href: "/x" }), { status: 200 }));
    const res = await post();
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ href: "/x" });
    expect(asked[0].url).toBe("http://gw.test/shell/feed/open-item");
    expect(asked[0].init?.method).toBe("POST");
    expect(asked[0].init?.body).toBe(BODY);
  });

  it("answers 502 when the gateway cannot be reached, never a 200", async () => {
    stubGateway(() => {
      throw new TypeError("fetch failed");
    });
    const res = await post();
    expect(res.status).toBe(502);
    expect(await res.json()).not.toHaveProperty("href");
  });

  it.each([404, 422, 503])("keeps the status of a refusal: %i", async (status) => {
    stubGateway(() => new Response(JSON.stringify({ detail: "x" }), { status }));
    expect((await post()).status).toBe(status);
  });

  it("refuses a body past the cap and asks the gateway nothing", async () => {
    stubGateway(() => new Response("{}", { status: 200 }));
    const res = await post("x".repeat(257));
    expect(res.status).toBe(413);
    expect(asked).toEqual([]);
  });

  it("asks the gateway nothing without a session", async () => {
    identity.value = null;
    stubGateway(() => new Response(JSON.stringify({ href: "/x" }), { status: 200 }));
    const res = await post();
    expect(res.status).toBe(401);
    expect(asked).toEqual([]);
  });

  it("exports only its handler and its route config", async () => {
    const mod = await import("./route");
    expect(Object.keys(mod).sort()).toEqual(["POST", "dynamic"]);
  });
});
