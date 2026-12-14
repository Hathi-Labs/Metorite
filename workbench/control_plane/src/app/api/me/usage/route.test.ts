// ORG-USAGE-3a: `GET /api/me/usage` relays the gateway's own read. It sends
// no query and no body, so no request input names a member or an org (R11).
import { beforeEach, describe, expect, it, vi } from "vitest";

const seam = vi.hoisted(() => ({
  calls: [] as { path: string; init?: RequestInit }[],
  status: 200,
  body: '{"row":{"email":"me@x.test"}}',
  fail: false,
}));

vi.mock("@/lib/gateway", () => ({
  proxyToGateway: async (path: string, init?: RequestInit) => {
    seam.calls.push({ path, init });
    if (seam.fail) throw new Error("connection refused");
    return new Response(seam.body, { status: seam.status });
  },
}));

import { GET } from "./route";

beforeEach(() => {
  seam.calls.length = 0;
  seam.status = 200;
  seam.body = '{"row":{"email":"me@x.test"}}';
  seam.fail = false;
});

describe("GET /api/me/usage", () => {
  it("asks the gateway's own read, with no query and no body", async () => {
    const res = await GET();
    expect(res.status).toBe(200);
    expect(seam.calls).toEqual([{ path: "/auth/me/usage", init: { method: "GET" } }]);
    expect(await res.json()).toEqual({ row: { email: "me@x.test" } });
  });

  it("takes no request, so nothing a browser sends can reach the gateway", () => {
    // The handler has no parameter: a query or a body has no way in.
    expect(GET.length).toBe(0);
  });

  it("passes a 404 of a dark org through, so the menu draws no row", async () => {
    seam.status = 404;
    seam.body = '{"detail":"Not Found"}';
    expect((await GET()).status).toBe(404);
  });

  it("answers 502 when the gateway does not answer", async () => {
    seam.fail = true;
    const res = await GET();
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ detail: "Gateway unreachable." });
  });
});
