import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { scopeRefusal } from "./scopeGate";

let answers: [number, unknown][];
let asked: string[];
beforeEach(() => {
  asked = [];
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared");
  vi.stubGlobal("fetch", async (url: string) => {
    asked.push(url.replace("http://console.test", ""));
    const [status, body] = answers.shift() as [number, unknown];
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
  });
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
const own = (scope: string, enforced: boolean): [number, unknown] => [200, { scope, customers: [], enforced }];
const NO: [number, unknown] = [404, { detail: "no organization 'kite'" }];
const go = (slug: string | null, ...a: [number, unknown][]) => ((answers = a), scopeRefusal(slug, { authToken: "cc_sess_t" }));

describe("the scope before the tenant door", () => {
  it("a person with all customers passes with one read, for any customer", async () => {
    expect(await go("kite", own("all", true))).toBeNull();
    expect(await go(null, own("all", true))).toBeNull();
    expect(asked).toEqual(["/orgs/scope", "/orgs/scope"]);
  });
  it("🔴 an assigned person gets the 404 of the Console, word for word", async () => {
    const res = (await go("ki te", own("assigned", true), NO))!;
    expect([res.status, await res.json()]).toEqual(NO);
    expect(asked[1]).toBe("/orgs/scope?org_slug=ki%20te");
  });
  it("an own customer passes", async () => {
    expect(await go("kite", own("assigned", true), own("assigned", true))).toBeNull();
  });
  it("an assigned person makes no customer", async () => {
    expect((await go(null, own("assigned", true)))!.status).toBe(403);
    expect(asked).toHaveLength(1);
  });
  it("while the scope binds nobody, each act passes as before", async () => {
    expect(await go("kite", own("assigned", false), NO)).toBeNull();
    expect(await go(null, own("assigned", false))).toBeNull();
  });
  it("🔴 with no clear answer nothing passes", async () => {
    for (const bad of ["<html>", "null", {}, { scope: "all" }, { scope: "some", enforced: true }]) {
      expect((await go("kite", [200, bad]))!.status).toBe(502);
    }
    expect((await go("kite", [401, { detail: "x" }]))!.status).toBe(401);
    expect((await go("kite", own("assigned", true), [500, "x"]))!.status).toBe(500);
  });
});
