/**
 * WN-11 (task 7398): the offer to keep WhatsApp for urgent items only, on the small DOM.
 *
 * Mutations, each red here: show it with no push that went through, show it on a
 * desktop, save one more key, or forget the "No".
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const phone = vi.hoisted(() => ({ phone: true, permission: "granted", endpoint: "https://push.test/1" as string | null, reached: true }));
const who = vi.hoisted(() => ({ email: "ana@wn11.test" }));

vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { email: who.email } }) }));
vi.mock("@/lib/push", () => ({
  isPhoneNow: () => phone.phone,
  permissionState: () => phone.permission,
  thisDeviceEndpoint: async () => phone.endpoint,
  reachedHere: async () => phone.reached,
}));
vi.mock("@/components/ui/Button", () => ({
  default: (p: { children: string; onClick: () => void }) => {
    buttons.set(p.children, p.onClick);
    return createElement("i", null, p.children);
  },
}));

import { GROUPS, urgentOnlyPatch, type NotificationSettings, type SettingsPatch } from "@/lib/notificationSettings";
import { DISMISS_MS } from "@/lib/shell/installPrompt";
import UrgentOnlyOffer from "./UrgentOnlyOffer";

const buttons = new Map<string, () => void>();
const TITLE = "Keep WhatsApp for urgent items only?";
let root: Root;
let store: Map<string, string>;

beforeEach(() => {
  Object.assign(phone, { phone: true, permission: "granted", endpoint: "https://push.test/1", reached: true });
  who.email = "ana@wn11.test";
  store = new Map();
  vi.stubGlobal("window", Object.assign(globalThis.window ?? {}, {
    localStorage: { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) },
  }));
});
afterEach(async () => {
  await act(async () => root.unmount());
  buttons.clear();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const settings = (channels?: SettingsPatch["channels"]) => ({
  available: true,
  app_ready: true,
  whatsapp: { linked: true, nudges: true },
  chosen: { cap: null, quiet: null, brief_at: null },
  effective: { channels: { ...Object.fromEntries(GROUPS.map((g) => [g.id, "both"])), ...channels } },
}) as unknown as NotificationSettings;

async function open(works = true, first = settings()) {
  const sent: SettingsPatch[] = [];
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  const draw = (now: NotificationSettings, error: string | null = null) =>
    root.render(createElement(UrgentOnlyOffer, {
      settings: now, busy: false, error,
      save: async (patch: SettingsPatch) => {
        sent.push(patch);
        draw(works ? settings(patch.channels) : now, works ? null : "Not saved. Try again.");
        return works;
      },
    }));
  await act(async () => draw(first));
  return { box, sent, again: (now: NotificationSettings) => act(async () => draw(now)) };
}

it("saves the channels on a yes, and says what changed", async () => {
  const { box, sent, again } = await open();
  expect(box.textContent).toContain(TITLE);
  await act(async () => buttons.get("Yes, urgent only")!());
  expect(sent).toEqual([urgentOnlyPatch(settings())]);
  expect(box.textContent).not.toContain(TITLE);
  expect(box.textContent).toContain("WhatsApp now interrupts you only for urgent items");
  // One switch back does not bring the offer again, here or on the next visit.
  await again(settings({ ...sent[0].channels, calendar: "both" }));
  expect(box.textContent).toBe("");
  await act(async () => root.unmount());
  expect((await open()).box.textContent).toBe("");
});

it("names only the urgent groups that stay, and promises no alert", async () => {
  const { box } = await open(true, settings({ approvals: "app" }));
  expect(box.textContent).toContain("now. Questions from an assistant stay on WhatsApp");
  expect(box.textContent).not.toMatch(/approvals|alert/i);
});

it("keeps the offer when the save failed", async () => {
  const { box } = await open(false);
  await act(async () => buttons.get("Yes, urgent only")!());
  expect(box.textContent).toContain(TITLE);
  expect(box.textContent).toContain("Not saved. Try again.");
});

it("rests for 30 days after a no, for this account only", async () => {
  const first = await open();
  await act(async () => buttons.get("No thanks")!());
  expect(first.box.textContent).toBe("");
  expect(first.sent).toEqual([]);
  await act(async () => root.unmount());
  const again = await open();
  expect(again.box.textContent).toBe("");
  await act(async () => root.unmount());
  who.email = "ben@wn11.test";
  const other = await open();
  expect(other.box.textContent).toContain(TITLE);
  await act(async () => root.unmount());
  who.email = "ana@wn11.test";
  vi.useFakeTimers({ now: Date.now() + DISMISS_MS + 1000, toFake: ["Date"] });
  const later = await open();
  expect(later.box.textContent).toContain(TITLE);
});

it.each([
  ["a desktop", { phone: false }],
  ["notifications that are off", { permission: "default" }],
  ["no subscription", { endpoint: null }],
  ["no push that went through", { reached: false }],
])("shows nothing with %s", async (_name, patch) => {
  Object.assign(phone, patch);
  const { box } = await open();
  expect(box.textContent).toBe("");
});
