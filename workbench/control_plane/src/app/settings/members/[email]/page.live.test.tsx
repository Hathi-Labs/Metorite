/**
 * Task 7049: the person page draws the Danger zone last, and it survives each
 * end of an act. The real page runs on the small DOM. Without this file, a page
 * that stops drawing the section leaves no way to suspend or remove anybody.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const refresh = vi.hoisted(() => vi.fn(async () => {}));
const ACCESS = vi.hoisted(() => ({ email: "admin@example.com", is_admin: true }));
vi.mock("next/navigation", () => ({ useParams: () => ({ email: "dana%40example.com" }) }));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => createElement("a", { href }, children),
}));
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: ACCESS, refresh }) }));
vi.mock("@/components/AppTopBar", () => ({
  AppTopBar: ({ subtitle, tools }: { subtitle: string; tools: ReactNode }) => createElement("header", null, subtitle, tools),
}));
// The stand-in shows where the section is, and gives the test its callbacks.
type Zone = Parameters<typeof import("@/app/settings/organization/MemberDangerZone").default>[0];
const zone = vi.hoisted(() => ({ props: null as unknown }));
vi.mock("@/app/settings/organization/MemberDangerZone", () => ({
  default: (props: Zone) => {
    zone.props = props;
    return createElement("p", null, "DANGER ZONE");
  },
}));

import MemberAccessPage from "./page";

let root: Root;
let status: string;
const text = () => miniDocument.body.textContent;
const button = (label: string) => miniDocument.querySelectorAll("button").find((b) => b.textContent.trim() === label);
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
const on = () => zone.props as Zone;

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  status = "active";
  zone.props = null;
  refresh.mockClear();
  vi.stubGlobal("fetch", async (url: string) =>
    Response.json(url === "/api/admin/roles" ? [] : {
      email: "dana@example.com", display_name: "Dana", status, roles: ["member"], overrides: [],
      features: [{ permission: "feature:crm", slug: "crm", allowed: true, source: "role", via_role: "member" }],
      agents: [], integrations: [],
      capabilities: [{ permission: "admin:members:read", allowed: false, source: "default" }],
    }));
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(MemberAccessPage)));
  await settle();
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("draws the danger zone of this person, for this viewer, as the last thing", () => {
  expect(on().member.email).toBe("dana@example.com");
  expect(on().viewerEmail).toBe(ACCESS.email);
  expect(text()).toContain("admin:members:read");
  expect(text().endsWith("DANGER ZONE")).toBe(true);
});

it("reads the person again after an act, and keeps the choices that nobody saved", async () => {
  await act(async () => button("deny")!.press());
  expect(button("Save changes")).toBeDefined();
  status = "suspended";
  await act(async () => on().onChanged());
  expect(text()).toContain("dana@example.com · suspended");
  expect(button("Save changes")).toBeDefined();
  expect(refresh).toHaveBeenCalled();
});

it("shows a refusal", async () => {
  await act(async () => on().onError("The last owner stays."));
  expect(text()).toContain("The last owner stays.");
});

it("ends on what a permanent delete did, with a way back", async () => {
  await act(async () => on().onDeleted("dana@example.com deleted permanently"));
  expect(text()).toContain("deleted permanently");
  expect(text()).toContain("Back to Organisation");
  expect(text()).not.toContain("DANGER ZONE");
});
