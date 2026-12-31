// The own passkeys, pressed (OPC-PK-2b, `operator_passkey_signin.md` §14.1).

import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
vi.mock("./modal", () => ({ useModal: () => ({ current: null }) }));

import { mount } from "@/lib/draw.testkit";
import MyPasskeys from "./MyPasskeys";

const ME = "a@example.com";
const LIST = "GET /api/operator/passkeys";
const one = { id: "p1", label: "Laptop", created_at: "2026-12-01T10:00:00Z", last_used_at: "2026-12-28T10:00:00Z" };
const two = { id: "p2", label: "Phone", created_at: "2026-12-02T10:00:00Z", last_used_at: null };
const REMOVE = "DELETE /api/operator/passkeys/p2";
const OLD = () => Response.json({ detail: "not accepted" }, { status: 401 });

let calls: string[];
let went: string[];
let answers: Record<string, () => Response>;
let listed: object[];
beforeEach(() => {
  calls = [];
  went = [];
  listed = [one, two];
  const bytes = new ArrayBuffer(1);
  const made = { id: "c", rawId: bytes, type: "public-key", response: { clientDataJSON: bytes, attestationObject: bytes, authenticatorData: bytes, signature: bytes } };
  answers = {
    [LIST]: () => Response.json({ passkeys: listed }),
    "GET /api/operator/session": () => Response.json({ method: "session", actor: ME, role: "admin" }),
    "POST /api/operator/signin/passkey/options": () => Response.json({ options: { challenge: "AQ" } }),
    "POST /api/operator/passkeys/register/options": () =>
      Response.json({ options: { challenge: "AQ", user: { id: "AQ", name: ME, displayName: ME }, pubKeyCredParams: [] } }),
  };
  vi.stubGlobal("document", { activeElement: null, body: {} });
  vi.stubGlobal("window", { PublicKeyCredential: function P() {}, location: { assign: (to: string) => void went.push(to) } });
  vi.stubGlobal("navigator", { credentials: { create: async () => made, get: async () => made } });
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const id = `${init?.method ?? "GET"} ${path}`;
    calls.push(id);
    return (answers[id] ?? (() => Response.json({ ok: true })))();
  });
});
afterEach(() => vi.unstubAllGlobals());

// A press can start four calls one after the other, so wait for the last.
const settle = () => new Promise((r) => setTimeout(r, 5));
const open = async () => {
  const s = mount(() => createElement(MyPasskeys, { email: ME, onClose: () => {} }));
  s.text();
  await settle();
  return { ...s, press: async (name: string | RegExp) => (await s.press(name), await settle()) };
};
const removes = () => calls.filter((c) => c === REMOVE).length;

