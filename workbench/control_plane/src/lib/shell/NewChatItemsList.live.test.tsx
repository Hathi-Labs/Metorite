/**
 * NDG-1, live: a tap on a chat question opens THAT chat in place, and the
 * switch of the server reaches a chat that is already on the screen. Both run
 * on the small DOM, so the real button and the real store run.
 */
import { miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ openAssistant: vi.fn(), one: true }));
vi.mock("./assistant", () => ({ openAssistant: h.openAssistant }));
vi.mock("./chatFlag", () => ({ shellChatOn: () => h.one }));
vi.mock("next/link", () => ({ default: ({ children }: { children: React.ReactNode }) => children }));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null, status: "unauthenticated" }) }));

import { clearAll } from "@/lib/dataCache";

import NewChatItemsList from "./NewChatItemsList";
import type { NewChatItems } from "./newChatItems";
import { EMPTY_SHELL } from "./presets";
import { readShellPrefs, useNewChatItemsOn } from "./shellPrefs";

const row = (n: number, sessionId: string | null) => ({
  signalId: `s:${n}`, app: "chat" as const, title: `Item ${n}`, why: null, href: `/x/${n}`, sessionId,
});
const items: NewChatItems = { count: 2, rows: [row(1, "t-9"), row(2, "t-4")] };

let root: Root;
let box: MiniElement;
beforeEach(() => {
  h.openAssistant.mockClear();
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
  clearAll();
});

it("a tap on a chat question opens the chat of that row", () => {
  act(() => root.render(createElement(NewChatItemsList, { items })));
  const buttons = miniDocument.querySelectorAll("button");
  expect(buttons).toHaveLength(2);
  act(() => buttons[1].press());
  expect(h.openAssistant.mock.calls).toEqual([[{ sessionId: "t-4" }]]);
});

it("the switch of the server reaches a chat that is on the screen, and a new member turns it off", async () => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ ...EMPTY_SHELL, new_chat_items: true })));
  const Probe = () => createElement("p", null, useNewChatItemsOn() ? "on" : "off");
  act(() => root.render(createElement(Probe)));
  expect(box.textContent).toBe("off");
  await act(async () => void (await readShellPrefs()));
  expect(box.textContent).toBe("on");
  act(() => clearAll());
  expect(box.textContent).toBe("off");
});
