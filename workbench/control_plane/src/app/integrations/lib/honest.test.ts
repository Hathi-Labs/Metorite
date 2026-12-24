// Task 4624: the rules that keep the Integrations console honest.
import { describe, expect, it } from "vitest";

import { addServerBlocked, autoPick, headerPairError, keysGate, replacedServer, writeFailureText } from "./honest";

describe("keysGate", () => {
  it("offers no write to a member who cannot manage", () => {
    expect(keysGate(true, false)).toEqual({ canWrite: false, showStatus: true });
  });
  it("shows no status to a member who cannot read the org rows", () => {
    expect(keysGate(false, false)).toEqual({ canWrite: false, showStatus: false });
  });
});

describe("autoPick", () => {
  const apis = [
    { service: "a", configured: true },
    { service: "b", configured: false },
  ];
  const base = { picked: false, selected: null, desktop: true, loading: false };
  it("opens the first tile that is not set up, on a desktop", () => {
    expect(autoPick(apis, base)).toBe("b");
  });
  it("never opens again after the first time, so the close button works", () => {
    expect(autoPick(apis, { ...base, picked: true })).toBeNull();
  });
  it("opens nothing on a phone, while loading, or over a selection", () => {
    expect(autoPick(apis, { ...base, desktop: false })).toBeNull();
    expect(autoPick(apis, { ...base, loading: true })).toBeNull();
    expect(autoPick(apis, { ...base, selected: "a" })).toBeNull();
    expect(autoPick([], base)).toBeNull();
  });
  it("opens a named tile at each width, over a selection, as the one pick (task 4575)", () => {
    expect(autoPick(apis, { ...base, named: "a" })).toBe("a");
    expect(autoPick(apis, { ...base, named: "a", desktop: false, selected: "b" })).toBe("a");
    expect(autoPick(apis, { ...base, named: "a", loading: true })).toBeNull();
  });
  it("treats a name that no tile has as no name", () => {
    expect(autoPick(apis, { ...base, named: "zzz" })).toBe("b");
    expect(autoPick(apis, { ...base, named: "zzz", picked: true })).toBeNull();
  });
});

describe("headerPairError", () => {
  it("refuses a value with no name, which the old form dropped in silence", () => {
    expect(headerPairError("", "Bearer abc")).toMatch(/name/);
  });
  it("refuses a name with no value", () => {
    expect(headerPairError("Authorization", " ")).toMatch(/value/);
  });
  it("accepts both and neither", () => {
    expect(headerPairError("Authorization", "Bearer abc")).toBeNull();
    expect(headerPairError("", "")).toBeNull();
  });
});

describe("replacedServer", () => {
  it("names the server that an add would replace", () => {
    expect(replacedServer(" brave ", ["brave"])).toBe("brave");
    expect(replacedServer("other", ["brave"])).toBeNull();
    expect(replacedServer("", [""])).toBeNull();
  });
});

describe("addServerBlocked", () => {
  const base = { headerName: "", headerValue: "", name: "brave", existing: [] as string[] | null, agreed: null };
  it("lets a new name through", () => {
    expect(addServerBlocked(base)).toBe(false);
  });
  it("holds a name that exists until the member agrees to that name", () => {
    expect(addServerBlocked({ ...base, existing: ["brave"] })).toBe(true);
    expect(addServerBlocked({ ...base, existing: ["brave"], agreed: "other" })).toBe(true);
    expect(addServerBlocked({ ...base, existing: ["brave"], agreed: "brave" })).toBe(false);
  });
  it("holds every add while the list is not read", () => {
    expect(addServerBlocked({ ...base, existing: null })).toBe(true);
  });
  it("holds a half header", () => {
    expect(addServerBlocked({ ...base, headerValue: "Bearer x" })).toBe(true);
  });
});

describe("writeFailureText", () => {
  it("keeps a 403 sentence that the gateway wrote for the member", () => {
    const detail = "These are platform settings of the deployment. An operator sets them on the box.";
    expect(writeFailureText(403, JSON.stringify({ detail }))).toBe(detail);
  });
  it("never shows the permission check of the gateway", () => {
    const detail = "Forbidden: missing permission(s) ['integrations:manage'].";
    expect(writeFailureText(403, JSON.stringify({ detail }))).toBe(
      "You do not have access to this. Sign in again if you just did.",
    );
  });
  it("never names a plugin id from a 404", () => {
    const out = writeFailureText(404, JSON.stringify({ detail: "Plugin 'e6d892b6-1' not found." }));
    expect(out).toBe("That is not here, or is not yours.");
  });
  it("replaces a validation list with one sentence", () => {
    const body = JSON.stringify({ detail: [{ msg: "Field required" }, { msg: "Field required" }] });
    expect(writeFailureText(422, body)).toBe("Some fields are missing or wrong. Check them and try again.");
  });
  it("never shows the raw gateway body on a refusal", () => {
    const body = JSON.stringify({ detail: "Forbidden: role 'employee' is not allowed. Required: ['agent']." });
    const out = writeFailureText(403, body);
    expect(out).toBe("You do not have access to this. Sign in again if you just did.");
  });
  it("never shows a database error", () => {
    const body = JSON.stringify({ detail: "DB error: new row violates row-level security policy" });
    expect(writeFailureText(500, body)).not.toMatch(/row-level|DB error/);
  });
  it("passes a sentence that the gateway wrote for the member", () => {
    expect(writeFailureText(422, JSON.stringify({ detail: "Give each field a value." }))).toBe(
      "Give each field a value.",
    );
  });
  it("replaces a bare machine code", () => {
    expect(writeFailureText(400, JSON.stringify({ detail: "bad_client" }))).toBe("Request failed (400).");
  });
});