describe("the own passkeys", () => {
  it("shows the label, the day it was added and the last use", async () => {
    const text = (await open()).text();
    for (const word of [ME, "Laptop", "1 Dec", "28 Dec", "Phone", "Not yet"]) expect(text).toContain(word);
  });

  it("🔴 the last passkey has no removal", async () => {
    listed = [one];
    const s = await open();
    expect(s.control(/^Remove Laptop/).props["aria-disabled"]).toBe(true);
    await s.press(/^Remove Laptop/);
    expect(s.text()).not.toContain("Remove passkey?");
  });

  it("removes one after a question, and reads the list again", async () => {
    const s = await open();
    await s.press("Remove Phone");
    expect(s.text()).toContain("Each device that signed in with it is signed out.");
    expect(s.text()).toContain("Phone, added 2 Dec");
    expect(removes()).toBe(0);
    listed = [one];
    await s.press("Remove");
    expect(removes()).toBe(1);
    expect(s.text()).not.toContain("Phone");
    expect(went).toEqual([]);
  });

  it("🔴 an old session is no sign-out: the passkey again, and then the removal", async () => {
    answers[REMOVE] = OLD;
    const s = await open();
    await s.press("Remove Phone");
    await s.press("Remove");
    expect(went).toEqual([]);
    expect(s.text()).toContain("Confirm that it is you. Then we remove Phone, added 2 Dec.");
    expect(calls).not.toContain("POST /api/operator/signin/passkey/verify");
    delete answers[REMOVE];
    listed = [one];
    await s.press("Use your passkey");
    expect(calls).toContain("POST /api/operator/signin/passkey/verify");
    expect(removes()).toBe(2);
    expect(s.text()).not.toContain("Confirm that it is you");
  });

  it("🔴 the passkey of a colleague at that question removes and adds nothing", async () => {
    answers[REMOVE] = OLD;
    const s = await open();
    await s.press("Remove Phone");
    await s.press("Remove");
    answers["GET /api/operator/session"] = () => Response.json({ method: "session", actor: "b@example.com", role: "admin" });
    await s.press("Use your passkey");
    expect(removes()).toBe(1);
    expect(went).toEqual(["/"]);
  });

  it("🔴 the list of another person never shows under this name", async () => {
    answers["GET /api/operator/session"] = () => Response.json({ method: "session", actor: "b@example.com", role: "admin" });
    const s = await open();
    expect(s.text()).not.toContain("Laptop");
    expect(went).toEqual(["/"]);
    // With no clear answer about the person, the page says so.
    answers["GET /api/operator/session"] = () => new Response("", { status: 502 });
    const t = (await open()).text();
    expect(t).not.toContain("Laptop");
    expect(t).toContain("No answer.");
  });

  it("🔴 another person who signs in after the list was read sees no \"removed\"", async () => {
    const s = await open();
    answers[REMOVE] = () => Response.json({ detail: "you have no such passkey" }, { status: 404 });
    answers["GET /api/operator/session"] = () => Response.json({ method: "session", actor: "b@example.com", role: "admin" });
    listed = [{ ...one, label: "Of B" }];
    await s.press("Remove Phone");
    await s.press("Remove");
    expect(s.text()).not.toContain("Of B");
    expect(went).toEqual(["/"]);
  });

  it("🔴 a list that fails after a confirmed removal says so", async () => {
    answers[REMOVE] = OLD;
    const s = await open();
    await s.press("Remove Phone");
    await s.press("Remove");
    delete answers[REMOVE];
    answers[LIST] = () => new Response("", { status: 502 });
    await s.press("Use your passkey");
    expect(removes()).toBe(2);
    expect(s.text()).toContain("answered 502");
  });

  it("a device with a passkey says what to do, and an act that works clears it", async () => {
    vi.stubGlobal("navigator", { credentials: { create: async () => { throw Object.assign(new Error("x"), { name: "InvalidStateError" }); } } });
    const s = await open();
    await s.press("Add a passkey");
    expect(s.text()).toContain("This device has your passkey already. Add one on another device.");
    await s.press("Remove Phone");
    await s.press("Remove");
    expect(s.text()).not.toContain("already");
  });

  it("an add with a lost answer reads the list again", async () => {
    answers["POST /api/operator/passkeys/register/verify"] = () => { throw new Error("dropped"); };
    listed = [one];
    const s = await open();
    listed = [one, two];
    await s.press("Add a passkey");
    expect(s.text()).toContain("Phone");
    expect(s.text()).toContain("No answer from the server.");
  });

  it("a session that ended goes to the sign-in", async () => {
    answers[REMOVE] = () => Response.json({ detail: "Unauthorized" }, { status: 401 });
    const s = await open();
    await s.press("Remove Phone");
    await s.press("Remove");
    expect(went).toEqual(["/login"]);
  });

  it("adds one, and reads the list again", async () => {
    const s = await open();
    await s.press("Add a passkey");
    expect(calls).toContain("POST /api/operator/passkeys/register/verify");
    expect(calls.filter((c) => c === LIST)).toHaveLength(2);
  });

  it("🔴 adds none when the browser holds the session of another person", async () => {
    answers["POST /api/operator/passkeys/register/options"] = () =>
      Response.json({ options: { challenge: "AQ", user: { id: "AQ", name: "b@example.com", displayName: "b" }, pubKeyCredParams: [] } });
    const s = await open();
    await s.press("Add a passkey");
    expect(calls).not.toContain("POST /api/operator/passkeys/register/verify");
    expect(went).toEqual(["/"]);
  });

  it("an old session asks for the passkey before an add too, and the limit says itself", async () => {
    answers["POST /api/operator/passkeys/register/options"] = () => Response.json({ kind: "again", error: "E" }, { status: 401 });
    const s = await open();
    await s.press("Add a passkey");
    expect(s.text()).toContain("Then you add the new passkey.");
    answers["POST /api/operator/passkeys/register/options"] = () => Response.json({ kind: "try", error: "You have 5 passkeys, and that is the limit." }, { status: 409 });
    await s.press("Use your passkey");
    expect(s.text()).toContain("that is the limit");
  });

  it("🔴 a failed or half list never reads as no passkey", async () => {
    for (const bad of [() => new Response("", { status: 502 }), () => Response.json({ passkeys: [{ id: "p1" }] })]) {
      answers[LIST] = bad;
      const text = (await open()).text();
      expect(text).toMatch(/answered 502|not readable/);
      expect(text).not.toContain("No passkey yet");
    }
  });
});
