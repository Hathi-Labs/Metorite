// `/api/auth/me` must pass a gateway 503 on, never turn it into "nobody".
//
// 🔴 Measured on production, 2026-10-07: the email sync starved the database
// of IO, the identity read timed out, and a live member signed in as nobody in
// no org. The gateway now answers 503 for that case. This proxy used to turn
// every non-2xx into a 200 of NO_ACCESS, and `resolveAccess` reads a 200 as
// the truth, so the member lost every pane anyway.
//
// Mutation: change the 503 branch back to `NO_ACCESS, { status: 200 }`, and
// the first test fails.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/gateway", () => ({
  GATEWAY_URL: "http://gw.test",
  currentIdentity: async () => ({ email: "a@example.com" }),
  headersActingAs: () => ({}),
  gatewayFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

function stubGateway(status: number, body: unknown = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: status === 503 ? { "Retry-After": "2" } : {},
      }),
    ),
  );
}

describe("/api/auth/me under a gateway that cannot reach the directory", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it("passes a 503 on, so the shell reads it as unavailable", async () => {
    stubGateway(503, { detail: "We could not reach the directory" });
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("2");
    const body = (await res.json()) as Record<string, unknown>;
    // No access fields at all: nothing here may read as "you hold nothing".
    expect(body).not.toHaveProperty("features");
  });

  // Task 6025: a restart answered 200 of NO_ACCESS, which reads as an answer.
  // The shell then drew the whole app around a person who is in no company.
  it.each([500, 502, 504])("reads a %i as nobody answered", async (status) => {
    stubGateway(status);
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("2");
  });

  it("reads a timeout and a lost connection as nobody answered", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new DOMException("timeout", "TimeoutError"); }));
    const { GET } = await import("./route");
    expect((await GET()).status).toBe(503);
  });

  it("keeps the 200 of NO_ACCESS for an answer that says no", async () => {
    stubGateway(403);
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(200);
    expect(await res.json()).toMatchObject({ authenticated: false, features: [] });
  });

  it("forwards a real answer unchanged", async () => {
    stubGateway(200, { email: "a@example.com", features: ["projects"] });
    const { GET } = await import("./route");
    const res = await GET();
    expect(res.status).toBe(200);
    expect(((await res.json()) as { features: string[] }).features).toEqual(["projects"]);
  });
});

// Task 6959: the server adds the display setting, read at request time.
describe("/api/auth/me and TRIAL_NOTICE_HIDDEN", () => {
  const body = { email: "a@example.com", organization: { registry_status: "trial" } };

  beforeEach(() => {
    vi.unstubAllGlobals();
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it.each([undefined, "", "false", "1", "TRUE"])("adds nothing for %j", async (value) => {
    vi.stubEnv("TRIAL_NOTICE_HIDDEN", value);
    stubGateway(200, body);
    const { GET } = await import("./route");
    expect(await (await GET()).json()).toEqual(body);
  });

  it("adds the setting for true, and keeps the state of the company", async () => {
    vi.stubEnv("TRIAL_NOTICE_HIDDEN", "true");
    stubGateway(200, body);
    const { GET } = await import("./route");
    expect(await (await GET()).json()).toEqual({ ...body, trial_notice_hidden: true });
  });
});
