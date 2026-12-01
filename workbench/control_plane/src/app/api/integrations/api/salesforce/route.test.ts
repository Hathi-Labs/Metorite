// The BFF relays of the Salesforce connect (API-11): the status and the
// connect. These cases RUN each handler: who may call it, what goes upstream,
// and that no answer holds the secret.
import { NextRequest, NextResponse } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const identity = vi.hoisted(() => ({ signedIn: true }));

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "dana@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "salesforce-test-secret-at-least-32-chars!",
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

const BIND = "http://localhost:3001";
// Built at run time, so the secret scan does not read a fake value as a key.
const SECRET = ["sentinel", "sf", "bff", "secret"].join("-");
const GOOD = { domain: "acme.my.salesforce.com", client_id: "3MVG9-CLIENT-ID-0001", client_secret: SECRET };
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

async function connect(body: unknown, site: string | null = "same-origin") {
  const { POST } = await import("./connect/route");
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (site) headers["sec-fetch-site"] = site;
  return POST(
    new NextRequest(`${BIND}/api/integrations/api/salesforce/connect`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    }),
  );
}

beforeEach(() => {
  vi.unstubAllGlobals();
  identity.signedIn = true;
});

describe("GET the Salesforce status", () => {
  it("passes the status on, with no-store", async () => {
    stubGateway(answer(200, { connected: true, provider: "api:salesforce", domain: "acme.my.salesforce.com" }));
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(calls[0].url).toBe("http://gw.test/integrations/api/salesforce");
    expect((await res.json()).domain).toBe("acme.my.salesforce.com");
  });

  it("passes a 404 of a dark org on, so the console shows no form", async () => {
    stubGateway(answer(404, { detail: "Not Found" }));
    const { GET } = await import("./route");
    expect((await GET()).status).toBe(404);
  });

  it("needs a session", async () => {
    identity.signedIn = false;
    stubGateway(answer(200, {}));
    const { GET } = await import("./route");
    expect((await GET()).status).toBe(401);
    expect(calls).toEqual([]);
  });
});

describe("POST the Salesforce connect", () => {
  it("sends the three keys and nothing else", async () => {
    stubGateway(answer(200, { connected: true }));
    const res = await connect({ ...GOOD, organization_id: "other-org" });
    expect(res.status).toBe(200);
    expect(calls[0].url).toBe("http://gw.test/integrations/api/salesforce/connect");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual(GOOD);
  });

  it("refuses another site", async () => {
    stubGateway(answer(200, {}));
    const res = await connect(GOOD, "cross-site");
    expect(res.status).toBe(403);
    expect(calls).toEqual([]);
  });

  it.each([
    { ...GOOD, client_secret: "short" },
    { ...GOOD, client_secret: "has a space" },
    { ...GOOD, client_id: 12345678 },
    { domain: GOOD.domain, client_id: GOOD.client_id },
    { ...GOOD, domain: "" },
    { ...GOOD, domain: "a\nb" },
  ])("refuses a bad body before the gateway: %#", async (body) => {
    stubGateway(answer(200, {}));
    const res = await connect(body);
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ detail: "bad_body" });
    expect(calls).toEqual([]);
  });

  it("passes a short code on, and never the secret", async () => {
    stubGateway(answer(400, { detail: "sign_in_refused", echo: SECRET }));
    const res = await connect(GOOD);
    expect(res.status).toBe(400);
    const text = await res.text();
    expect(JSON.parse(text)).toEqual({ detail: "sign_in_refused" });
    expect(text).not.toContain(SECRET);
  });

  it("reads a 404 with no code as not available", async () => {
    stubGateway(answer(404, { detail: "Not Found" }));
    const res = await connect(GOOD);
    expect(await res.json()).toEqual({ detail: "not_available" });
  });

  it("refuses a redirect of the gateway", async () => {
    stubGateway(new Response(null, { status: 302, headers: { location: "https://evil.test" } }));
    const res = await connect(GOOD);
    expect(res.status).toBe(502);
  });
});
