/**
 * The tenant door's member act (owner request, 2026-10-15). It must send both
 * tokens on the outgoing request and nowhere else, address the member by slug
 * and email, carry the confirmation verbatim, and fail CLOSED when any of the
 * three values is missing.
 */
import { describe, expect, it } from "vitest";
import type { FetchLike } from "./console";
import {
  checkTenantOwner,
  checkTenantProvision,
  makeTenantOwner,
  provisionTenantOrg,
  removeTenantMember,
  renameTenantOrg,
  tenantDoorConfigured,
  TenantDoorUnconfigured,
  type TenantDoorEnv,
} from "./tenantDoor";

const ENV: TenantDoorEnv = {
  url: "http://gateway.test",
  internalToken: "internal-secret",
  operatorToken: "door-secret",
};

function captureFetch(response: { status: number; body: string }) {
  const calls: { url: string; init: Parameters<FetchLike>[1] }[] = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return { status: response.status, text: async () => response.body };
  };
  return { calls, fetchImpl };
}

describe("removeTenantMember", () => {
  it("DELETEs the member path with mode and the email as confirm", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await removeTenantMember("acme", "ana+x@acme.test", "purge", {
      env: ENV,
      fetchImpl,
    });
    expect(calls).toHaveLength(1);
    expect(calls[0].init.method).toBe("DELETE");
    expect(calls[0].url).toBe(
      "http://gateway.test/internal/operator/organizations/acme/members/" +
        "ana%2Bx%40acme.test?mode=purge&confirm=ana%2Bx%40acme.test",
    );
  });

  it("sends BOTH tokens, each in its own header, and no body", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await removeTenantMember("acme", "ana@acme.test", "remove", {
      env: ENV,
      fetchImpl,
    });
    expect(calls[0].init.headers.Authorization).toBe("Bearer internal-secret");
    expect(calls[0].init.headers["X-Operator-Token"]).toBe("door-secret");
    expect(calls[0].init.body).toBeUndefined();
  });

  it("returns the door's status and body, and no token", async () => {
    const door = JSON.stringify({ status: "removed", email: "ana@acme.test" });
    const { fetchImpl } = captureFetch({ status: 200, body: door });
    const result = await removeTenantMember("acme", "ana@acme.test", "remove", {
      env: ENV,
      fetchImpl,
    });
    expect(result).toEqual({ status: 200, body: door });
    expect(JSON.stringify(result)).not.toContain("secret");
  });

  it("fails CLOSED, before any request, when a value is missing", async () => {
    for (const missing of ["url", "internalToken", "operatorToken"] as const) {
      const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
      const env = { ...ENV, [missing]: undefined };
      expect(tenantDoorConfigured(env)).toBe(false);
      await expect(
        removeTenantMember("acme", "ana@acme.test", "remove", { env, fetchImpl }),
      ).rejects.toBeInstanceOf(TenantDoorUnconfigured);
      expect(calls).toHaveLength(0);
    }
    expect(tenantDoorConfigured(ENV)).toBe(true);
  });
});

// CP-8 "Rename an organization" (2026-10-27). The slug goes in the PATH, and
// the body carries the name and nothing else: the gateway takes the tenant
// from the path.
describe("renameTenantOrg", () => {
  it("PATCHes the org path with the name as the only body field", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await renameTenantOrg("acme co", "Shaurrya Tele", { env: ENV, fetchImpl });
    expect(calls).toHaveLength(1);
    expect(calls[0].init.method).toBe("PATCH");
    expect(calls[0].url).toBe(
      "http://gateway.test/internal/operator/organizations/acme%20co",
    );
    expect(JSON.parse(calls[0].init.body ?? "")).toEqual({
      name: "Shaurrya Tele",
    });
    expect(calls[0].init.headers["Content-Type"]).toBe("application/json");
  });

  it("sends BOTH tokens, each in its own header", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await renameTenantOrg("acme", "X", { env: ENV, fetchImpl });
    expect(calls[0].init.headers.Authorization).toBe("Bearer internal-secret");
    expect(calls[0].init.headers["X-Operator-Token"]).toBe("door-secret");
    expect(calls[0].init.body).not.toContain("secret");
  });

  it("returns the door's status and body verbatim", async () => {
    const door = JSON.stringify({ detail: "The organization name cannot be empty." });
    const { fetchImpl } = captureFetch({ status: 422, body: door });
    const result = await renameTenantOrg("acme", "", { env: ENV, fetchImpl });
    expect(result).toEqual({ status: 422, body: door });
  });

  it("fails CLOSED, before any request, when a value is missing", async () => {
    for (const missing of ["url", "internalToken", "operatorToken"] as const) {
      const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
      const env = { ...ENV, [missing]: undefined };
      await expect(
        renameTenantOrg("acme", "X", { env, fetchImpl }),
      ).rejects.toBeInstanceOf(TenantDoorUnconfigured);
      expect(calls).toHaveLength(0);
    }
  });
});

