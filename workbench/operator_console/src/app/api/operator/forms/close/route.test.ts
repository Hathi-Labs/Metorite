/**
 * The ORDER of the two form routes is the contract (task 5900):
 *
 *   (0) an unconfigured tenant door stops the route before ANY upstream call;
 *   (1) the caller's rank is read before the tenant act, because the gateway
 *       door trusts this console's token;
 *   (2) the gateway closes the form first, because the page is public;
 *   (3) the Console writes who and why, only after the form is closed.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
const readOperatorSession = vi.fn();
const recordFormClosed = vi.fn();
const findTenantForm = vi.fn();
const closeTenantForm = vi.fn();
const tenantDoorConfigured = vi.fn();
const gate = vi.fn();

vi.mock("@/lib/console", () => ({
  readOperatorSession: (...a: unknown[]) => (calls.push("session"), readOperatorSession(...a)),
  recordFormClosed: (...a: unknown[]) => (calls.push("record"), recordFormClosed(...a)),
  ConsoleUnconfigured: class ConsoleUnconfigured extends Error {},
}));
vi.mock("@/lib/tenantDoor", () => ({
  findTenantForm: (...a: unknown[]) => (calls.push("find"), findTenantForm(...a)),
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

const req = (body: unknown) =>
  new Request("http://operator.test/x", { method: "POST", body: JSON.stringify(body) });
const ok = (body: unknown) => ({ status: 200, body: JSON.stringify(body) });
const body = { org_slug: "dewin", form_id: "f-1", form: "Launch", reason: "a fake bank page" };
const as = (role: string) =>
  readOperatorSession.mockResolvedValue(ok({ method: "session", actor: "op@hathilabs.com", role }));

beforeEach(() => {
  calls.length = 0;
  vi.clearAllMocks();
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_test" });
  tenantDoorConfigured.mockReturnValue(true);
  as("editor");
  findTenantForm.mockResolvedValue(ok({ slug: "dewin", organization: "Dewin", form_id: "f-1", form: "Launch", status: "live" }));
  closeTenantForm.mockResolvedValue(ok({ slug: "dewin", form_id: "f-1", already_closed: false }));
  recordFormClosed.mockResolvedValue(ok({ slug: "dewin", recorded: true }));
});

describe("the close", () => {
  it("rank, then the gateway, then the record — once each, with the person's session", async () => {
    const res = await close(req(body));
    expect(res.status).toBe(200);
    expect(calls).toEqual(["session", "close", "record"]);
    expect(closeTenantForm).toHaveBeenCalledWith("dewin", "f-1", "a fake bank page");
    expect(recordFormClosed).toHaveBeenCalledWith(body, { authToken: "cc_sess_test" });
  });
  it("needs an editor, and a viewer reaches no door", async () => {
    for (const role of ["viewer", "nobody"]) {
      as(role);
      expect((await close(req(body))).status).toBe(403);
      expect((await find(req({ link: "x" }))).status).toBe(403);
    }
    expect(calls.filter((c) => c !== "session")).toEqual([]);
  });
  it("with no door configured, or no sign-in, touches nothing", async () => {
    tenantDoorConfigured.mockReturnValue(false);
    expect((await close(req(body))).status).toBe(503);
    expect((await find(req({ link: "x" }))).status).toBe(503);
    gate.mockResolvedValue({ ok: false, refusal: new Response("{}", { status: 401 }) });
    expect((await close(req(body))).status).toBe(401);
    expect(calls).toEqual([]);
  });
  it("with no reason closes nothing", async () => {
    expect((await close(req({ ...body, reason: " " }))).status).toBe(400);
    expect(calls).toEqual(["session"]);
  });
  it("a refusal of the gateway says that the form is not closed, and writes no record", async () => {
    closeTenantForm.mockResolvedValue({ status: 404, body: '{"detail":"no such form"}' });
    const res = await close(req(body));
    expect(res.status).toBe(404);
    expect((await res.json()).error).toContain("NOT closed");
    expect(calls).not.toContain("record");
  });
  it("a Console that did not record it is a 502 that says to repeat", async () => {
    for (const fault of [
      () => recordFormClosed.mockResolvedValue({ status: 500, body: "x" }),
      () => recordFormClosed.mockRejectedValue(new Error("network")),
    ]) {
      fault();
      const res = await close(req(body));
      expect(res.status).toBe(502);
      const said = await res.json();
      expect(said.error).toContain("the form is closed");
      expect(said.retry).toBe(true);
    }
  });
});

describe("the find", () => {
  it("relays what the gateway says, and changes nothing", async () => {
    const res = await find(req({ link: "https://forms.metorite.com/f/x" }));
    expect(await res.json()).toMatchObject({ slug: "dewin", form: "Launch" });
    expect(calls).toEqual(["session", "find"]);
    findTenantForm.mockResolvedValue({ status: 404, body: '{"detail":"No form is open at this link."}' });
    expect((await find(req({ link: "x" }))).status).toBe(404);
    expect((await find(req({}))).status).toBe(400);
  });
});
