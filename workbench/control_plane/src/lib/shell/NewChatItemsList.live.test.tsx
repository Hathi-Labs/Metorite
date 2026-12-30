/**
 * NDG-1, live: a tap on a chat question opens THAT chat in place, and the
 * switch of the server reaches a chat that is already on the screen. A tap on a
 * source link folds the phone dock first, and only an empty chat of the one
 * assistant asks the profile. All run on the small DOM, so the real button and
 * the real store run.
 */
import { miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ openAssistant: vi.fn(), one: true }));
vi.mock("./assistant", () => ({ openAssistant: h.openAssistant }));
vi.mock("./chatFlag", () => ({ shellChatOn: () => h.one }));
vi.mock("next/link", async () => {
  const { createElement: el } = await import("react");
  return { default: ({ children, href, onClick }: { children: React.ReactNode; href: string; onClick?: () => void }) => el("a", { href, onClick }, children) };
});
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null, status: "unauthenticated" }) }));

import { clearAll } from "@/lib/dataCache";

import { useInterviewOffer } from "@/components/profile/InterviewOffer";
import { PillNavigateContext } from "@/components/ui/EntityPill";
import { PROFILE_URL } from "@/lib/useAssistantProfileEnabled";

import NewChatItemsList, { useReadOnShow } from "./NewChatItemsList";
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

it("a tap on a source link tells the phone dock to fold first", () => {
  const before = vi.fn();
  const one: NewChatItems = { count: 1, rows: [{ ...row(7, null), app: "tasks" }] };
  act(() => root.render(createElement(PillNavigateContext.Provider, { value: before }, createElement(NewChatItemsList, { items: one }))));
  const links = miniDocument.querySelectorAll("a");
  expect(links).toHaveLength(1);
  act(() => links[0].press());
  expect(before.mock.calls).toEqual([["/x/7"]]);
  expect(h.openAssistant).not.toHaveBeenCalled();
});

it("only an empty chat of the one assistant asks the profile", async () => {
  const asked = vi.fn(async (url: string) => new Response(JSON.stringify({ enabled: false, url })));
  vi.stubGlobal("fetch", asked);
  const empty = { isOrchestrator: true, messageCount: 0, isRoom: false, loadingHistory: false };
  const Probe = (chat: typeof empty) => createElement("p", null, useInterviewOffer(chat).state);
  const others = [{ isOrchestrator: false }, { messageCount: 3 }, { isRoom: true }, { loadingHistory: true }];
  for (const other of others) {
    await act(async () => root.render(createElement(Probe, { ...empty, ...other })));
    expect(asked, JSON.stringify(other)).not.toHaveBeenCalled();
  }
  await act(async () => root.render(createElement(Probe, empty)));
  expect(asked.mock.calls.map((c) => c[0])).toEqual([PROFILE_URL]);
});

it("the dock reads the feed again each time it comes back, and not on the first draw", () => {
  const refresh = vi.fn();
  const Probe = (p: { visible: boolean; wanted: boolean }) => (useReadOnShow(p.visible, p.wanted, refresh), null);
  const show = (visible: boolean, wanted = true) => act(() => root.render(createElement(Probe, { visible, wanted })));
  show(true);
  show(false);
  expect(refresh).not.toHaveBeenCalled();
  show(true);
  expect(refresh).toHaveBeenCalledTimes(1);
  show(false, false);
  show(true, false);
  expect(refresh).toHaveBeenCalledTimes(1);
  show(false);
  show(true);
  expect(refresh).toHaveBeenCalledTimes(2);
});
