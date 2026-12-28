// Which staff screen a reader gets (OPC-ID-9c). Both switches are off at first.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/headers", () => ({ cookies: async () => ({ get: () => ({ value: "rig" }) }) }));
vi.mock("next/navigation", () => ({ redirect: vi.fn(), useRouter: () => ({}) }));
vi.mock("@/lib/session", () => ({ staffSession: async () => ({ configured: true, ok: true, authToken: "cc_sess_t" }) }));

import Staff from "../Staff";
import StaffRoles from "../StaffRoles";
import StaffPage from "./page";

const ROW = { id: "1", email: "a@x.test", role: "admin", status: "active", has_signed_in: true, live_sessions: 1 };
let list: [number, object];
let asked: string[];
beforeEach(() => {
  asked = [];
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared");
  vi.stubGlobal("fetch", async (url: string) => {
    const path = new URL(url).pathname;
    asked.push(path);
    if (path === "/operators") return new Response(JSON.stringify(list[1]), { status: list[0] });
    if (path === "/orgs")
      return new Response(JSON.stringify({ organizations: [
        { slug: "kite", name: "Kite", status: "active" }, { slug: "gone", name: "Gone", status: "deleted" },
      ] }));
    return new Response("{}", { status: 404 });
  });
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

type El = { type: unknown; props: Record<string, unknown> };
function elements(node: unknown): El[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  const el = node as El;
  return [el, ...Object.values(el.props).flatMap(elements)];
}
const page = async () => elements(await StaffPage());

describe("the staff page", () => {
  it.each([
    ["the switch is off", { operators: [ROW], super_admin: false, may_write: true, may_scope: false }],
    ["the Console is from before the role", { operators: [ROW] }],
  ])("🔴 keeps the screen of before when %s", async (_n, body) => {
    list = [200, body];
    const els = await page();
    expect(els.some((e) => e.type === Staff)).toBe(true);
    expect(els.some((e) => e.type === StaffRoles)).toBe(false);
    // Nobody reads the customers for it.
    expect(asked).not.toContain("/orgs");
  });
  it("gives the drawer when the role is on, with the customers that are not deleted", async () => {
    list = [200, { operators: [ROW], super_admin: true, may_write: true, may_scope: true }];
    const shown = (await page()).find((e) => e.type === StaffRoles)!;
    expect(shown.props.orgs).toEqual([{ slug: "kite", name: "Kite" }]);
  });
  it("reads no customers for a reader who may not give them", async () => {
    list = [200, { operators: [ROW], super_admin: true, may_write: false, may_scope: false }];
    expect((await page()).find((e) => e.type === StaffRoles)!.props.orgs).toBeNull();
    expect(asked).not.toContain("/orgs");
  });
  it("a refusal never says that an admin is no admin", async () => {
    list = [403, { detail: "Forbidden" }];
    expect((await page()).some((e) => e.props.children === "You may not see the staff list.")).toBe(true);
  });
});
