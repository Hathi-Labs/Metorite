// `/api/me/mcp-approvals` forwards no query and no body (R5): the gateway
// takes the member from the session. The withdraw route sends the id as one
// encoded segment. A refusal keeps its status.
import { beforeEach, describe, expect, it, vi } from "vitest";

const seam = vi.hoisted(() => ({
  asked: [] as Array<{ path: string; method: string | undefined }>,
  reply: (): Response => new Response("{}", { status: 200 }),
}));

vi.mock("@/lib/gateway", () => ({
  proxyToGateway: async (path: string, init?: { method?: string }) => {
    seam.asked.push({ path, method: init?.method });
    return seam.reply();
  },
}));

describe("/api/me/mcp-approvals", () => {
  beforeEach(() => {
    seam.asked.length = 0;
    seam.reply = () => new Response("{}", { status: 200 });
  });

  it("lists with GET and no query", async () => {
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(200);
    expect(seam.asked).toEqual([{ path: "/me/mcp-approvals", method: "GET" }]);
  });

  it("withdraws with POST, and encodes the id as one segment", async () => {
    const { POST } = await import("./[id]/withdraw/route");
    await POST(new Request("http://app.test/x", { method: "POST" }), {
      params: Promise.resolve({ id: "a/b?c" }),
    });
    expect(seam.asked).toEqual([
      { path: "/me/mcp-approvals/a%2Fb%3Fc/withdraw", method: "POST" },
    ]);
  });

  it("keeps a refusal's status", async () => {
    seam.reply = () => new Response("{}", { status: 404 });
    const { POST } = await import("./[id]/withdraw/route");
    const res = await POST(new Request("http://app.test/x", { method: "POST" }), {
      params: Promise.resolve({ id: "x" }),
    });
    expect(res.status).toBe(404);
  });
});
