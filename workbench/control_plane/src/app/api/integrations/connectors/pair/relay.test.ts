// The pairing relay (LNK-4), through the real handlers.
//
// Mutations, each one red here:
// - drop the `sameOrigin` check: the cross-site case fails;
// - drop the body cap: the 413 case fails;
// - pass the gateway `detail` as it came: the safe-keys and no-echo cases fail;
// - pass `Retry-After` unchecked: the numeric case fails.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "a@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "relay-test-secret-at-least-32-characters!",
}));

vi.mock("@/lib/gateway", () => {
  class NoIdentityError extends Error {}
  return {
    GATEWAY_URL: "http://gw.test",
    NoIdentityError,
    requireIdentity: async () => ({ email: "a@example.com" }),
    gatewayHeaders: async (extra: Record<string, string> = {}) => ({ ...extra, "X-User-Email": "a@example.com" }),
    gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
  };
});

import { POST as lookupPOST } from "./lookup/route";
import { POST as approvePOST } from "./approve/route";
import { safeDetail } from "./relay";

const asked: { url: string; init?: RequestInit }[] = [];

function stub(reply: () => Response) {
  asked.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      asked.push({ url: String(input), init });
      return reply();
    }),
  );
}

function post(body: string, site = "same-origin") {
  return new NextRequest("http://app.test/api/integrations/connectors/pair/lookup", {
    method: "POST",
    headers: { "Sec-Fetch-Site": site, "Content-Type": "application/json" },
    body,
  });
}

beforeEach(() => vi.unstubAllGlobals());

describe("the pairing relay", () => {
  it("refuses a request that is not same origin, and never calls the gateway", async () => {
    stub(() => new Response("{}"));
    const res = await lookupPOST(post("{}", "cross-site"));
    expect(res.status).toBe(403);
    expect(asked).toHaveLength(0);
  });

  it("refuses a body over the cap with 413", async () => {
    stub(() => new Response("{}"));
    const res = await approvePOST(post(JSON.stringify({ x: "a".repeat(9000) })));
    expect(res.status).toBe(413);
    expect(asked).toHaveLength(0);
  });

  it("sends each call to its own gateway route", async () => {
    stub(() => new Response(JSON.stringify({ machine: "PC" }), { status: 200 }));
    await lookupPOST(post('{"user_code":"ABCD-2345"}'));
    await approvePOST(post('{"user_code":"ABCD-2345"}'));
    expect(asked[0].url).toBe("http://gw.test/integrations/connectors/pair/lookup");
    expect(asked[1].url).toBe("http://gw.test/integrations/connectors/pair/approve");
  });

  it("passes an ok answer through with no-store", async () => {
    stub(() => new Response(JSON.stringify({ machine: "PC" }), { status: 200 }));
    const res = await lookupPOST(post("{}"));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ machine: "PC" });
    expect(res.headers.get("Cache-Control")).toBe("no-store");
  });

  it("keeps the safe keys of a refusal and nothing else", async () => {
    stub(
      () =>
        new Response(
          JSON.stringify({ detail: { code: "domain_mismatch", org_domain: "beta.in", user_code: "ABCD2345", secret: "x" } }),
          { status: 409 },
        ),
    );
    const res = await approvePOST(post("{}"));
    expect(res.status).toBe(409);
    expect(await res.json()).toEqual({ detail: { code: "domain_mismatch", org_domain: "beta.in" } });
  });

  it("does not echo the typed code in a refusal", async () => {
    stub(() => new Response(JSON.stringify({ detail: "bad code ABCD2345" }), { status: 422 }));
    const res = await lookupPOST(post('{"user_code":"ABCD2345"}'));
    expect(JSON.stringify(await res.json())).not.toContain("ABCD2345");
  });

  it("passes a numeric Retry-After and drops any other", async () => {
    stub(() => new Response(JSON.stringify({ detail: { code: "locked" } }), { status: 429, headers: { "Retry-After": "120" } }));
    expect((await lookupPOST(post("{}"))).headers.get("Retry-After")).toBe("120");
    stub(() => new Response(JSON.stringify({ detail: { code: "locked" } }), { status: 429, headers: { "Retry-After": "soon\r\nX: y" } }));
    expect((await lookupPOST(post("{}"))).headers.get("Retry-After")).toBeNull();
  });

  it("answers 502 for a gateway redirect", async () => {
    stub(() => new Response(null, { status: 302, headers: { Location: "http://evil.test" } }));
    expect((await lookupPOST(post("{}"))).status).toBe(502);
  });
});

describe("safeDetail", () => {
  it("reads a string detail as empty", () => {
    expect(safeDetail({ detail: "text" })).toEqual({});
    expect(safeDetail(null)).toEqual({});
  });
});
