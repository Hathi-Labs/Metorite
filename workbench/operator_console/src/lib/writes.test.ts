// 🔴 No act may be lost in the redesign (operator_console_redesign.md §5, §7).
//
// Each write of the BFF must have a caller that a person can REACH: a file on
// the import graph of a page. A component that nothing mounts does not count.
// That is how an act is lost: the route stays, the tests stay, the button goes.

import { describe, expect, it } from "vitest";

import { code, files, reachable, rel } from "./walk.testkit";

const VERBS = ["POST", "PUT", "PATCH", "DELETE"] as const;

/** A write with no screen, and the reason. An entry that gains a caller, or
 *  whose route is gone, fails: the list only shrinks. */
const NO_SCREEN: Record<string, string> = {
  "POST /api/operator/catalog/rates": "Had no caller before the redesign. The tier price replaced the model rate.",
};

const routes = files("app/api/operator", /route\.ts$/).flatMap((f) => {
  const path = "/" + rel(f).replace(/^app\//, "").replace(/\/route\.ts$/, "");
  return VERBS.filter((v) => new RegExp(`export\\s+(async\\s+function|const)\\s+${v}\\b`).test(code(f))).map(
    (v) => ({ id: `${v} ${path}`, verb: v, path }),
  );
});

const reads = new Set(
  files("app/api/operator", /route\.ts$/)
    .filter((f) => /export\s+(async\s+function|const)\s+GET\b/.test(code(f)))
    .map((f) => "/" + rel(f).replace(/^app\//, "").replace(/\/route\.ts$/, "")),
);

const screens = [...reachable()].filter((f) => !rel(f).startsWith("app/api/")).map((f) => ({ f, src: code(f) }));

function callers(verb: string, path: string): string[] {
  const literal = path.replace(/[.*+?^${}()|\\]/g, "\\$&").replace(/\[[^\]]+\]/g, "\\$\\{[^}]+\\}");
  const calls = new RegExp(`["'\`]${literal}["'\`?]`);
  // A route that only writes needs its path and nothing more. When it also
  // reads, or has two writes, the same file must name the verb.
  const mixed = routes.filter((r) => r.path === path).length > 1 || reads.has(path);
  const says = (src: string) =>
    !mixed || src.includes(`"${verb}"`) || (verb === "POST" && /\bpost\(/.test(src));
  return screens.filter((s) => calls.test(s.src) && says(s.src)).map((s) => rel(s.f));
}

describe("every write of the BFF has a screen", () => {
  it("finds the routes and the screens at all, so an empty sweep cannot pass", () => {
    expect(routes.length).toBeGreaterThanOrEqual(30);
    expect(screens.length).toBeGreaterThanOrEqual(40);
    expect(screens.some((s) => s.f.endsWith(".testkit.ts"))).toBe(false);
  });

  it.each(routes.map((r) => [r.id, r] as const))("%s", (id, r) => {
    const found = callers(r.verb, r.path);
    if (id in NO_SCREEN) expect(found, `${id} has a caller now: take it off NO_SCREEN`).toEqual([]);
    else expect(found, `${id} has no screen that a person can reach`).not.toEqual([]);
  });

  it("NO_SCREEN names only routes that exist", () => {
    for (const id of Object.keys(NO_SCREEN)) expect(routes.map((r) => r.id)).toContain(id);
  });
});
