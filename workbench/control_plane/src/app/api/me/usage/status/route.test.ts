// ORG-USAGE-3a fix round 1: `GET /api/me/usage/status` relays the gateway's
// check. It sends no query and no body, so no request input names a member
// or an org (R11).
import { beforeEach, describe, expect, it, vi } from "vitest";

const seam = vi.hoisted(() => ({
  calls: [] as { path: string; init?: RequestInit }[],
  status: 200,
  body: '{"on":true}',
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
  seam.body = '{"on":true}';
  seam.fail = false;
});

describe("GET /api/me/usage/status", () => {
  it("asks the gateway's check, with no query and no body", async () => {
    const res = await GET();
    expect(res.status).toBe(200);
    expect(seam.calls).toEqual([{ path: "/auth/me/usage/status", init: { method: "GET" } }]);
    expect(await res.json()).toEqual({ on: true });
    expect(GET.length).toBe(0);
  });

  it("passes a 404 of a dark org and a 403 of access that is not active through", async () => {
    for (const status of [404, 403]) {
      seam.status = status;
      seam.body = '{"detail":"x"}';
      expect((await GET()).status).toBe(status);
    }
  });

  it("answers 502 when the gateway does not answer", async () => {
    seam.fail = true;
    const res = await GET();
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ detail: "Gateway unreachable." });
  });
});
