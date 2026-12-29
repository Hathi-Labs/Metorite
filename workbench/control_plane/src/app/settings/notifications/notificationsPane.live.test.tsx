/**
 * WN-3 (task 7154): two quick switches of one row, on the real page and the small DOM.
 *
 * The read cache wakes the page a moment after a save. Mutation, seen red: take
 * `saved` out of `NotificationsPane`, and the second switch sends `whatsapp`, so it
 * turns WhatsApp on again.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("@/components/AppTopBar", () => ({ AppTopBar: () => null }));
vi.mock("@/components/ui/Switch", () => ({
  Switch: (p: { label?: string; checked: boolean; disabled?: boolean; onChange: (on: boolean) => void }) => {
    switches.set(p.label ?? "", p);
    return createElement("i", null, `${p.label}: ${p.checked ? "on" : "off"}`);
  },
}));

import type { Channel } from "@/lib/notificationSettings";
import NotificationSettingsPage from "./page";

const switches = new Map<string, { checked: boolean; disabled?: boolean; onChange: (on: boolean) => void }>();
let root: Root;

afterEach(async () => {
  await act(async () => root.unmount());
  vi.unstubAllGlobals();
});

it("starts the second switch of a row from the saved answer", async () => {
  let email: Channel = "both";
  const sent: unknown[] = [];
  const answer = () => ({
    available: true,
    whatsapp: { linked: false, nudges: false },
    chosen: { cap: null, quiet: null, brief_at: null },
    effective: {
      channels: { email }, cap: 3, quiet: { from: "22:00", to: "07:00" }, brief: true, brief_at: "07:00", hide: false,
    },
  });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (!url.endsWith("/reach/settings")) return Response.json({}, { status: 404 });
    if (init?.method === "PUT") {
      const body = JSON.parse(String(init.body)) as { channels: { email: Channel } };
      sent.push(body);
      email = body.channels.email;
    }
    return Response.json(answer());
  });
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(NotificationSettingsPage)));
  await vi.waitFor(() => expect(switches.get("Email on WhatsApp")?.checked).toBe(true));
  expect(box.textContent).toContain("is not on for your company");

  await act(async () => switches.get("Email on WhatsApp")!.onChange(false));
  await vi.waitFor(() => expect(switches.get("Email in the app")?.disabled).toBe(false));
  await act(async () => switches.get("Email in the app")!.onChange(false));
  await vi.waitFor(() => expect(sent).toEqual([{ channels: { email: "app" } }, { channels: { email: "none" } }]));
});
