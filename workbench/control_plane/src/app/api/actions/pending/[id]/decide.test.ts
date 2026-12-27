// No answer from the gateway: the page gets a status and no raw error text
// (task 6736). The page has the words, in `approvals/lib/approvalOutcome.ts`.
import { beforeEach, describe, expect, it, vi } from "vitest";

let reply: () => Promise<Response>;
vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  requireIdentity: async () => ({ email: "a@example.com" }),
  gatewayHeaders: async () => ({}),
  gatewayFetch: () => reply(),
}));

const ID = "0f8fad5b-d9cb-469f-a165-70867728950e";
const call = async (act: "approve" | "reject") => {
  const { POST } = act === "approve" ? await import("./approve/route") : await import("./reject/route");
  return POST({} as never, { params: Promise.resolve({ id: ID }) });
};

describe.each(["approve", "reject"] as const)("/api/actions/pending/[id]/%s", (act) => {
  beforeEach(() => vi.clearAllMocks());

  it("answers 504 with no text when the gateway takes too long", async () => {
    reply = async () => {
      throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
    };
    const res = await call(act);
    expect([res.status, await res.json()]).toEqual([504, {}]);
  });

  it("answers 502 with no text when the gateway is not there", async () => {
    reply = async () => {
      throw new TypeError("connect ECONNREFUSED 10.0.0.4:8000");
    };
    const res = await call(act);
    expect([res.status, await res.json()]).toEqual([502, {}]);
  });

  it("passes the answer of the gateway on", async () => {
    reply = async () => Response.json({ ok: false, status: "failed", error: "words" });
    const res = await call(act);
    expect([res.status, await res.json()]).toEqual([200, { ok: false, status: "failed", error: "words" }]);
  });
});
