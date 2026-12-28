/**
 * The ORDER of the form routes is the contract (task 5900):
 *
 *   (0) an unconfigured tenant door stops the route before ANY upstream call;
 *   (1) the caller's rank is read before the tenant door, because that door
 *       trusts this console's token;
 *   (2) the gateway says what the form is, so its name is not the browser's
 *       and a repeat writes no row;
 *   (3) the Console writes who and why BEFORE the act;
 *   (4) the gateway closes the form;
 *   (5) the Console writes what came of it, and a lost answer is never a "no".
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
const readOperatorSession = vi.fn();
const readScope = vi.fn();
const recordFormTakedown = vi.fn();
const findTenantForm = vi.fn();
const readTenantForm = vi.fn();
const closeTenantForm = vi.fn();
const tenantDoorConfigured = vi.fn();
const gate = vi.fn();

vi.mock("@/lib/console", () => ({
  readOperatorSession: (...a: unknown[]) => (calls.push("session"), readOperatorSession(...a)),
  readScope: (...a: unknown[]) => (calls.push("scope"), readScope(...a)),
  recordFormTakedown: (...a: { step: string }[]) => (calls.push(`row:${a[0].step}`), recordFormTakedown(...a)),
  ConsoleUnconfigured: class ConsoleUnconfigured extends Error {},
}));
vi.mock("@/lib/tenantDoor", () => ({
  findTenantForm: (...a: unknown[]) => (calls.push("find"), findTenantForm(...a)),
  readTenantForm: (...a: unknown[]) => (calls.push("state"), readTenantForm(...a)),
  closeTenantForm: (...a: unknown[]) => (calls.push("close"), closeTenantForm(...a)),
  tenantDoorConfigured: () => tenantDoorConfigured(),
  TenantDoorUnconfigured: class TenantDoorUnconfigured extends Error {},
}));
vi.mock("@/lib/route", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/route")>();
  return { ...real, gate: () => gate() };
});

import { POST as close } from "./route";
import { POST as find } from "../find/route";
import { POST as state } from "../state/route";

const req = (body: unknown) =>
  new Request("http://operator.test/x", { method: "POST", body: JSON.stringify(body) });
const ok = (body: unknown) => ({ status: 200, body: JSON.stringify(body) });
const body = { org_slug: "dewin", form_id: "f-1", form: "A NAME OF THE BROWSER", reason: "a fake bank page" };
const row = (step: string) => ({ org_slug: "dewin", form_id: "f-1", form: "Launch", reason: "a fake bank page", step });
const as = (role: string) =>
  readOperatorSession.mockResolvedValue(ok({ method: "session", actor: "op@hathilabs.com", role }));
const form = (up: boolean) => ok({ slug: "dewin", form_id: "f-1", form: "Launch", status: up ? "live" : "closed", up });

const ALL = ok({ scope: "all", customers: [], enforced: true });

beforeEach(() => {
  calls.length = 0;
  vi.resetAllMocks();
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_test" });
  tenantDoorConfigured.mockReturnValue(true);
  as("admin");
  readScope.mockResolvedValue(ALL);
  findTenantForm.mockResolvedValue(ok({ slug: "dewin", organization: "Dewin", form_id: "f-1", form: "Launch", status: "live" }));
  readTenantForm.mockResolvedValue(form(true));
  closeTenantForm.mockResolvedValue(ok({ slug: "dewin", form_id: "f-1", already_closed: false }));
  recordFormTakedown.mockResolvedValue(ok({ slug: "dewin", recorded: true }));
});

describe("the close", () => {
  it("writes who and why, acts, and writes the end — with the person's session", async () => {
    const res = await close(req(body));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ form: "Launch", already_closed: false, recorded: true });
    expect(calls).toEqual(["session", "scope", "state", "row:asked", "close", "row:closed"]);
    expect(closeTenantForm).toHaveBeenCalledWith("dewin", "f-1", "a fake bank page", "op@hathilabs.com");
    for (const step of ["asked", "closed"]) expect(recordFormTakedown).toHaveBeenCalledWith(row(step), { authToken: "cc_sess_test" });
  });
  it("with no row of who and why, changes nothing", async () => {
    for (const fault of [
      () => recordFormTakedown.mockResolvedValue({ status: 500, body: "x" }),
      () => recordFormTakedown.mockRejectedValue(new Error("network")),
    ]) {
      fault();
      const res = await close(req(body));
      expect(res.status).toBe(502);
      expect((await res.json()).error).toContain("nothing was changed");
    }
    expect(calls).not.toContain("close");
  });
  it("a repeat of a form that is down writes no row and closes nothing", async () => {
    readTenantForm.mockResolvedValue(form(false));
    const res = await close(req(body));
    expect(await res.json()).toMatchObject({ already_closed: true });
    expect(calls).toEqual(["session", "scope", "state"]);
  });
  it("a form that another operator closed a moment ago gets no second end row", async () => {
    closeTenantForm.mockResolvedValue(ok({ already_closed: true }));
    expect(await (await close(req(body))).json()).toMatchObject({ already_closed: true });
    expect(calls).not.toContain("row:closed");
  });
  it("a lost end row is said, and the form is down", async () => {
    recordFormTakedown.mockResolvedValueOnce(ok({})).mockResolvedValueOnce({ status: 500, body: "x" });
    const res = await close(req(body));
    expect(res.status).toBe(200);
    expect(await res.json()).toMatchObject({ already_closed: false, recorded: false });
  });
  it("break-glass closes too, and the gateway reads that nobody is named", async () => {
    readOperatorSession.mockResolvedValue(ok({ method: "breakglass", actor: null, role: null }));
    expect((await close(req(body))).status).toBe(200);
    expect(closeTenantForm).toHaveBeenCalledWith("dewin", "f-1", "a fake bank page", "break-glass");
  });
});

describe("a lost answer of the gateway", () => {
  const faults: [string, () => void][] = [
    ["no answer", () => closeTenantForm.mockRejectedValue(new Error("reset"))],
    ["a 502", () => closeTenantForm.mockResolvedValue({ status: 502, body: "<html>" })],
  ];
  for (const [name, fault] of faults) {
    it(`${name}, and the form is down: it is closed`, async () => {
      fault();
      readTenantForm.mockResolvedValueOnce(form(true)).mockResolvedValueOnce(form(false));
      const res = await close(req(body));
      expect(res.status).toBe(200);
      expect(calls).toEqual(["session", "scope", "state", "row:asked", "close", "state", "row:closed"]);
    });
    it(`${name}, and the form is up: it says so`, async () => {
      fault();
      const res = await close(req(body));
      expect(res.status).toBe(502);
      expect((await res.json()).error).toContain("still up");
      expect(calls.at(-1)).toBe("row:not_closed");
    });
    it(`${name}, and no state: it says that nobody knows`, async () => {
      fault();
      readTenantForm.mockResolvedValueOnce(form(true)).mockRejectedValue(new Error("reset"));
      const res = await close(req(body));
      expect(res.status).toBe(502);
      const said = await res.json();
      expect(said.unconfirmed).toBe(true);
      expect(said.error).toContain("could not confirm");
      expect(said.error).not.toMatch(/not done/i);
      expect(calls.at(-1)).toBe("row:unconfirmed");
    });
  }
  it("a refusal is a no", async () => {
    closeTenantForm.mockResolvedValue({ status: 422, body: '{"detail":"Say why"}' });
    const res = await close(req(body));
    expect(res.status).toBe(422);
    expect((await res.json()).error).toContain("NOT closed");
    expect(calls.at(-1)).toBe("row:not_closed");
  });
});

describe("who and what", () => {
  it("needs an admin, and an editor reaches no door", async () => {
    for (const role of ["viewer", "editor", "nobody"]) {
      as(role);
      for (const r of [await close(req(body)), await find(req({ link: "x" })), await state(req(body))]) expect(r.status).toBe(403);
    }
    expect(calls.filter((c) => c !== "session")).toEqual([]);
  });
  it("with no door configured, or no sign-in, touches nothing", async () => {
    tenantDoorConfigured.mockReturnValue(false);
    for (const r of [await close(req(body)), await find(req({ link: "x" })), await state(req(body))]) expect(r.status).toBe(503);
    gate.mockResolvedValue({ ok: false, refusal: new Response("{}", { status: 401 }) });
    expect((await close(req(body))).status).toBe(401);
    expect(calls).toEqual([]);
  });
  it("with no reason closes nothing", async () => {
    expect((await close(req({ ...body, reason: " " }))).status).toBe(400);
    expect(calls).toEqual(["session"]);
  });
  it("a form that the company does not have is relayed, and no row is written", async () => {
    readTenantForm.mockResolvedValue({ status: 404, body: '{"detail":"no such form"}' });
    const res = await close(req(body));
    expect(res.status).toBe(404);
    expect((await res.json()).error).toContain("Nothing was changed");
    expect(calls).toEqual(["session", "scope", "state"]);
  });
});

describe("the find and the state", () => {
  it("relay what the gateway says, and change nothing", async () => {
    expect(await (await find(req({ link: "https://forms.metorite.com/f/x" }))).json()).toMatchObject({ slug: "dewin", form: "Launch" });
    expect(await (await state(req(body))).json()).toMatchObject({ up: true });
    expect(calls).toEqual(["session", "find", "scope", "session", "scope", "state"]);
    findTenantForm.mockResolvedValue({ status: 404, body: '{"detail":"No form is open at this link."}' });
    expect((await find(req({ link: "x" }))).status).toBe(404);
    expect((await find(req({}))).status).toBe(400);
    expect((await state(req({ org_slug: "x" }))).status).toBe(400);
  });
});

describe("a person with assigned customers", () => {
  const NO = { status: 404, body: '{"detail":"no organization \'dewin\'"}' };
  const outside = () => {
    const own = ok({ scope: "assigned", customers: [], enforced: true });
    readScope.mockImplementation(async (slug: string | null) => (slug === null ? own : NO));
  };
  it("🔴 reads and closes no form of another customer", async () => {
    outside();
    for (const r of [await state(req(body)), await close(req(body))]) expect(r.status).toBe(404);
    expect(calls.filter((c) => c !== "session" && c !== "scope")).toEqual([]);
  });
  it("🔴 reads the same words for the link of another customer as for no form", async () => {
    outside();
    const hidden = await find(req({ link: "https://x.test/f/abc123" }));
    expect(hidden.status).toBe(404);
    const words = await hidden.json();
    findTenantForm.mockResolvedValue({ status: 404, body: '{"detail":"No form is open at this link."}' });
    const none = await find(req({ link: "https://x.test/f/abc123" }));
    expect([none.status, await none.json()]).toEqual([404, words]);
  });
});
