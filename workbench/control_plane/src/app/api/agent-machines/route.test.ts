import { NextResponse } from "next/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gateway.internal:8000",
  requireIdentity: vi.fn(async () => ({ email: "ana@x.test" })),
  gatewayHeaders: vi.fn(async () => ({})),
  gatewayFetch: vi.fn(async () => {
    throw new Error("connect ECONNREFUSED gateway.internal:8000");
  }),
}));

import { GET, MACHINES_UNREADABLE } from "./route";

describe("GET /api/agent-machines", () => {
  it("answers a fixed line when the fetch throws, with no error text and no gateway address", async () => {
    const res = (await GET()) as NextResponse;
    expect(res.status).toBe(502);
    const text = await res.text();
    expect(JSON.parse(text)).toEqual({ detail: MACHINES_UNREADABLE });
    expect(text).not.toContain("ECONNREFUSED");
    expect(text).not.toContain("gateway.internal");
  });
});
