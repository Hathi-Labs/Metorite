// The BFF relays of the Salesforce mirror (MIR-2a, crm_connectors.md §7.6).
// These cases RUN each handler: who may call it, what goes upstream, and that
// a refusal carries only a short code. S1: a 404 of a dark org passes on.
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

const BIND = "http://localhost:3001";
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

const STATE = {
  active: false,
  run: { status: "ok", code: null, started_at: "2026-12-02T03:00:00+00:00", finished_at: "2026-12-02T03:05:00+00:00",
    objects: 2, written: 40, failed: 0, rows_partial: 0, calls: 12 },
  objects: [{ name: "Account", module: "SF_Account", count: 30, done: true, since: null, read_at: null, skipped: null }],
  skipped: [{ name: "Secret__c", code: "denied" }],
  budget: { spent_24h: 12, allowance: 500, left: 488, daily_limit: null },
};

function request(method: string, path: string, site: string | null = "same-origin") {
  const headers: Record<string, string> = {};
  if (site) headers["sec-fetch-site"] = site;
  return new NextRequest(`${BIND}${path}`, { method, headers });
}

const del = async (site: string | null = "same-origin") => {
  const { DELETE } = await import("./route");
  return DELETE(request("DELETE", "/api/integrations/api/salesforce/mirror", site));
};

beforeEach(() => {
  vi.unstubAllGlobals();
  identity.signedIn = true;
});

describe("GET the mirror state", () => {
  it("passes the state on, with no-store, and sends no body", async () => {
    stubGateway(answer(200, STATE));
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(calls[0].url).toBe("http://gw.test/integrations/api/salesforce/mirror");
    expect(calls[0].init?.method).toBe("GET");
    expect(calls[0].init?.body).toBeUndefined();
    expect(await res.json()).toEqual(STATE);
  });

  it("S1: passes the 404 of a dark org on, as not_available", async () => {
    stubGateway(answer(404, { detail: "Not Found" }));
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "not_available" });
  });

  it("needs a session", async () => {
    identity.signedIn = false;
    stubGateway(answer(200, STATE));
    const { GET } = await import("./route");
    expect((await GET()).status).toBe(401);
    expect(calls).toEqual([]);
  });

  it("refuses a redirect of the gateway", async () => {
    stubGateway(new Response(null, { status: 302, headers: { location: "https://evil.test" } }));
    const { GET } = await import("./route");
    expect((await GET()).status).toBe(502);
  });

  it("answers 502 when the gateway does not answer", async () => {
    calls = [];
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("down"); }));
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ detail: "unreachable" });
  });
});

describe("DELETE the mirror copy", () => {
  it("passes the removed counts on", async () => {
    const removed = { crm_module_records: 30, crm_field_defs: 12, crm_sync_cursors: 3 };
    stubGateway(answer(200, { removed }));
    const res = await del();
    expect(res.status).toBe(200);
    expect(calls[0].url).toBe("http://gw.test/integrations/api/salesforce/mirror");
    expect(calls[0].init?.method).toBe("DELETE");
    expect(calls[0].init?.body).toBeUndefined();
    expect(await res.json()).toEqual({ removed });
  });

  it("passes a 409 run_active on, with the code only", async () => {
    stubGateway(answer(409, { detail: "run_active", echo: "upstream text" }));
    const res = await del();
    expect(res.status).toBe(409);
    expect(await res.json()).toEqual({ detail: "run_active" });
  });

  it("refuses another site, before the gateway", async () => {
    stubGateway(answer(200, {}));
    const res = await del("cross-site");
    expect(res.status).toBe(403);
    expect(calls).toEqual([]);
  });

  it("needs a session", async () => {
    identity.signedIn = false;
    stubGateway(answer(200, {}));
    expect((await del()).status).toBe(401);
    expect(calls).toEqual([]);
  });

  it("reads a long or odd refusal text as failed", async () => {
    stubGateway(answer(500, { detail: "Internal <b>error</b> in the database" }));
    const res = await del();
    expect(res.status).toBe(500);
    expect(await res.json()).toEqual({ detail: "failed" });
  });
});
