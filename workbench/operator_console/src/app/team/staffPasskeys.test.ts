// The passkeys of staff on Team, Staff, pressed (OPC-PK-2b-ii, task 7081).

import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => void refreshed++ }) }));
vi.mock("../ui/modal", () => ({ useModal: () => ({ current: null }) }));

import { mount } from "@/lib/draw.testkit";
import type { StaffRow } from "@/lib/staffList";
import Staff from "./Staff";

let refreshed = 0;
let sent: [string, string, unknown][];
let answer: () => Response;
beforeEach(() => {
  refreshed = 0;
  sent = [];
  // The focus rules of the dialog read it. No focus here.
  vi.stubGlobal("document", { activeElement: null, body: {} });
  answer = () => new Response("{}");
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    sent.push([init.method as string, path, JSON.parse(init.body as string)]);
    return answer();
  });
});
afterEach(() => vi.unstubAllGlobals());

const row = (id: string, role: string, over: Partial<StaffRow> = {}): StaffRow => ({
  id, email: `p${id}@example.com`, role, status: "active", has_signed_in: true, live_sessions: 1, ...over,
});
const SOON = new Date(Date.now() + 3_600_000).toISOString();
const rows = [
  row("1", "admin", { passkeys: 2 }),
  row("2", "viewer", { passkeys: 1 }),
  row("3", "editor", { status: "deactivated", passkeys: 0, setup_open_until: SOON }),
  row("4", "viewer", { passkeys: 0, setup_open_until: SOON, has_signed_in: false }),
  row("5", "viewer", { passkeys: 0, setup_open_until: "2026-01-01T00:00:00Z", has_signed_in: false }),
];
const open = (list = rows, me: string | null = "1") => mount(() => createElement(Staff, { rows: list, me }));
const resets = (s: ReturnType<typeof open>) =>
  s.all().map((d) => String(d.props["aria-label"] ?? "")).filter((l) => l.startsWith("Reset passkeys, "));

describe("the passkeys of staff", () => {
  it("🔴 with that sign-in off, the list is the list of before", () => {
    const s = open([row("1", "admin"), row("2", "viewer", { has_signed_in: false })]);
    expect(s.text()).not.toMatch(/passkey|set-up/i);
    expect(s.text()).toContain("Invited");
    expect(resets(s)).toEqual([]);
  });

  it("🔴 Reset is on another active person only", () => {
    expect(resets(open())).toEqual(["2", "4", "5"].map((n) => `Reset passkeys, p${n}@example.com`));
  });

  it("with no answer about the reader, Reset is on each active person", () => {
    expect(resets(open(rows, null))).toHaveLength(4);
  });

  it("a person with no passkey reads as open or closed, and never as invited", () => {
    const text = open().text();
    expect(text).toContain("Set-up open until");
    expect(text).toContain("Set-up closed");
    expect(text).not.toContain("Invited");
  });

  it("🔴 a reset needs a reason, and it sends one write", async () => {
    const s = open();
    await s.press("Reset passkeys, p2@example.com");
    expect(s.control("Reset passkeys").props.disabled).toBe(true);
    await s.type(/^Reason/, "  ");
    expect(s.control("Reset passkeys").props.disabled).toBe(true);
    await s.type(/^Reason/, " lost phone ");
    await s.press("Reset passkeys");
    expect(sent).toEqual([["POST", "/api/operator/operators/2/passkeys/reset", { reason: "lost phone" }]]);
    expect(refreshed).toBe(1);
  });

  it("says a sign-out and an own row in words", async () => {
    for (const [status, detail, words] of [
      [401, "Unauthorized", "You are signed out. Sign in again."],
      [409, "an operator cannot change their own role or status", "You cannot reset your own passkeys. Ask another admin."],
      [409, "this person is suspended. Reactivate the person first", "this person is suspended. Reactivate the person first"],
    ] as const) {
      answer = () => Response.json({ detail }, { status });
      const s = open();
      await s.press("Reset passkeys, p2@example.com");
      await s.type(/^Reason/, "lost phone");
      await s.press("Reset passkeys");
      expect(s.text()).toContain(words);
    }
  });
});
