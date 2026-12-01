// The BFF routes of the repositories (WS-SF SF-7a, task 4380), and the one
// project route that the Projects proxy serves.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "dana@example.com" } }),
  isAuthEnabled: true,
  SESSION_SECRET: "github-bff-test-secret-at-least-32-chars!",
}));

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  gatewayHeaders: async () => ({ "X-User-Email": "dana@example.com" }),
  requireIdentity: async () => ({ email: "dana@example.com" }),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

let calls: { url: string; init?: RequestInit }[] = [];

function stubGateway(body: unknown, status = 200) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      return new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      });
    }),
  );
}

const BASE = "http://localhost:3001/api/integrations/github/app/repos";

async function list() {
  const { GET } = await import("./route");
  return GET();
}

async function put(repoId: string, body: unknown, site = "same-origin") {
  const { PUT } = await import("./[repoId]/route");
  const req = new NextRequest(`${BASE}/${repoId}`, {
    method: "PUT",
    headers: { "sec-fetch-site": site, "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  return PUT(req, { params: Promise.resolve({ repoId }) });
}

const LIST = { connected: true, repositories: [] };

describe("the BFF repository list", () => {
  beforeEach(() => vi.unstubAllGlobals());

  it("passes the list of the gateway on", async () => {
    stubGateway(LIST);
    const res = await list();
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual(LIST);
    expect(calls[0].url).toBe("http://gw.test/integrations/github/app/repos");
    expect(calls[0].init?.method).toBe("GET");
  });

  it("the flag off reads 404 not_available", async () => {
    stubGateway({ detail: "Not Found" }, 404);
    const res = await list();
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "not_available" });
  });

  it("a body that is no list is a 502", async () => {
    stubGateway({ nope: 1 });
    expect((await list()).status).toBe(502);
  });

  it("a known code passes, and other upstream text does not", async () => {
    stubGateway({ detail: "rate_limited" }, 503);
    expect(await (await list()).json()).toEqual({ detail: "rate_limited" });
    stubGateway({ detail: "Traceback: secret at /srv/x.py" }, 500);
    expect(await (await list()).json()).toEqual({ detail: "failed" });
  });
});

describe("the BFF repository write", () => {
  beforeEach(() => vi.unstubAllGlobals());

  it("sends only the two keys, to the repository of the path", async () => {
    stubGateway({ repo_id: 7 });
    const res = await put("7", { issues_enabled: true, intake_project_id: "p1", org: "other" });
    expect(res.status).toBe(200);
    expect(calls[0].url).toBe("http://gw.test/integrations/github/app/repos/7");
    expect(calls[0].init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      issues_enabled: true,
      intake_project_id: "p1",
    });
  });

  it("a turn-off sends no intake", async () => {
    stubGateway({ repo_id: 7 });
    await put("7", { issues_enabled: false });
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ issues_enabled: false });
  });

  it("a cross-site write gets 403 and goes nowhere", async () => {
    stubGateway({});
    const res = await put("7", { issues_enabled: true }, "cross-site");
    expect(res.status).toBe(403);
    expect(calls).toHaveLength(0);
  });

  it("an id that is not digits goes nowhere", async () => {
    for (const id of ["..", "7/../x", "abc", "0", "1".repeat(20)]) {
      stubGateway({});
      // The shared path guard answers 400, and the digit rule answers 404.
      expect([400, 404]).toContain((await put(id, { issues_enabled: true })).status);
      expect(calls).toHaveLength(0);
    }
  });

  it("a body with no boolean is a 400", async () => {
    for (const body of [{}, { issues_enabled: "yes" }, { issues_enabled: true, intake_project_id: 5 }]) {
      stubGateway({});
      expect((await put("7", body)).status).toBe(400);
      expect(calls).toHaveLength(0);
    }
  });

  it("keeps a known sentence of the gateway", async () => {
    stubGateway({ detail: "Pick an intake project." }, 422);
    const res = await put("7", { issues_enabled: true });
    expect(res.status).toBe(422);
    expect(await res.json()).toEqual({ detail: "Pick an intake project." });
  });
});

describe("the project link goes through the one Projects proxy", () => {
  beforeEach(() => vi.unstubAllGlobals());

  const path = ["nodes", "p1", "github-repo"];
  const url = "http://localhost:3001/api/projects/nodes/p1/github-repo";

  it("relays GET, PUT and DELETE, with the sentence of a 409", async () => {
    const proxy = await import("@/app/api/projects/[...path]/route");
    for (const method of ["GET", "PUT", "DELETE"] as const) {
      const sentence = "That repository or that project has a link already. Unlink it first.";
      stubGateway({ detail: sentence }, 409);
      const req = new NextRequest(url, {
        method,
        headers: { "content-type": "application/json" },
        ...(method === "PUT" ? { body: JSON.stringify({ repo_id: 7 }) } : {}),
      });
      const res = await proxy[method](req, { params: Promise.resolve({ path }) });
      expect(res.status).toBe(409);
      expect(await res.json()).toEqual({ detail: sentence });
      expect(calls[0].url).toBe("http://gw.test/projects/nodes/p1/github-repo");
      expect(calls[0].init?.method).toBe(method);
      if (method === "PUT") expect(JSON.parse(String(calls[0].init?.body))).toEqual({ repo_id: 7 });
    }
  });
});
