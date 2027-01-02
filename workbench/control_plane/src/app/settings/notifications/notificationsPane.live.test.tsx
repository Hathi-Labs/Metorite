/**
 * WN-3 (task 7154): quick switches of one row, and the words while the phones load, on
 * the real page and the small DOM.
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

import { clearAll } from "@/lib/dataCache";
import type { Channel } from "@/lib/notificationSettings";
import NotificationSettingsPage from "./page";

const switches = new Map<string, { checked: boolean; disabled?: boolean; onChange: (on: boolean) => void }>();
let root: Root;

afterEach(async () => {
  switches.clear();
  await act(async () => root.unmount());
  vi.unstubAllGlobals();
  clearAll();
});

interface World {
  email: Channel;
  sent: unknown[];
  /** Each save is refused. */
  refuse?: boolean;
  /** The answer of the link route. */
  links: () => Promise<Response>;
}

async function openPage(world: World) {
  const answer = () => ({
    available: true,
    whatsapp: { linked: false, nudges: false },
    chosen: { cap: null, quiet: null, brief_at: null },
    effective: {
      channels: { email: world.email }, cap: 3, quiet: { from: "22:00", to: "07:00" }, brief: true, brief_at: "07:00",
      hide: false,
    },
  });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (!url.endsWith("/reach/settings")) return world.links();
    if (init?.method === "PUT") {
      if (world.refuse) return Response.json({}, { status: 500 });
      const body = JSON.parse(String(init.body)) as { channels: { email: Channel } };
      world.sent.push(body);
      world.email = body.channels.email;
    }
    return Response.json(answer());
  });
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(NotificationSettingsPage)));
  await vi.waitFor(() => expect(box.textContent).toContain("Email on WhatsApp"));
  return box;
}

const closed = async () => Response.json({}, { status: 404 });

it("starts each quick switch of a row from the saved answer", async () => {
  const world: World = { email: "both", sent: [], links: closed };
  const box = await openPage(world);
  await vi.waitFor(() => expect(box.textContent).toContain("is not on for your company"));
  const flip = async (label: string, on: boolean) => {
    await vi.waitFor(() => expect(switches.get(label)?.disabled).toBe(false));
    await act(async () => switches.get(label)!.onChange(on));
  };
  await flip("Email on WhatsApp", false);
  await flip("Email in the app", false);
  await flip("Email on WhatsApp", true);
  await vi.waitFor(() =>
    expect(world.sent.map((b) => (b as { channels: { email: Channel } }).channels.email)).toEqual(["app", "none", "whatsapp"]),
  );
});

it("says that WhatsApp is not on only after an answer", async () => {
  let land: (answer: Response) => void = () => {};
  const world: World = { email: "both", sent: [], links: () => new Promise((done) => { land = done; }) };
  const box = await openPage(world);
  expect(box.textContent).toContain("Loading your linked phones");
  expect(box.textContent).not.toContain("is not on for your company");
  await act(async () => land(Response.json({}, { status: 503 })));
  await vi.waitFor(() => expect(box.textContent).toContain("Your linked phones did not load."));
  expect(box.textContent).not.toContain("is not on for your company");
});

it("shows a refused save in the card of its own section, and nowhere else", async () => {
  const box = await openPage({ email: "both", sent: [], links: closed, refuse: true });
  await act(async () => switches.get("Hide details on WhatsApp")!.onChange(true));
  const cards = () => [...box.querySelectorAll("section")].filter((s) => s.querySelector('[role="alert"]'));
  await vi.waitFor(() => expect(cards()).toHaveLength(1));
  expect(cards()[0].textContent).toContain("Privacy");
});
