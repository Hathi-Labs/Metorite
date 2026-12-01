// The BFF form of the company's own MCP OAuth client (WS-54 IN-8e, row O19).
//
// These cases RUN the handler: who may call it, what goes upstream, and that
// only the five fields of the form come back.
import { readFileSync } from "node:fs";
import { NextRequest, NextResponse } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const identity = vi.hoisted(() => ({ signedIn: true }));

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "dana@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "client-test-secret-at-least-32-characters!",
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
const FORM = {
  redirect_uri: "https://app.metorite.test/api/integrations/mcp/oauth/callback",
  client_id: "3MVG9key",
  has_secret: true,
  token_host: "login.salesforce.com",
  error: "",
};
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

async function read(name = "salesforce", { site = "same-origin" }: { site?: string | null } = {}) {
  const { GET } = await import("./route");
  const headers: Record<string, string> = {};
  if (site) headers["sec-fetch-site"] = site;
  const req = new NextRequest(`${BIND}/api/integrations/mcp/${name}/oauth/client?org=other`, { headers });
  return GET(req, { params: Promise.resolve({ name }) });
}

describe("the BFF form of the company's own MCP client", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    identity.signedIn = true;
  });

  it("asks the gateway once, as the member, with no query and no body", async () => {
    stubGateway(answer(200, FORM));
    const res = await read();
    expect(res.status).toBe(200);
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe("http://gw.test/integrations/mcp/salesforce/oauth/client");
    expect(calls[0].init?.method).toBe("GET");
    expect(calls[0].init?.body).toBeUndefined();
    expect(calls[0].init?.redirect).toBe("manual");
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(await res.json()).toEqual(FORM);
  });

  it("passes on only the five fields, each of its own type", async () => {
    stubGateway(
      answer(200, {
        ...FORM,
        client_secret: "SENTINEL-leak",
        has_secret: "yes",
        client_id: 42,
        error: "Not a code at all",
      }),
    );
    const res = await read();
    const body = await res.json();
    expect(body).toEqual({ ...FORM, client_id: "", has_secret: false, error: "" });
    expect(JSON.stringify(body)).not.toContain("SENTINEL");
  });

  it("refuses a redirect URI that is not https", async () => {
    for (const uri of ["http://app.test/cb", "javascript:alert(1)", 7, null]) {
      stubGateway(answer(200, { ...FORM, redirect_uri: uri }));
      const res = await read();
      expect(res.status, String(uri)).toBe(502);
    }
  });

  it("answers 404 not_available when the flag is off at the gateway", async () => {
    stubGateway(answer(404, { detail: "Not Found" }));
    const res = await read();
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "not_available" });
  });

  it("refuses a read that another site sends, before any call", async () => {
    for (const site of ["cross-site", "same-site", null]) {
      stubGateway(answer(200, FORM));
      const res = await read("salesforce", { site });
      expect(res.status, String(site)).toBe(403);
      expect(calls).toHaveLength(0);
    }
  });

  it("answers a signed-out caller with 401 and calls nothing", async () => {
    identity.signedIn = false;
    stubGateway(answer(200, FORM));
    const res = await read();
    expect(res.status).toBe(401);
    expect(calls).toHaveLength(0);
  });

  it("refuses a path segment that could climb out of the route", async () => {
    stubGateway(answer(200, FORM));
    const res = await read("..");
    expect(res.status).toBe(400);
    expect(calls).toHaveLength(0);
  });

  it("turns a gateway redirect into a 502, and follows nothing", async () => {
    stubGateway(new Response(null, { status: 302, headers: { location: "https://evil.example" } }));
    const res = await read();
    expect(res.status).toBe(502);
    expect(res.headers.get("location")).toBeNull();
  });

  it("never logs, and never reads the request body", () => {
    const source = readFileSync(new URL("./route.ts", import.meta.url), "utf8");
    const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    expect(code).not.toMatch(/console\.|logger|\blog\(/);
    expect(code).not.toMatch(/req\.(json|text|formData|body|nextUrl)/);
  });
});
