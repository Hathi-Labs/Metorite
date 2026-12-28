// 🔴 The gateway door trusts this console's token and knows no scope. So each
// handler that uses it asks the Console first which customers the person may
// see (OPC-ID-9c, `operator_signin_and_record.md` §11.4). This is the fence.

import ts from "typescript";
import { describe, expect, it } from "vitest";

import { code, files, rel } from "./walk.testkit";

/** A route that asks in another way: the Console call that judges the customer,
 *  as it stands in the source. It must come before the door. */
const OTHER: Record<string, string> = {
  // The list holds no customer outside, or it is not for this person at all.
  "app/api/operator/purge/route.ts": "const list = await listOrganizations(",
  "app/api/operator/members/remove/route.ts": "summary = await billingSummary(",
  "app/api/operator/seats/route.ts": "const seated = await assignSeat(",
};
/** ⚠️ Only the tenant knows whose link it is. The route reads it, and asks
 *  before it answers. `forms/close/route.test.ts` tests that. */
const AFTER = "app/api/operator/forms/find/route.ts";
/** For all customers: no slug exists yet. */
const NO_SLUG = ["app/api/operator/provision/route.ts"];

const VERB = /^(GET|POST|PUT|PATCH|DELETE)$/;
const door = [...code(files("lib", /tenantDoor\.ts$/)[0]).matchAll(/export (?:async )?(?:function|const) (\w+)/g)]
  .map((m) => m[1])
  .filter((n) => n !== "tenantDoorConfigured");

/** The answer of the scope is read, and it stops the handler. ⚠️ No rule here
 *  compares the slug of the question with the slug of the door call. The route
 *  tests and the reviewer do that. */
const ASKS = /const (\w+) = await scopeRefusal\((\w[\w.]*|typeof slug === "string" \? slug : ""), [\w.]+\);\s*if \(\1 !== null\) return\b/;

/** Where a handler asks, or -1. Only as a step of its body or of its outer `try`:
 *  a question inside an `if` does not run each time. */
function asksAt(body: string): number {
  const sf = ts.createSourceFile("body.ts", body, ts.ScriptTarget.Latest, true);
  const block = sf.statements[0];
  if (!block || !ts.isBlock(block)) return -1;
  const steps = [block.statements, ...block.statements.filter(ts.isTryStatement).map((t) => t.tryBlock.statements)];
  for (const list of steps)
    for (let i = 0; i + 1 < list.length; i++) {
      const start = list[i].getStart(sf);
      if (body.slice(start, list[i + 1].end).search(ASKS) === 0) return start;
    }
  return -1;
}

