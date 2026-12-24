// The BFF relay of Save on the include list (MIR-2c, crm_connectors.md §7.8, S2c2). It RUNS the handler: each gateway answer passes on with its
// status and its short code, and only the objects key goes upstream.
import { NextRequest, NextResponse } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const identity = vi.hoisted(() => ({ signedIn: true }));

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "dana@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "salesforce-mirror-test-secret-32-chars!!",
}));

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  gatewayHeaders: async () => ({ "X-User-Email": "dana@example.com" }),
  requireIdentity: async () =>
    identity.signedIn
      ? { email: "dana@example.com" }
      : NextResponse.json({ error: "Sign in to continue" }, { status: 401 }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

let calls: { url: string; init?: RequestInit }[] = [];

function stubGateway(res: Response) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      return res;
    }),
  );
}

const answer = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function put(body: unknown, site: string | null = "same-origin") {
  const { PUT } = await import("./route");
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (site) headers["sec-fetch-site"] = site;
  return PUT(
    new NextRequest("http://localhost:3001/api/integrations/api/salesforce/mirror/include", {
      method: "PUT",
      headers,
      body: typeof body === "string" ? body : JSON.stringify(body),
    }),
  );
}

beforeEach(() => {
  vi.unstubAllGlobals();
  identity.signedIn = true;
});

describe("PUT include of the mirror", () => {
  it("sends only the objects key upstream, and passes the 200 on", async () => {
    stubGateway(answer(200, { include: ["Account"] }));
    const res = await put({ objects: ["Account"], organization_id: "other-org" });
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ include: ["Account"] });
    expect(calls[0].url).toBe("http://gw.test/integrations/api/salesforce/mirror/include");
    expect(calls[0].init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ objects: ["Account"] });
  });

  it("sends an empty list, which means every object", async () => {
    stubGateway(answer(200, { include: [] }));
    expect((await put({ objects: [] })).status).toBe(200);
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ objects: [] });
  });

  it.each([
    [422, "bad_body"],
    [422, "unknown_object"],
    [409, "run_first"],
  ])("passes %s %s on, with the code only", async (status, code) => {
    stubGateway(answer(status, { detail: code, echo: "secret" }));
    const res = await put({ objects: ["Account"] });
    expect(res.status).toBe(status);
    expect(await res.json()).toEqual({ detail: code });
  });

  it("reads the 404 of a dark org as not_available", async () => {
    stubGateway(answer(404, { detail: "Not Found" }));
    const res = await put({ objects: [] });
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "not_available" });
  });

  it.each([["not json"], [{ objects: "Account" }], [{ objects: [1] }], [{}]])(
    "refuses a bad body %j with 422 before the gateway",
    async (body) => {
      stubGateway(answer(200, {}));
      const res = await put(body);
      expect(res.status).toBe(422);
      expect(await res.json()).toEqual({ detail: "bad_body" });
      expect(calls).toEqual([]);
    },
  );

  it("refuses another site, before the gateway", async () => {
    stubGateway(answer(200, {}));
    expect((await put({ objects: [] }, "cross-site")).status).toBe(403);
    expect(calls).toEqual([]);
  });

  it("needs a session", async () => {
    identity.signedIn = false;
    stubGateway(answer(200, {}));
    expect((await put({ objects: [] })).status).toBe(401);
    expect(calls).toEqual([]);
  });

  it("refuses a redirect of the gateway", async () => {
    stubGateway(new Response(null, { status: 307, headers: { location: "https://evil.test" } }));
    expect((await put({ objects: [] })).status).toBe(502);
  });
});
