// The BFF relay of Sync on the Salesforce mirror (MIR-2a, crm_connectors.md
// §7.6, S3). It RUNS the handler: each gateway answer passes on with its
// status and its short code, and nothing goes upstream from the browser.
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

async function sync(site: string | null = "same-origin", body?: string) {
  const { POST } = await import("./route");
  const headers: Record<string, string> = {};
  if (site) headers["sec-fetch-site"] = site;
  return POST(
    new NextRequest("http://localhost:3001/api/integrations/api/salesforce/mirror/sync", {
      method: "POST",
      headers,
      body,
    }),
  );
}

beforeEach(() => {
  vi.unstubAllGlobals();
  identity.signedIn = true;
});

describe("POST Sync of the mirror", () => {
  it("passes the 202 on, and sends no body upstream", async () => {
    stubGateway(answer(202, { started: true }));
    const res = await sync("same-origin", JSON.stringify({ organization_id: "other-org" }));
    expect(res.status).toBe(202);
    expect(await res.json()).toEqual({ started: true });
    expect(calls[0].url).toBe("http://gw.test/integrations/api/salesforce/mirror/sync");
    expect(calls[0].init?.method).toBe("POST");
    expect(calls[0].init?.body).toBeUndefined();
  });

  it.each([
    [409, "no_connection"],
    [409, "run_active"],
    [429, "too_many_runs"],
  ])("passes %s %s on, with the code only", async (status, code) => {
    stubGateway(answer(status, { detail: code }));
    const res = await sync();
    expect(res.status).toBe(status);
    expect(await res.json()).toEqual({ detail: code });
  });

  it("S1: reads the 404 of a dark org as not_available", async () => {
    stubGateway(answer(404, { detail: "Not Found" }));
    const res = await sync();
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "not_available" });
  });

  it("refuses another site, before the gateway", async () => {
    stubGateway(answer(202, { started: true }));
    const res = await sync("cross-site");
    expect(res.status).toBe(403);
    expect(calls).toEqual([]);
  });

  it("needs a session", async () => {
    identity.signedIn = false;
    stubGateway(answer(202, { started: true }));
    expect((await sync()).status).toBe(401);
    expect(calls).toEqual([]);
  });

  it("refuses a redirect of the gateway", async () => {
    stubGateway(new Response(null, { status: 307, headers: { location: "https://evil.test" } }));
    expect((await sync()).status).toBe(502);
  });
});
