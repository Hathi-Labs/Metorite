/**
 * Task 7049: no roster row holds a danger act, and each act works from the
 * closed "Danger zone" of the person page.
 *
 * The real components run on the small DOM, with a `fetch` that records.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, type ReactElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(""),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/settings/organization",
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => createElement("a", { href }, children),
}));
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: ACCESS, refresh: async () => {} }) }));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/components/AppTopBar", () => ({ AppTopBar: () => null }));
vi.mock("@/lib/shell/doJob", () => ({ ShellJob: () => null }));
vi.mock("./EmailTab", () => ({ default: () => null }));
vi.mock("@/components/ScrollStrip", () => ({
  default: ({ children }: { children: ReactNode }) => createElement("div", null, children),
}));
vi.mock("@/lib/shell/phoneBarEvent", () => ({ usePhoneBar: () => {} }));
// The small DOM has no focus trap and no portal. `ConfirmDialog.test.ts` owns those.
vi.mock("@/components/ui/Modal", () => ({
  default: ({ open, title, children }: { open: boolean; title: string; children: ReactNode }) =>
    open ? createElement("div", { role: "dialog" }, title, children) : null,
}));
// Base UI measures its panel, and the small DOM has no layout. This stand-in keeps
// the two facts under test: the label is the button, and `defaultOpen` decides.
vi.mock("@/components/ui/Collapsible", async () => {
  const { useState } = await import("react");
  return {
    default: function Fold({ label, defaultOpen = true, children }: { label: string; defaultOpen?: boolean; children: ReactNode }) {
      const [open, setOpen] = useState(defaultOpen);
      return createElement("section", null,
        createElement("button", { onClick: () => setOpen(!open) }, label), open ? children : null);
    },
  };
});

import type { Member } from "@/app/settings/members/types";
import MemberDangerZone from "./MemberDangerZone";
import OrganizationAdmin from "./OrganizationAdmin";

const ACCESS = { email: "admin@example.com", is_admin: true, capabilities: ["admin:members:read"] };
const person = (email: string, status: Member["status"]): Member => ({
  email, display_name: email.split("@")[0], status, roles: ["member"],
});
const DANGER = ["Suspend", "Remove", "Revoke invite", "Delete permanently"];

let root: Root;
let calls: { url: string; method: string; body?: string }[];
let answer: () => Response;

const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
const buttons = () => miniDocument.querySelectorAll("button");
const labels = () => buttons().map((b) => b.textContent.trim());
const last = (label: string) => buttons().filter((b) => b.textContent.trim() === label).at(-1)!;
async function press(label: string) {
  await act(async () => last(label).press());
  await settle();
}
async function mount(node: ReactElement) {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(node));
  await settle();
}
async function zone(status: Member["status"], email = "dana@example.com") {
  const seen = { order: [] as string[], deleted: "" };
  await mount(createElement(MemberDangerZone, {
    member: person(email, status),
    viewerEmail: ACCESS.email,
    onChanged: async () => void seen.order.push("read"),
    onError: (m: string) => void seen.order.push(`error:${m}`),
    onDeleted: (s: string) => { seen.deleted = s; },
  }));
  return seen;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  calls = [];
  answer = () => Response.json({});
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});
const record = () =>
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.endsWith("/seal-preview")) return Response.json(null);
    calls.push({ url, method: init?.method ?? "GET", body: init?.body as string | undefined });
    return answer();
  });

it("a roster row shows no danger act, for a person in each state", async () => {
  const roster = [
    person("admin@example.com", "active"), person("ana@example.com", "active"),
    person("ivy@example.com", "invited"), person("sam@example.com", "suspended"),
    person("rob@example.com", "removed"),
  ];
  vi.stubGlobal("fetch", async (url: string) =>
    url.startsWith("/api/admin/members?") ? Response.json(roster)
      : url === "/api/admin/roles" || url.endsWith("/requests") ? Response.json([])
        : Response.json({ detail: "no" }, { status: 403 }));
  await mount(createElement(OrganizationAdmin));
  expect(miniDocument.body.textContent).toContain("ivy@example.com");
  expect(labels().filter((l) => l === "Activate")).toHaveLength(2);
  for (const word of DANGER) expect(labels()).not.toContain(word);
  const removed = buttons().find((b) => b.textContent.startsWith("Removed"))!;
  await act(async () => removed.press());
  expect(miniDocument.body.textContent).toContain("rob@example.com");
  for (const word of DANGER) expect(labels()).not.toContain(word);
});

it("starts closed", async () => {
  record();
  await zone("active");
  expect(labels()).toEqual(["Danger zone"]);
});

it.each([
  ["active", ["Suspend", "Remove"]],
  ["invited", ["Revoke invite"]],
  ["suspended", ["Remove"]],
  ["removed", ["Delete permanently"]],
] as const)("a person who is %s gets %j", async (status, acts) => {
  record();
  await zone(status);
  await press("Danger zone");
  expect(labels()).toEqual(["Danger zone", ...acts]);
});

it("draws nothing on the page of the viewer", async () => {
  record();
  for (const status of ["active", "removed"] as const) {
    await zone(status, "Admin@Example.com");
    expect(buttons()).toHaveLength(0);
    act(() => root.unmount());
  }
  await zone("active");
});

it("asks before it suspends", async () => {
  record();
  const seen = await zone("active");
  await press("Danger zone");
  await press("Suspend");
  expect(calls).toEqual([]);
  expect(miniDocument.body.textContent).toContain("Suspend this member?");
  await press("Suspend");
  expect(calls).toEqual([
    { url: "/api/admin/members/dana%40example.com", method: "PATCH", body: JSON.stringify({ status: "suspended" }) },
  ]);
  expect(seen.order).toEqual(["error:", "read"]);
});

it("asks before it removes, and shows a refusal after the new read", async () => {
  record();
  answer = () => Response.json({ detail: "The last owner stays." }, { status: 409 });
  const seen = await zone("active");
  await press("Danger zone");
  await press("Remove");
  expect(calls).toEqual([]);
  await press("Remove");
  expect(calls.map((c) => [c.method, c.url])).toEqual([["DELETE", "/api/admin/members/dana%40example.com"]]);
  expect(seen.order).toEqual(["error:", "read", "error:The last owner stays."]);
});

it("deletes only after the typed address, and says what went and what stayed", async () => {
  record();
  answer = () => Response.json({ status: "purged", email: "dana@example.com", deleted: { member_record: 1 }, kept: { apps: 2 } });
  const seen = await zone("removed");
  await press("Danger zone");
  await press("Delete permanently");
  await press("Delete permanently");
  expect(calls).toEqual([]);
  const field = miniDocument.querySelectorAll("input").at(-1)!;
  await act(async () => field.enter("dana@example.com"));
  await press("Delete permanently");
  expect(calls.map((c) => [c.method, c.url])).toEqual([["DELETE", "/api/admin/members/dana%40example.com/purge"]]);
  expect(seen.deleted).toBe("dana@example.com deleted permanently — 1 member record removed; 2 apps kept.");
});
