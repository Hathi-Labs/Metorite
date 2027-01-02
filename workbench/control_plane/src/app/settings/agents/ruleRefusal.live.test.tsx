/**
 * MT-1k: the page "Rules for AI agents" names the account of the page in its
 * save. After a 409 `other_organization` the sentence shows, and the typed rule
 * stays. The real page runs on the small DOM.
 *
 * Mutations. Each one turns this file red: the page drops
 * `pageAccountHeaders()`, or `saveFailure` drops `otherOrganizationText`.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({ default: () => null }));
vi.mock("@/components/AppTopBar", () => ({ AppTopBar: () => null }));
vi.mock("@/components/ui/SelectButton", () => ({ default: () => null, SelectButton: () => null }));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: { is_admin: true, permissions: ["*"], capabilities: ["admin:settings:manage"], denied: [] } }),
}));
// The reads are not under test. The history is empty, and each other read waits.
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null) => ({
    data: key?.startsWith("agent-guidance/history") ? { kind: "ok", rows: [] } : undefined,
    loading: false,
    error: null,
    refresh: () => {},
  }),
}));

import { fixPageAccount, resetPageAccountForTest } from "@/lib/pageAccount";
import AgentsSettingsPage from "./page";

const ORG = "11111111-1111-4111-8111-111111111111";
const MEMBER = "22222222-2222-4222-8222-222222222222";
const SENTENCE =
  "Your account changed since you opened this page, so nothing was saved. Copy your text, then load the page again.";
const RULE = "Ask me before you email a customer.";
let root: Root;
beforeEach(() => resetPageAccountForTest());
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("names the account, shows the sentence and keeps the rule", async () => {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(JSON.stringify({ detail: { code: "other_organization", message: SENTENCE } }), { status: 409 }));
  vi.stubGlobal("fetch", fetchMock);
  fixPageAccount({ user_id: MEMBER, organization: { id: ORG } });
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(AgentsSettingsPage)));

  await act(async () => box.querySelector("textarea")!.enter(RULE));
  await act(async () => box.querySelectorAll("button").find((b) => b.textContent.trim() === "Save")!.press());
  await act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });

  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0][0]).toBe("/api/agent-guidance");
  expect(fetchMock.mock.calls[0][1]?.headers).toEqual({
    "Content-Type": "application/json", "X-Expected-Organization": ORG, "X-Expected-Member": MEMBER,
  });
  // By id: the rows that wait for the rules in force have the same role.
  const note = box.querySelector('[id="guidance-note"]')!;
  expect(note.getAttribute("role")).toBe("status");
  expect(note.textContent).toBe(SENTENCE);
  expect(box.querySelector("textarea")!.value).toBe(RULE);
});
