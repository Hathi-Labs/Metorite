// ACC-3b: `GET /api/me/integrations` relays the gateway's self view. It sends
// no query and no body, so no request input names a member or an org (R11).
import { beforeEach, describe, expect, it, vi } from "vitest";

const seam = vi.hoisted(() => ({
  calls: [] as { path: string; init?: RequestInit }[],
  status: 200,
  body: '{"services":[],"source":"integration-rule"}',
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
  seam.body = '{"services":[],"source":"integration-rule"}';
  seam.fail = false;
});

describe("GET /api/me/integrations", () => {
  it("asks the gateway's self view, with no body", async () => {
    const res = await GET();
    expect(res.status).toBe(200);
    expect(seam.calls).toEqual([{ path: "/auth/me/integrations", init: { method: "GET" } }]);
    expect(await res.json()).toEqual({ services: [], source: "integration-rule" });
  });

  it("passes a 404 of a dark org through, so the tab draws nothing", async () => {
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
