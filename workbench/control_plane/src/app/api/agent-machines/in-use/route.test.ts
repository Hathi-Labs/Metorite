import { describe, expect, it, vi } from "vitest";

const gatewayFetch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gateway.internal:8000",
  requireIdentity: vi.fn(async () => ({ email: "ana@x.test" })),
  gatewayHeaders: vi.fn(async () => ({})),
  gatewayFetch,
}));

import { MACHINE_UNCHANGED, POST } from "./route";

const call = () => POST(new Request("http://x.test", { method: "POST", body: '{"host":"home","in_use":false}' }));

describe("POST /api/agent-machines/in-use", () => {
  it("relays the body and the answer", async () => {
    gatewayFetch.mockResolvedValueOnce(new Response('{"state":"not_in_use"}', { status: 200 }));
    const res = await call();
    expect(res.status).toBe(200);
    expect(gatewayFetch).toHaveBeenCalledWith("http://gateway.internal:8000/agent-machines/in-use", expect.objectContaining({ method: "POST", body: '{"host":"home","in_use":false}' }));
  });
  it("relays an answer with no body, and calls it no failure", async () => {
    gatewayFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    const res = await call();
    expect(res.status).toBe(204);
  });
  it("answers a fixed line when the gateway is away", async () => {
    gatewayFetch.mockRejectedValueOnce(new Error("ECONNREFUSED gateway.internal"));
    const res = await call();
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ detail: { message: MACHINE_UNCHANGED } });
  });
});
