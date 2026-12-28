// 🔴 The gateway door trusts this console's token and knows no scope. So each
// route that uses it asks the Console first which customers the person may see
// (OPC-ID-9c, `operator_signin_and_record.md` §11.4). This is the fence.

import { describe, expect, it } from "vitest";

import { code, files, rel } from "./walk.testkit";

/** A route that asks in another way: the first Console call that judges the
 *  customer. Each one must come before the door. */
const OTHER: Record<string, string> = {
  // The list is not for a person with assigned customers.
  "app/api/operator/purge/route.ts": "listOrganizations(",
  "app/api/operator/members/remove/route.ts": "billingSummary(",
  "app/api/operator/seats/route.ts": "assignSeat(",
};
/** ⚠️ Only the tenant knows whose link it is. The route reads it, and asks
 *  before it answers. `forms/close/route.test.ts` tests that. */
const AFTER = "app/api/operator/forms/find/route.ts";

const door = [...code(files("lib", /tenantDoor\.ts$/)[0]).matchAll(/export (?:async )?(?:function|const) (\w+)/g)]
  .map((m) => m[1])
  .filter((n) => n !== "tenantDoorConfigured");
const routes = files("app/api", /route\.ts$/).filter((f) => code(f).includes("@/lib/tenantDoor"));
/** The handlers of a route, and each call that reaches the door: a function of
 *  the door, or a helper above the handlers that calls one. */
function handlers(src: string) {
  const start = src.search(/export async function (GET|POST|PUT|PATCH|DELETE)\b/);
  const helpers = src
    .slice(0, start)
    .split(/^(?=(?:async )?function |const )/m)
    .filter((part) => door.some((n) => part.includes(`${n}(`)))
    .map((part) => /^(?:async )?(?:function|const) (\w+)/.exec(part)?.[1])
    .filter((n) => n !== undefined);
  return { body: src.slice(start), calls: [...door, ...helpers] };
}
/** The place of the first call of one of *names*. */
const at = (src: string, names: string[]) =>
  Math.min(...names.map((n) => src.search(new RegExp(`\\b${n}\\(`))).filter((i) => i >= 0), Infinity);

describe("a route that reaches the tenant asks for the scope first", () => {
  it("finds the routes and the calls of the door", () => {
    expect(door).toContain("renameTenantOrg");
    expect(routes.map(rel)).toEqual(expect.arrayContaining([AFTER, ...Object.keys(OTHER)]));
    expect(routes.length).toBeGreaterThanOrEqual(9);
  });

  it.each(routes.filter((f) => rel(f) !== AFTER).map((f) => [rel(f), f] as const))("%s", (name, f) => {
    const { body, calls } = handlers(code(f));
    const first = at(body, calls);
    expect(first, "it reaches no door").toBeLessThan(Infinity);
    const asks = body.indexOf(`await ${OTHER[name] ?? "scopeRefusal("}`);
    expect(asks, "it never asks").toBeGreaterThan(-1);
    expect(asks).toBeLessThan(first);
  });

  it("the lookup of a link asks before it answers", () => {
    const src = code(files("app/api/operator/forms/find", /route\.ts$/)[0]);
    expect(src.indexOf("await scopeRefusal(")).toBeGreaterThan(-1);
    expect(src.indexOf("await scopeRefusal(")).toBeLessThan(src.lastIndexOf("relay(found)"));
  });
});
