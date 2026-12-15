/**
 * The seat route's ORDER on the Aroh brand is the contract (task 6348):
 * (0) an unconfigured tenant door stops the route before ANY upstream call;
 * (1) the Console seat goes first, so a refusal at the cap writes nothing;
 * (2) the tenant plane makes the person a member, and a refusal there gives
 * back only the seat that this call took; (3) the Console roster goes last.
 * On Metorite the route is the Console seat alone, as before.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];

const assignSeat = vi.fn();
const releaseSeat = vi.fn();
const addRegistryMember = vi.fn();
const addTenantMember = vi.fn();
const tenantDoorConfigured = vi.fn();
const gate = vi.fn();

vi.mock("@/lib/console", () => ({
  assignSeat: (...a: unknown[]) => {
    calls.push("seat");
    return assignSeat(...a);
  },
  releaseSeat: (...a: unknown[]) => {
    calls.push("release");
    return releaseSeat(...a);
  },
  addRegistryMember: (...a: unknown[]) => {
    calls.push("registry");
    return addRegistryMember(...a);
  },
  ConsoleUnconfigured: class ConsoleUnconfigured extends Error {},
}));

vi.mock("@/lib/tenantDoor", () => {
  class TenantDoorUnconfigured extends Error {}
  return {
    addTenantMember: (...a: unknown[]) => {
      calls.push("tenant");
      return addTenantMember(...a);
    },
    tenantDoorConfigured: () => tenantDoorConfigured(),
    TenantDoorUnconfigured,
  };
});

vi.mock("@/lib/route", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/route")>();
  return { ...real, gate: () => gate() };
});

import { POST } from "./route";

const EMAIL = "akram@shaurryatele.com";
const SLUG = "shaurrya-teleservices";

function req(body: unknown): Request {
  return new Request("http://operator.test/api/operator/seats", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

const good = (plan = "core") => ({ org_slug: SLUG, plan_slug: plan, email: EMAIL });
const ok = (body: unknown) => ({ status: 200, body: JSON.stringify(body) });

beforeEach(() => {
  calls.length = 0;
  for (const f of [assignSeat, releaseSeat, addRegistryMember, addTenantMember, tenantDoorConfigured, gate]) {
    f.mockReset();
  }
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_x" });
  tenantDoorConfigured.mockReturnValue(true);
  assignSeat.mockResolvedValue(ok({ assigned: true, plan_slug: "core", seat: "allocated" }));
  releaseSeat.mockResolvedValue(ok({ released: true }));
  addTenantMember.mockResolvedValue(ok({ email: EMAIL, created: true, status: "active" }));
  addRegistryMember.mockResolvedValue(ok({ created: true, status: "invited" }));
  vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("Aroh, Core seat — the seat AND the membership", () => {
  it("seats, then makes a member, then writes the roster, in that order", async () => {
    const res = await POST(req(good()));
    expect(res.status).toBe(200);
    expect(calls).toEqual(["seat", "tenant", "registry"]);
    const body = await res.json();
    expect(body.seat).toBe("allocated");
    expect(body.member.status).toBe("active");
    // The org is the page's org, and the caller's session reaches the Console.
    expect(assignSeat).toHaveBeenCalledWith(
      { org_slug: SLUG, plan_slug: "core", email: EMAIL },
      { authToken: "cc_sess_x" },
    );
    expect(addTenantMember).toHaveBeenCalledWith(SLUG, EMAIL);
    expect(addRegistryMember).toHaveBeenCalledWith(
      { org_slug: SLUG, member_email: EMAIL },
      { authToken: "cc_sess_x" },
    );
  });

  it("an unconfigured tenant door touches nothing", async () => {
    tenantDoorConfigured.mockReturnValue(false);
    const res = await POST(req(good()));
    expect(res.status).toBe(503);
    expect(calls).toEqual([]);
    expect((await res.json()).error).toContain("Nothing was changed");
  });

  it("a refusal at the cap writes nothing on the tenant plane", async () => {
    assignSeat.mockResolvedValue({
      status: 409,
      body: JSON.stringify({ detail: { reason: "seat_cap_exceeded", buy_more: { purchased: 25, assigned: 25 } } }),
    });
    const res = await POST(req(good()));
    expect(res.status).toBe(409);
    expect(calls).toEqual(["seat"]);
    expect((await res.json()).detail.reason).toBe("seat_cap_exceeded");
  });

  it("a tenant refusal gives back the seat this call took", async () => {
    addTenantMember.mockResolvedValue({
      status: 409,
      // The gateway's own words, as `operator.add_organization_member` sends them.
      body: JSON.stringify({ detail: { reason: "member_removed", message:
        `${EMAIL} is removed in this organization. An admin of the organization must ` +
        "reinstate them in the app first. Nothing was changed." } }),
    });
    const res = await POST(req(good()));
    expect(res.status).toBe(409);
    expect(calls).toEqual(["seat", "tenant", "release"]);
    const body = await res.json();
    expect(body.refused_by).toBe("tenant");
    // One full stop between the reason and the seat, and no claim that
    // nothing changed: this route gave the seat back.
    expect(body.error).toBe(
      `the app did not make ${EMAIL} a member: ${EMAIL} is removed in this organization. ` +
      "An admin of the organization must reinstate them in the app first. The seat was given back.",
    );
    expect(body.error).not.toContain("..");
    expect(body.error).not.toContain("Nothing was changed");
  });

  it("a 404 from the gateway names the reason once and gives the seat back", async () => {
    addTenantMember.mockResolvedValue({ status: 404, body: JSON.stringify({ detail: `No member '${EMAIL}'.` }) });
    const res = await POST(req(good()));
    expect(res.status).toBe(404);
    expect(calls).toEqual(["seat", "tenant", "release"]);
    expect((await res.json()).error).toBe(
      `the app did not make ${EMAIL} a member: No member '${EMAIL}'. The seat was given back.`,
    );
  });

  it("a tenant refusal keeps a seat the person already held", async () => {
    assignSeat.mockResolvedValue(ok({ assigned: true, seat: "already_held" }));
    addTenantMember.mockResolvedValue({ status: 409, body: JSON.stringify({ detail: { reason: "member_removed", message: "removed" } }) });
    const res = await POST(req(good()));
    expect(res.status).toBe(409);
    expect(releaseSeat).not.toHaveBeenCalled();
    expect((await res.json()).error).toContain("They keep the seat they already held.");
  });

  it("a Console answer with no seat field keeps the seat on a refusal (fail closed)", async () => {
    assignSeat.mockResolvedValue(ok({ assigned: true }));
    addTenantMember.mockResolvedValue({ status: 409, body: JSON.stringify({ detail: { reason: "member_removed", message: "removed" } }) });
    const res = await POST(req(good()));
    expect(res.status).toBe(409);
    expect(releaseSeat).not.toHaveBeenCalled();
  });

  it("a gateway that does not answer gets one retry, and then the seat stays", async () => {
    addTenantMember.mockRejectedValue(new TypeError("fetch failed"));
    const res = await POST(req(good()));
    expect(res.status).toBe(502);
    expect(addTenantMember).toHaveBeenCalledTimes(2);
    expect(releaseSeat).not.toHaveBeenCalled();
    const body = await res.json();
    expect(body.error).toContain("The seat stays. Press Assign seat again");
  });

  it("a 5xx then a success on the retry makes the member", async () => {
    addTenantMember
      .mockResolvedValueOnce({ status: 502, body: "{}" })
      .mockResolvedValueOnce(ok({ status: "added" }));
    const res = await POST(req(good()));
    expect(res.status).toBe(200);
    expect(addTenantMember).toHaveBeenCalledTimes(2);
    expect(releaseSeat).not.toHaveBeenCalled();
  });

  it("a roster failure still answers 200, because the person can sign in", async () => {
    addRegistryMember.mockResolvedValue({ status: 500, body: "boom" });
    const res = await POST(req(good()));
    expect(res.status).toBe(200);
    expect((await res.json()).registry.error).toContain("500");
  });

  it("a repeat is idempotent end to end", async () => {
    assignSeat.mockResolvedValue(ok({ assigned: true, seat: "already_held" }));
    addTenantMember.mockResolvedValue(ok({ email: EMAIL, created: false, status: "active", already_member: true }));
    addRegistryMember.mockResolvedValue(ok({ created: false, status: "invited" }));
    const res = await POST(req(good()));
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.seat).toBe("already_held");
    expect(body.member.already_member).toBe(true);
    expect(calls).not.toContain("release");
  });

  it("refuses a body with no address before any upstream call", async () => {
    const res = await POST(req({ org_slug: SLUG, plan_slug: "core", email: "" }));
    expect(res.status).toBe(400);
    expect(calls).toEqual([]);
  });
});

describe("the seat alone — Metorite, or another plan", () => {
  it("is the Console seat and nothing else on Metorite", async () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "metorite");
    const res = await POST(req(good()));
    expect(res.status).toBe(200);
    expect(calls).toEqual(["seat"]);
  });

  it("is the Console seat alone for a plan that is not Core", async () => {
    const res = await POST(req(good("sales")));
    expect(res.status).toBe(200);
    expect(calls).toEqual(["seat"]);
  });
});
