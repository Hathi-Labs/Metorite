/** The rules of taking one public form down (task 5900). */
import { describe, expect, it } from "vitest";

import {
  closeBlocked,
  mayCloseForm,
  parseBody,
  readCloseRequest,
  readFound,
  readLink,
  REASON_MAX,
  recordFailure,
} from "./formClose";

const good = { org_slug: " dewin ", form_id: "f-1", form: "Launch", reason: " a fake   bank page " };

describe("the body of a close", () => {
  it("is read, with the reason on one line", () => {
    expect(readCloseRequest(good)).toEqual({
      ok: true,
      req: { slug: "dewin", formId: "f-1", form: "Launch", reason: "a fake bank page" },
    });
  });
  it("needs a company, a form and a reason", () => {
    for (const bad of [
      null, "x", [], {}, { ...good, org_slug: "" }, { ...good, form_id: 3 }, { ...good, reason: "" },
      { ...good, reason: "ab" }, { ...good, reason: "   " }, { ...good, reason: "x".repeat(REASON_MAX + 1) },
    ]) expect(readCloseRequest(bad).ok, JSON.stringify(bad)).toBe(false);
  });
});

describe("who may close a form", () => {
  it("is an editor, an admin, or the break-glass token", () => {
    const who = (role: string | null) => ({ method: "session" as const, actor: "a@b.test", role });
    expect(mayCloseForm(who("editor"))).toBeNull();
    expect(mayCloseForm(who("admin"))).toBeNull();
    expect(mayCloseForm({ method: "breakglass", actor: null, role: null })).toBeNull();
    for (const role of ["viewer", null, "owner", "constructor"]) expect(mayCloseForm(who(role))).toContain("editor");
  });
});

describe("the answers", () => {
  it("reads the form that the gateway found, or nothing", () => {
    const found = { slug: "dewin", organization: "Dewin", form_id: "f-1", form: "Launch", status: "live" };
    expect(readFound({ ...found, token: "secret" })).toEqual(found);
    for (const bad of [null, "x", {}, { slug: "dewin" }, { form_id: "f" }]) expect(readFound(bad)).toBeNull();
    expect(parseBody("{\"a\":1}")).toEqual({ a: 1 });
    expect(parseBody("<html>")).toBe("<html>");
  });
  it("reads a link", () => {
    expect(readLink({ link: " x " })).toBe("x");
    for (const bad of [null, {}, { link: "" }, { link: 3 }]) expect(readLink(bad)).toBeNull();
  });
  it("says that the form is closed when only the record failed", () => {
    for (const s of [null, 403, 500]) {
      expect(recordFailure(s)).toContain("the form is closed");
      expect(recordFailure(s)).toContain("A repeat is safe");
    }
  });
  it("keeps the button off until a reason stands there", () => {
    expect(closeBlocked(" a ")).not.toBeNull();
    expect(closeBlocked("phishing")).toBeNull();
  });
});