/** What is wrong with one route file. An empty list is a good route. */
function faults(src: string, name = ""): string[] {
  // A second name would hide the call or the handler from the rules below.
  if (/import \{[^}]*\bas\b[^}]*\} from "[^"]*\/tenantDoor"/.test(src)) return ["the door has a second name"];
  if (/export\s*\{/.test(src)) return ["a handler has a second name"];
  const sf = ts.createSourceFile("route.ts", src, ts.ScriptTarget.Latest, true);
  const parts = sf.statements.flatMap((st): { name: string; text: string }[] => {
    if (ts.isFunctionDeclaration(st)) return [{ name: st.name?.text ?? "", text: st.body?.getText(sf) ?? "" }];
    if (ts.isVariableStatement(st))
      return st.declarationList.declarations.map((d) => ({ name: d.name.getText(sf), text: d.initializer?.getText(sf) ?? "" }));
    return [];
  });
  // A helper anywhere in the file that reaches the door counts as the door.
  const reach = new Set(door);
  const at = (text: string) => Math.min(Infinity, ...[...reach].map((n) => text.search(new RegExp(`(?<![.\\w"])${n}\\b(?!["\\w]|: )`))).filter((i) => i >= 0));
  for (let size = -1; size !== reach.size; ) {
    size = reach.size;
    for (const p of parts) if (!VERB.test(p.name) && at(p.text) < Infinity) reach.add(p.name);
  }
  const handlers = parts.filter((p) => VERB.test(p.name) && at(p.text) < Infinity);
  if (handlers.length === 0) return ["no handler reaches the door"];
  return handlers.flatMap((p) => {
      const found = OTHER[name] ? p.text.indexOf(OTHER[name]) : asksAt(p.text);
      if (found < 0) return [`${p.name} never asks`];
      if (name !== AFTER && found > at(p.text)) return [`${p.name} asks after the door`];
      if (/scopeRefusal\(null,/.test(p.text) && !NO_SLUG.includes(name)) return [`${p.name} asks for no customer`];
      return [];
    });
}

const importers = files(".", /\.tsx?$/).filter((f) => /from "[^"]*\/tenantDoor"/.test(code(f)));
const routes = importers.filter((f) => /\/route\.ts$/.test(rel(f)));

describe("a route that reaches the tenant asks for the scope first", () => {
  it("finds the calls of the door, and only a route reaches it", () => {
    expect(door).toContain("renameTenantOrg");
    expect(routes.map(rel)).toEqual(expect.arrayContaining([AFTER, ...NO_SLUG, ...Object.keys(OTHER)]));
    expect(routes.length).toBeGreaterThanOrEqual(9);
    // A wrapper in `lib` would hide the door from this file.
    const uses = (f: string) => door.some((n) => new RegExp(`\\b${n}\\b`).test(code(f)));
    expect(importers.filter((f) => !routes.includes(f) && uses(f)).map(rel)).toEqual([]);
  });

  it.each(routes.map((f) => [rel(f), f] as const))("%s", (name, f) => {
    expect(faults(code(f), name)).toEqual([]);
  });

  it("the lookup of a link asks before it answers", () => {
    const src = code(files("app/api/operator/forms/find", /route\.ts$/)[0]);
    expect(src.search(ASKS)).toBeGreaterThan(-1);
    expect(src.search(ASKS)).toBeLessThan(src.lastIndexOf("relay(found)"));
  });
});

describe("the fence sees a route that leaks", () => {
  const ASK = "const outside = await scopeRefusal(slug, d);\n if (outside !== null) return outside;";
  const post = (body: string) => `export async function POST() { ${body} }`;
  it.each<[string, string, string[]]>([
    ["a good route", post(`${ASK} await renameTenantOrg(slug);`), []],
    ["no question", post("await renameTenantOrg(slug);"), ["POST never asks"]],
    ["the question comes late", post(`await renameTenantOrg(slug); ${ASK}`), ["POST asks after the door"]],
    ["the answer is thrown away", post("await scopeRefusal(slug, d); await renameTenantOrg(slug);"), ["POST never asks"]],
    ["only the other handler asks", `export async function GET() { ${ASK} } ${post("await renameTenantOrg(slug);")}`, ["POST never asks"]],
    ["a helper below the handler", `${post(`await go(slug); ${ASK}`)} async function go(s) { await renameTenantOrg(s); }`, ["POST asks after the door"]],
    ["a question that does not always run", post(`if (x) { ${ASK} } await renameTenantOrg(slug);`), ["POST never asks"]],
    ["a handler by another name", "async function go() { await renameTenantOrg(slug); } export const POST = go;", ["POST never asks"]],
    ["an export by another name", "async function go() { await renameTenantOrg(slug); } export { go as POST };", ["a handler has a second name"]],
    ["the door by another name", `import { renameTenantOrg as go } from "@/lib/tenantDoor"; ${post("await go(slug);")}`, ["the door has a second name"]],
    ["a question about no customer", post(`${ASK.replace("(slug", "(null")} await renameTenantOrg(slug);`), ["POST asks for no customer"]],
  ])("%s", (_n, src, want) => expect(faults(src)).toEqual(want));
});
