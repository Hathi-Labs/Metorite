/**
 * The make-owner route's ORDER is the contract (task 6438), and this suite is
 * its fence: (0) a brand other than Aroh, or an unconfigured tenant door,
 * stops the route before ANY upstream call; (1) the caller's rank is read
 * before any write, because the gateway door trusts this console's token;
 * (2) the tenant check runs before any write, and a refusal there stops the
 * route with nothing changed (review P1); (3) the Console write goes next,
 * and a refusal there stops the route; (4) the tenant write runs only after
 * the Console answered 200.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];

const readOperatorSession = vi.fn();
const readScope = vi.fn();
const makeRegistryOwner = vi.fn();
const makeTenantOwner = vi.fn();
const checkTenantOwner = vi.fn();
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
  readScope: (...a: unknown[]) => {
    calls.push("scope");
    return readScope(...a);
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
    checkTenantOwner: (...a: unknown[]) => {
      calls.push("check");
      return checkTenantOwner(...a);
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
    checkTenantOwner, tenantDoorConfigured, gate]) {
    f.mockReset();
  }
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_caller" });
  tenantDoorConfigured.mockReturnValue(true);
  readScope.mockResolvedValue(ok({ scope: "all", customers: [], enforced: true }));
  readOperatorSession.mockResolvedValue(session("editor"));
  makeRegistryOwner.mockResolvedValue(ok({ changed: true, role: "owner" }));
  makeTenantOwner.mockResolvedValue(ok({ changed: true, roles: ["owner", "admin"] }));
  checkTenantOwner.mockResolvedValue(ok({ eligible: true, already_owner: false }));
});

describe("POST /api/operator/members/make-owner", () => {
  it("checks the tenant, writes the Console, then the tenant, and returns both", async () => {
    const res = await POST(req(good));
    expect(res.status).toBe(200);
    expect(calls).toEqual(["session", "scope", "check", "registry", "tenant"]);
    expect(checkTenantOwner).toHaveBeenCalledWith("acme", EMAIL);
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
    expect(calls).toEqual(["session", "scope", "check", "registry"]);
  });

  for (const [status, detail] of [
    [403, "act not enabled on this deployment"],
    [404, "ana@acme.test is not a member of this organization"],
    [409, "ana@acme.test is suspended in this organization."],
  ] as const) {
    it(`stops at a tenant check ${status}, and never calls the Console`, async () => {
      checkTenantOwner.mockResolvedValue({
        status,
        body: JSON.stringify({ detail }),
      });
      const res = await POST(req(good));
      expect(res.status).toBe(status);
      expect(calls).toEqual(["session", "scope", "check"]);
      expect(makeRegistryOwner).not.toHaveBeenCalled();
      const body = await res.json();
      expect(body.refused_by).toBe("tenant");
      expect(body.split).toBeUndefined();
      expect(body.error).toContain("Nothing was changed on the Console or in the app");
    });
  }

  it("stops with 502 and no write when the check gets no answer", async () => {
    checkTenantOwner.mockRejectedValue(new Error("ECONNREFUSED"));
    const res = await POST(req(good));
    expect(res.status).toBe(502);
    expect(calls).toEqual(["session", "scope", "check"]);
  });

  it("names the split when the tenant write fails after the check passed", async () => {
    makeTenantOwner.mockResolvedValue({
      status: 403,
      body: JSON.stringify({ detail: "act not enabled on this deployment" }),
    });
    const res = await POST(req(good));
    expect(res.status).toBe(403);
    const body = await res.json();
    expect(body.refused_by).toBe("tenant");
    expect(body.registry.changed).toBe(true);
    expect(body.split).toBe(true);
    expect(body.error).toContain("act not enabled on this deployment");
    expect(body.error).toContain("The two planes differ now");
    expect(body.error).toContain("again now");
  });

  it("answers 502 when the gateway does not answer", async () => {
    makeTenantOwner.mockRejectedValue(new Error("ECONNREFUSED"));
    const res = await POST(req(good));
    expect(res.status).toBe(502);
    const body = await res.json();
    expect(body.refused_by).toBe("tenant");
    expect(body.split).toBe(true);
  });
});

describe("a person with assigned customers", () => {
  it("🔴 reaches no tenant for a customer outside", async () => {
    readScope.mockImplementation(async (slug: string | null) =>
      slug === null
        ? ok({ scope: "assigned", customers: [], enforced: true })
        : { status: 404, body: '{"detail":"no organization"}' });
    expect((await POST(req(good))).status).toBe(404);
    expect(new Set(calls)).toEqual(new Set(["session", "scope"]));
  });
});
