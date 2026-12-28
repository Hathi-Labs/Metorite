/**
 * The create route's ORDER is the contract (SGN-8, task 6621), and this suite
 * is its fence.
 *
 * Flag off: one Console call with the body as it came, as before SGN-8. Flag
 * on: the door is configured, then the rank, then the app's no-write check,
 * then the Console, then the app. After the Console write the answer is always
 * a 200 with the minted key in it, because the key exists nowhere else.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];

const readOperatorSession = vi.fn();
const readScope = vi.fn();
const provisionOrg = vi.fn();
const checkTenantProvision = vi.fn();
const provisionTenantOrg = vi.fn();
const tenantDoorConfigured = vi.fn();
const gate = vi.fn();

// Flag off runs the real `proxyToConsole`, whose gate reads the cookie jar.
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: () => ({ value: "rig-secret" }) }),
}));

vi.mock("@/lib/console", () => ({
  readOperatorSession: (...a: unknown[]) => {
    calls.push("session");
    return readOperatorSession(...a);
  },
  provisionOrg: (...a: unknown[]) => {
    calls.push("registry");
    return provisionOrg(...a);
  },
  readScope: (...a: unknown[]) => {
    calls.push("scope");
    return readScope(...a);
  },
  ConsoleUnconfigured: class ConsoleUnconfigured extends Error {},
}));

vi.mock("@/lib/tenantDoor", () => ({
  checkTenantProvision: (...a: unknown[]) => {
    calls.push("check");
    return checkTenantProvision(...a);
  },
  provisionTenantOrg: (...a: unknown[]) => {
    calls.push("tenant");
    return provisionTenantOrg(...a);
  },
  tenantDoorConfigured: () => tenantDoorConfigured(),
  TenantDoorUnconfigured: class TenantDoorUnconfigured extends Error {},
}));

vi.mock("@/lib/route", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/route")>();
  return { ...real, gate: () => gate() };
});

import { UNREADABLE } from "@/lib/provision";
import { POST } from "./route";

const OWNER = "ana@acme.test";
const FORM = {
  slug: "acme",
  name: "Acme",
  owner_email: OWNER,
  deployment_label: "gateway",
  core_seats: 5,
};
// Low entropy on purpose (`provision.test.ts` says why).
const KEY = { prefix: "cc_live_fixture", token: "cc_live_fixture_notarealsecret" };
const CREATED = { organization_id: "o1", slug: "acme", created: true, key: KEY };

const HTML = "<html><body><h1>Bad gateway</h1></body></html>";

const post = (body: unknown = FORM) =>
  POST(
    new Request("http://operator.test/api/operator/provision", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
const answers = (status: number, body: unknown) => ({
  status,
  body: typeof body === "string" ? body : JSON.stringify(body),
});
const session = (role: string) =>
  answers(200, { method: "session", actor: "op@x.test", role });

const HAPPY = ["session", "scope", "check", "registry", "tenant"];

beforeEach(() => {
  calls.length = 0;
  for (const f of [readOperatorSession, provisionOrg, checkTenantProvision,
    provisionTenantOrg, tenantDoorConfigured, gate]) {
    f.mockReset();
  }
  vi.stubEnv("OPERATOR_PROVISION_BOTH_PLANES", "1");
  vi.stubEnv("OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL", "gateway");
  vi.stubEnv("OPERATOR_CONSOLE_STAFF_SECRET", "rig-secret");
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_caller" });
  tenantDoorConfigured.mockReturnValue(true);
  readScope.mockResolvedValue(answers(200, { scope: "all", customers: [], enforced: true }));
  readOperatorSession.mockResolvedValue(session("editor"));
  checkTenantProvision.mockResolvedValue(answers(200, { eligible: true }));
  provisionOrg.mockResolvedValue(answers(200, CREATED));
  provisionTenantOrg.mockResolvedValue(answers(200, { created: true }));
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

describe("with the flag off", () => {
  for (const off of [undefined, "", "0", "false"]) {
    it(`relays the Console's answer byte for byte (${String(off)})`, async () => {
      vi.stubEnv("OPERATOR_PROVISION_BOTH_PLANES", off);
      const raw = '{ "organization_id":"o1",  "slug":"acme" }';
      provisionOrg.mockResolvedValue(answers(200, raw));
      const odd = { ...FORM, slug: " Acme ", extra: 1 };
      const res = await post(odd);
      expect(res.status).toBe(200);
      expect(await res.text()).toBe(raw);
      expect(calls).toEqual(["registry"]);
      // The body goes as it came: no trim, no check, no extra field dropped.
      expect(provisionOrg.mock.calls[0][0]).toEqual(odd);
    });
  }
});

describe("with the flag on", () => {
  it("checks the app, writes the Console, then the app, in that order", async () => {
    const res = await post();
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ...CREATED, tenant: { state: "made" } });
    expect(calls).toEqual(HAPPY);
    expect(provisionOrg).toHaveBeenCalledWith(FORM, { authToken: "cc_sess_caller" });
    expect(checkTenantProvision.mock.calls[0][1]).toMatchObject({
      name: "Acme",
      owner_email: OWNER,
    });
    // The write names the slug only. The gateway reads the rest itself.
    expect(provisionTenantOrg.mock.calls).toEqual([["acme"]]);
  });

  it("gives both planes the same trimmed values", async () => {
    await post({ ...FORM, slug: " acme ", owner_email: ` ${OWNER} ` });
    expect(provisionOrg.mock.calls[0][0]).toEqual(FORM);
    expect(checkTenantProvision.mock.calls[0][0]).toBe("acme");
  });

  it("stops at the gate with no upstream call", async () => {
    gate.mockResolvedValue({ ok: false, refusal: new Response("no", { status: 401 }) });
    expect((await post()).status).toBe(401);
    expect(calls).toEqual([]);
  });

  it("answers 503 and touches nothing when the door is not configured", async () => {
    tenantDoorConfigured.mockReturnValue(false);
    expect((await post()).status).toBe(503);
    expect(calls).toEqual([]);
  });

  it("refuses a viewer BEFORE the check, which tells if an address is in use", async () => {
    readOperatorSession.mockResolvedValue(session("viewer"));
    expect((await post()).status).toBe(403);
    expect(calls).toEqual(["session"]);
  });

  it("fails closed on a session read it cannot parse", async () => {
    readOperatorSession.mockResolvedValue(answers(200, "<html>"));
    expect((await post()).status).toBe(502);
    expect(calls).toEqual(["session"]);
  });

  it("refuses a slug that cannot sit in a URL path, with no call", async () => {
    expect((await post({ ...FORM, slug: "../acme" })).status).toBe(400);
    expect(calls).toEqual([]);
  });

  it("names the refusal of an address in another company, and writes nothing", async () => {
    checkTenantProvision.mockResolvedValue(
      answers(409, {
        detail: {
          reason: "owner_belongs_elsewhere",
          message: "This address already belongs to another company.",
        },
      }),
    );
    const res = await post();
    expect(res.status).toBe(409);
    expect(await res.json()).toEqual({
      error:
        "This address already belongs to another company. This create changed nothing.",
      refused_by: "tenant",
    });
    expect(calls).toEqual(["session", "scope", "check"]);
  });

  it("shows the refusal of a second owner, and writes nothing", async () => {
    // The text is the gateway's (`_check_provision`, reason `owner_is_another`).
    const message =
      "The billing registry names another owner for this customer. Open the " +
      "customer to see its owner, and use that address.";
    checkTenantProvision.mockResolvedValue(
      answers(409, { detail: { reason: "owner_is_another", message } }),
    );
    const res = await post();
    expect(res.status).toBe(409);
    expect((await res.json()).error).toBe(`${message} This create changed nothing.`);
    expect(calls).toEqual(["session", "scope", "check"]);
  });

  for (const status of [200, 404, 502]) {
    it(`never shows an HTML ${status} of the check, and stops there`, async () => {
      checkTenantProvision.mockResolvedValue(answers(status, HTML));
      const res = await post();
      expect(res.status).toBe(status === 404 ? 404 : 502);
      expect((await res.json()).error).toBe(`${UNREADABLE} This create changed nothing.`);
      expect(calls).toEqual(["session", "scope", "check"]);
    });
  }

  for (const [name, mock] of [
    ["a 503", () => checkTenantProvision.mockResolvedValue(answers(503, { detail: "x" }))],
    ["a 204", () => checkTenantProvision.mockResolvedValue(answers(204, ""))],
    ["a throw", () => checkTenantProvision.mockRejectedValue(new Error("refused"))],
  ] as const) {
    it(`never reads ${name} of the check as "eligible"`, async () => {
      mock();
      expect((await post()).status).not.toBe(200);
      expect(calls).toEqual(["session", "scope", "check"]);
    });
  }

  it("relays a Console refusal as it came, and never writes the app", async () => {
    provisionOrg.mockResolvedValue(answers(409, { detail: "is cancelled" }));
    const res = await post();
    expect(res.status).toBe(409);
    expect(await res.json()).toEqual({ detail: "is cancelled" });
    expect(calls).toEqual(["session", "scope", "check", "registry"]);
  });

  it("reads `created: false` of the app as made, because the sweep can win", async () => {
    provisionTenantOrg.mockResolvedValue(answers(200, { created: false }));
    expect((await (await post()).json()).tenant).toEqual({ state: "made" });
  });
});

describe("the minted key survives each failure of the app", () => {
  it("retries a 5xx once, and the second answer counts", async () => {
    provisionTenantOrg.mockResolvedValueOnce(answers(503, { detail: "x" }));
    const res = await post();
    expect(calls).toEqual([...HAPPY, "tenant"]);
    expect(await res.json()).toEqual({ ...CREATED, tenant: { state: "made" } });
  });

  for (const [name, mock, reason, tries] of [
    [
      "two 5xx",
      () =>
        provisionTenantOrg.mockResolvedValue(
          answers(503, { detail: { reason: "unavailable", message: "Not now." } }),
        ),
      "Not now.",
      2,
    ],
    [
      "no answer",
      () => provisionTenantOrg.mockRejectedValue(new Error("ECONNREFUSED")),
      "The app did not answer.",
      2,
    ],
    [
      "a 409",
      () => provisionTenantOrg.mockResolvedValue(answers(409, { detail: "has an alias" })),
      "has an alias.",
      1,
    ],
  ] as const) {
    it(`${name}: 200, the key, and pending with the reason`, async () => {
      mock();
      const res = await post();
      expect(res.status).toBe(200);
      expect(await res.json()).toEqual({
        ...CREATED,
        tenant: { state: "pending", reason },
      });
      expect(calls.filter((c) => c === "tenant")).toHaveLength(tries);
    });
  }

  for (const status of [200, 502]) {
    it(`an HTML ${status} is pending with a fixed sentence, never "made"`, async () => {
      provisionTenantOrg.mockResolvedValue(answers(status, HTML));
      expect(await (await post()).json()).toEqual({
        ...CREATED,
        tenant: { state: "pending", reason: UNREADABLE },
      });
    });
  }

  it("a gateway that hangs does not hold the key", async () => {
    vi.useFakeTimers();
    provisionTenantOrg.mockReturnValue(new Promise(() => {}));
    const pending = post();
    await vi.advanceTimersByTimeAsync(30_000);
    const body = await (await pending).json();
    expect(body.key).toEqual(KEY);
    expect(body.tenant.state).toBe("pending");
  });

  it("relays a 200 it cannot parse, so no key is hidden", async () => {
    provisionOrg.mockResolvedValue(answers(200, "not json"));
    expect(await (await post()).text()).toBe("not json");
  });
});

describe("a customer of another server", () => {
  for (const [name, home] of [
    ["another label", "other-box"],
    ["no own label", ""],
  ] as const) {
    it(`writes the Console only and says so (${name})`, async () => {
      vi.stubEnv("OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL", home);
      const res = await post();
      expect(res.status).toBe(200);
      expect(calls).toEqual(["registry"]);
      const body = await res.json();
      expect(body.key).toEqual(KEY);
      expect(body.tenant.state).toBe("elsewhere");
      expect(body.tenant.reason).toContain("gateway");
    });
  }

  it("relays the Console's refusal of an unknown label", async () => {
    vi.stubEnv("OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL", "other-box");
    provisionOrg.mockResolvedValue(answers(404, { detail: "unknown deployment" }));
    expect((await post()).status).toBe(404);
  });
});

describe("a person with assigned customers", () => {
  it("🔴 reaches no tenant for a customer outside", async () => {
    readScope.mockImplementation(async (slug: string | null) =>
      slug === null
        ? answers(200, { scope: "assigned", customers: [], enforced: true })
        : { status: 404, body: '{"detail":"no organization"}' });
    expect((await post()).status).toBe(403);
    expect(new Set(calls)).toEqual(new Set(["session", "scope"]));
  });
});
