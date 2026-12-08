// `GET` and `POST /api/chat/sessions/[sessionId]/messages` pass the room-check
// marker on (task 5635).
//
// The chat keys a room-check 503 on `X-Metorite-Refusal: room_check`, never on
// `Retry-After`. Caddy's deploy page and the gateway's `db_busy` 503 also send
// a `Retry-After`, and the chat must treat those as an app update. Mutation:
// drop the marker copy in `retryAfterOf` -> the first two tests fail.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () => ({ email: "a@example.com" }),
  gatewayHeaders: async () => ({ "X-User-Email": "a@example.com" }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const BUSY = { detail: "We could not check your access to this conversation just now." };

function stubGateway(status: number, headers: Record<string, string>) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(BUSY), { status, headers })));
}

const ctx = { params: Promise.resolve({ sessionId: "s-1" }) };

describe("the messages proxy and the room-check marker (task 5635)", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it("GET passes the marker and the wait of a room-check 503", async () => {
    stubGateway(503, { "Retry-After": "2", "X-Metorite-Refusal": "room_check" });
    const { GET } = await import("./route");
    const res = await GET(new NextRequest("http://app.test/api/chat/sessions/s-1/messages"), ctx);
    expect(res.status).toBe(503);
    expect(res.headers.get("x-metorite-refusal")).toBe("room_check");
    expect(res.headers.get("retry-after")).toBe("2");
  });

  it("POST passes the marker and the wait of a room-check 503", async () => {
    stubGateway(503, { "Retry-After": "2", "X-Metorite-Refusal": "room_check" });
    const { POST } = await import("./route");
    const req = new NextRequest("http://app.test/api/chat/sessions/s-1/messages", {
      method: "POST",
      body: "[]",
      headers: { "Content-Type": "application/json" },
    });
    const res = await POST(req, ctx);
    expect(res.status).toBe(503);
    expect(res.headers.get("x-metorite-refusal")).toBe("room_check");
    expect(res.headers.get("retry-after")).toBe("2");
  });

  it("adds no marker to a db_busy 503", async () => {
    stubGateway(503, { "Retry-After": "3" });
    const { GET } = await import("./route");
    const res = await GET(new NextRequest("http://app.test/api/chat/sessions/s-1/messages"), ctx);
    expect(res.status).toBe(503);
    expect(res.headers.get("x-metorite-refusal")).toBeNull();
  });
});