// Task 6438 "Make owner". The slug and the address go in the PATH, and there
// is no body, so this console names no role.
describe("makeTenantOwner", () => {
  it("POSTs the member's make-owner path with no body", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await makeTenantOwner("acme co", "ana+1@acme.test", { env: ENV, fetchImpl });
    expect(calls).toHaveLength(1);
    expect(calls[0].init.method).toBe("POST");
    expect(calls[0].url).toBe(
      "http://gateway.test/internal/operator/organizations/acme%20co" +
        "/members/ana%2B1%40acme.test/make-owner",
    );
    expect(calls[0].init.body).toBeUndefined();
    expect(calls[0].init.headers.Authorization).toBe("Bearer internal-secret");
    expect(calls[0].init.headers["X-Operator-Token"]).toBe("door-secret");
  });

  it("asks the check mode with ?check=true and no body", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await checkTenantOwner("acme", "ana@acme.test", { env: ENV, fetchImpl });
    expect(calls[0].init.method).toBe("POST");
    expect(calls[0].url).toBe(
      "http://gateway.test/internal/operator/organizations/acme" +
        "/members/ana%40acme.test/make-owner?check=true",
    );
    expect(calls[0].init.body).toBeUndefined();
    expect(calls[0].init.headers["X-Operator-Token"]).toBe("door-secret");
  });

  it("returns the door's status and body verbatim", async () => {
    const door = JSON.stringify({ detail: "act not enabled on this deployment" });
    const { fetchImpl } = captureFetch({ status: 403, body: door });
    const result = await makeTenantOwner("acme", "ana@acme.test", { env: ENV, fetchImpl });
    expect(result).toEqual({ status: 403, body: door });
  });

  it("fails CLOSED, before any request, when a value is missing", async () => {
    for (const missing of ["url", "internalToken", "operatorToken"] as const) {
      const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
      const env = { ...ENV, [missing]: undefined };
      await expect(
        makeTenantOwner("acme", "ana@acme.test", { env, fetchImpl }),
      ).rejects.toBeInstanceOf(TenantDoorUnconfigured);
      expect(calls).toHaveLength(0);
    }
  });
});

describe("provisionTenantOrg and checkTenantProvision (SGN-8)", () => {
  it("POSTs the slug in the path, with both tokens and NO body", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await provisionTenantOrg("acme", { env: ENV, fetchImpl });
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(
      "http://gateway.test/internal/operator/organizations/acme/provision",
    );
    expect(calls[0].init.method).toBe("POST");
    expect(calls[0].init.headers).toEqual({
      Authorization: "Bearer internal-secret",
      "X-Operator-Token": "door-secret",
    });
    // The gateway reads the name and the owner from the Console itself.
    expect(calls[0].init.body).toBeUndefined();
  });

  it("the check says the name and the owner, and asks for no write", async () => {
    const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
    await checkTenantProvision(
      "acme",
      { name: "Acme", owner_email: "ana@acme.test" },
      { env: ENV, fetchImpl },
    );
    expect(calls[0].url).toBe(
      "http://gateway.test/internal/operator/organizations/acme/provision?check=true",
    );
    expect(JSON.parse(calls[0].init.body ?? "")).toEqual({
      name: "Acme",
      owner_email: "ana@acme.test",
    });
  });

  it("fails closed, with no request, when any value is missing", async () => {
    for (const key of ["url", "internalToken", "operatorToken"] as const) {
      const { calls, fetchImpl } = captureFetch({ status: 200, body: "{}" });
      const env = { ...ENV, [key]: undefined };
      await expect(provisionTenantOrg("acme", { env, fetchImpl })).rejects.toBeInstanceOf(
        TenantDoorUnconfigured,
      );
      expect(calls).toEqual([]);
    }
  });
});
