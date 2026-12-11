/** The rules of taking one public form down (task 5900). */
import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";

import {
  answerLost,
  closeBlocked,
  closeSays,
  mayCloseForm,
  parseBody,
  readCloseRequest,
  readFound,
  readLink,
  readState,
  readTarget,
  REASON_MAX,
  UNCONFIRMED,
} from "./formClose";

const good = { org_slug: " dewin ", form_id: "f-1", form: "Launch", reason: " a fake   bank page " };

describe("the body of a close", () => {
  it("is read, with the reason on one line", () => {
    expect(readCloseRequest(good)).toEqual({
      ok: true,
      // No name of the form: the gateway gives it, and not the browser.
      req: { slug: "dewin", formId: "f-1", reason: "a fake bank page" },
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
  it("is an admin, or the break-glass token", () => {
    const who = (role: string | null) => ({ method: "session" as const, actor: "a@b.test", role });
    expect(mayCloseForm(who("admin"))).toBeNull();
    expect(mayCloseForm({ method: "breakglass", actor: null, role: null })).toBeNull();
    for (const role of ["viewer", "editor", null, "owner", "constructor"]) expect(mayCloseForm(who(role))).toContain("admin");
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
  it("reads the state, and never guesses it", () => {
    expect(readState({ form: "Launch", status: "live", up: true, token: "x" })).toEqual({ form: "Launch", status: "live", up: true });
    for (const bad of [null, "x", {}, { up: "yes" }, { status: "closed" }]) expect(readState(bad)).toBeNull();
    expect(readTarget({ org_slug: " a ", form_id: "f" })).toEqual({ slug: "a", formId: "f" });
    for (const bad of [null, {}, { org_slug: "a" }, { form_id: "f" }]) expect(readTarget(bad)).toBeNull();
  });
  it("keeps the button off until a reason stands there", () => {
    expect(closeBlocked(" a ")).not.toBeNull();
    expect(closeBlocked("phishing")).toBeNull();
  });
});

describe("what the page says after a close", () => {
  const found = { slug: "dewin", organization: "Dewin", form_id: "f-1", form: "Launch", status: "live" };
  const down = { form: "Launch", status: "closed", up: false };
  const says = (status: number | null, body: unknown, state: typeof down | null = null) => closeSays(found, { status, body }, state);

  it("says that it is down, and when it was down already", () => {
    expect(says(200, { already_closed: false, recorded: true })).toEqual({ ok: true, text: "“Launch” of Dewin is down." });
    expect(says(200, { already_closed: true }).text).toContain("was down already");
    expect(says(200, { already_closed: false, recorded: false }).text).toContain("is down. The Console did not record");
  });
  it("never says Not done of a lost answer: it says what the form is now", () => {
    for (const [status, body] of [[null, "no answer"], [502, { error: UNCONFIRMED, unconfirmed: true }], [504, "<html>"], [500, {}]] as const) {
      expect(answerLost({ status, body })).toBe(true);
      expect(says(status, body, down)).toEqual({ ok: true, text: "“Launch” of Dewin is down." });
      expect(says(status, body, { ...down, up: true })).toEqual({ ok: false, text: "“Launch” of Dewin is still up. Close it again." });
      expect(says(status, body, null)).toEqual({ ok: false, text: UNCONFIRMED });
    }
  });
  it("says Not done with the reason when that is known", () => {
    for (const [status, error] of [[403, "closing a form needs the admin role"], [502, "still up"], [404, "no such form"]] as const) {
      expect(answerLost({ status, body: { error } })).toBe(false);
      expect(says(status, { error }, down)).toEqual({ ok: false, text: `Not done: ${error}` });
    }
  });
});

describe("the page (review of 2026-12-11)", () => {
  const src = readFileSync(new URL("../app/forms/CloseForm.tsx", import.meta.url), "utf-8");
  it("drops the form and the reason when the link changes", () => {
    const body = src.slice(src.indexOf("function changeLink"), src.indexOf("async function find"));
    for (const call of ["setFound(null)", 'setReason("")', "setResult(null)", "newest.current = next"]) expect(body).toContain(call);
    expect(src).toContain("onChange={(e) => changeLink(e.target.value)}");
    expect(src.match(/setLink\(/g)?.length).toBe(1);
  });
  it("shows nothing of a find that is not the newest, and closes by the found form", () => {
    expect(src).toContain("if (newest.current !== asked) return;");
    expect(src).toContain("{ org_slug: found.slug, form_id: found.form_id }");
  });
});
