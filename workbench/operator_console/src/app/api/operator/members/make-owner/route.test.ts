/**
 * The make-owner route's ORDER is the contract (task 6438), and this suite is
 * its fence: (0) a brand other than Aroh, or an unconfigured tenant door,
 * stops the route before ANY upstream call; (1) the caller's rank is read
 * before any write, because the gateway door trusts this console's token;
 * (2) the Console write goes first, and a refusal there stops the route;
 * (3) the tenant plane runs only after the Console answered 200.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];

const readOperatorSession = vi.fn();
const makeRegistryOwner = vi.fn();
const makeTenantOwner = vi.fn();
const tenantDoorConfigured = vi.fn();
const gate = vi.fn();
let brandKey = "aroh";

vi.mock("@/lib/console", () => ({
  readOperatorSession: (...a: unknown[]) => {
    calls.push("session");
    return readOperatorSession(...a);
  },
  makeRegistryOwner: (...a: unknown[]) => {
    calls.push("registry");
    return makeRegistryOwner(...a);
  },
  ConsoleUnconfigured: class ConsoleUnconfigured extends Error {},
}));

vi.mock("@/lib/tenantDoor", () => {
  class TenantDoorUnconfigured extends Error {}
  return {
    makeTenantOwner: (...a: unknown[]) => {
      calls.push("tenant");
      return makeTenantOwner(...a);
    },
    tenantDoorConfigured: () => tenantDoorConfigured(),
    TenantDoorUnconfigured,
  };
});

vi.mock("@/lib/brand", () => ({ brand: () => ({ key: brandKey }) }));

vi.mock("@/lib/route", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/route")>();
  return { ...real, gate: () => gate() };
});

import { POST } from "./route";

const EMAIL = "ana@acme.test";

function req(body: unknown): Request {
  return new Request("http://operator.test/api/operator/members/make-owner", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

const good = { org_slug: "acme", email: EMAIL, confirm: EMAIL };
const ok = (body: unknown) => ({ status: 200, body: JSON.stringify(body) });
const session = (role: string) => ok({ method: "session", actor: "op@x.test", role });

beforeEach(() => {
  calls.length = 0;
  brandKey = "aroh";
  for (const f of [readOperatorSession, makeRegistryOwner, makeTenantOwner,
    tenantDoorConfigured, gate]) {
    f.mockReset();
  }
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_caller" });
  tenantDoorConfigured.mockReturnValue(true);
  readOperatorSession.mockResolvedValue(session("editor"));
  makeRegistryOwner.mockResolvedValue(ok({ changed: true, role: "owner" }));
  makeTenantOwner.mockResolvedValue(ok({ changed: true, roles: ["owner", "admin"] }));
});

describe("POST /api/operator/members/make-owner", () => {
  it("writes the Console first, then the tenant plane, and returns both", async () => {
    const res = await POST(req(good));
    expect(res.status).toBe(200);
    expect(calls).toEqual(["session", "registry", "tenant"]);
    expect(makeRegistryOwner).toHaveBeenCalledWith(
      { org_slug: "acme", member_email: EMAIL },
      { authToken: "cc_sess_caller" },
    );
    expect(makeTenantOwner).toHaveBeenCalledWith("acme", EMAIL);
    const body = await res.json();
    expect(body.registry.changed).toBe(true);
    expect(body.tenant.roles).toEqual(["owner", "admin"]);
  });

  it("refuses a confirm that is not the email, with no upstream call", async () => {
    const res = await POST(req({ ...good, confirm: "someone@else.test" }));
    expect(res.status).toBe(400);
    expect(calls).toEqual([]);
  });

  it("refuses on the Metorite brand, with no upstream call", async () => {
    brandKey = "metorite";
    const res = await POST(req(good));
    expect(res.status).toBe(403);
    expect((await res.json()).refused_by).toBe("operator-console");
    expect(calls).toEqual([]);
  });

  it("answers 503 and touches nothing when the tenant door is not configured", async () => {
    tenantDoorConfigured.mockReturnValue(false);
    const res = await POST(req(good));
    expect(res.status).toBe(503);
    expect(calls).toEqual([]);
  });

  it("refuses a viewer before any write", async () => {
    readOperatorSession.mockResolvedValue(session("viewer"));
    const res = await POST(req(good));
    expect(res.status).toBe(403);
    expect(calls).toEqual(["session"]);
  });

  it("relays a Console refusal and never calls the tenant plane", async () => {
    makeRegistryOwner.mockResolvedValue({
      status: 409,
      body: JSON.stringify({ detail: "not an active or invited member" }),
    });
    const res = await POST(req(good));
    expect(res.status).toBe(409);
    expect(calls).toEqual(["session", "registry"]);
  });

  it("names the tenant plane when the gateway refuses, and keeps the Console result", async () => {
    makeTenantOwner.mockResolvedValue({
      status: 403,
      body: JSON.stringify({ detail: "act not enabled on this deployment" }),
    });
    const res = await POST(req(good));
    expect(res.status).toBe(403);
    const body = await res.json();
    expect(body.refused_by).toBe("tenant");
    expect(body.registry.changed).toBe(true);
    expect(body.error).toContain("act not enabled on this deployment");
    expect(body.error).toContain("a repeat is safe");
  });

  it("answers 502 when the gateway does not answer", async () => {
    makeTenantOwner.mockRejectedValue(new Error("ECONNREFUSED"));
    const res = await POST(req(good));
    expect(res.status).toBe(502);
    expect((await res.json()).refused_by).toBe("tenant");
  });
});
