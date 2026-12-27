// The BFF route of the service key Test (IN-14, task 6668).
//
// Its three callers read `ok` and `detail` and not the status. So a member who
// does not manage integrations must get a sentence there, not an empty box.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  gatewayHeaders: async () => ({ "X-User-Email": "dana@example.com" }),
  requireIdentity: async () => ({ email: "dana@example.com" }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

function stub(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

async function get() {
  const { GET } = await import("./route");
  return GET(new NextRequest("http://localhost:3001/api/integrations/test?service=apollo"));
}

describe("GET /api/integrations/test", () => {
  beforeEach(() => vi.unstubAllGlobals());

  it("gives a 403 a plain sentence in `detail`", async () => {
    stub(403, { detail: "Forbidden: missing permission(s) ['integrations:manage']." });
    const res = await get();
    const data = await res.json();
    expect(res.status).toBe(403);
    expect(data.ok).toBe(false);
    expect(data.detail).toMatch(/manages integrations/);
    expect(JSON.stringify(data)).not.toContain("integrations:manage");
  });

  it("passes the answer of the gateway through", async () => {
    stub(200, { service: "apollo", ok: true, detail: "Apollo.io accepts the saved key." });
    const res = await get();
    expect(res.status).toBe(200);
    expect((await res.json()).ok).toBe(true);
  });
});
