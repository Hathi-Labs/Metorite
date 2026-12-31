// What the staff page reads about the reader, and what it shows (OPC-PK-2b-ii).

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/headers", () => ({ cookies: async () => ({ get: () => ({ value: "rig" }) }) }));
vi.mock("next/navigation", () => ({ redirect: vi.fn(), useRouter: () => ({}) }));
vi.mock("@/lib/session", () => ({ staffSession: async () => ({ configured: true, ok: true, authToken: "cc_sess_t" }) }));

import { GET as myPasskeys } from "@/app/api/operator/passkeys/route";
import type { StaffRow } from "@/lib/staffList";
import Staff from "../Staff";
import StaffPage from "./page";

const ROW = { id: "1", email: "Asha@x.test", role: "admin", status: "active", has_signed_in: true, live_sessions: 1 };
const KEYED = [{ ...ROW, passkeys: 1, setup_open_until: null }, { ...ROW, id: "2", email: "b@x.test", passkeys: 0, setup_open_until: null }];
let rows: object[];
let who: () => Response;
let asked: [string, string | null][];
beforeEach(() => {
  asked = [];
  rows = KEYED;
  who = () => Response.json({ method: "session", actor: "asha@X.test", role: "admin" });
  vi.stubEnv("CUSTOMER_CONSOLE_URL", "http://console.test");
  vi.stubEnv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "shared");
  vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "on");
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    asked.push([path, new Headers(init.headers).get("authorization")]);
    if (path === "/operators") return Response.json({ operators: rows });
    return path === "/operators/session" ? who() : new Response("{}", { status: 404 });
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
const shown = async () =>
  elements(await StaffPage()).find((e) => e.type === Staff)!.props as { rows: StaffRow[]; me: string | null };
const reads = () => asked.filter(([p]) => p === "/operators/session");

describe("the staff page with passkeys", () => {
  it("🔴 finds the own row, in each letter case, by the session of the reader", async () => {
    expect((await shown()).me).toBe("1");
    expect(reads()).toEqual([["/operators/session", "Bearer cc_sess_t"]]);
  });

  it("the shared key and a failed read name nobody, and the list still shows", async () => {
    for (const answer of [
      () => Response.json({ method: "breakglass" }),
      () => new Response("{}", { status: 500 }),
      () => new Response("no JSON"),
      () => { throw new Error("no answer"); },
    ]) {
      who = answer;
      const got = await shown();
      expect(got.me).toBeNull();
      expect(got.rows).toHaveLength(2);
    }
  });

  it("🔴 with the Console off, it is the page of before and it reads nothing more", async () => {
    rows = [ROW];
    expect(await shown()).toMatchObject({ rows: [ROW], me: null });
    expect(reads()).toEqual([]);
  });

  it("🔴 with this app off, no passkey shows, whatever the Console says", async () => {
    for (const word of ["", "off", "yes"]) {
      vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", word);
      const got = await shown();
      expect(got.rows[0]).toEqual(ROW);
      expect(got.me).toBeNull();
    }
    expect(reads()).toEqual([]);
  });

  it("the list of the own passkeys does not exist with the setting off", async () => {
    vi.stubEnv("OPERATOR_PASSKEY_SIGNIN", "off");
    expect((await myPasskeys()).status).toBe(404);
    expect(asked).toEqual([]);
  });
});
