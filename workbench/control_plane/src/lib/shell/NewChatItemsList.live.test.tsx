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

const h = vi.hoisted(() => ({ openAssistant: vi.fn(), runAskAgain: vi.fn(), one: true }));
vi.mock("./assistant", () => ({ openAssistant: h.openAssistant }));
vi.mock("./feedAskAgain", () => ({ runAskAgain: h.runAskAgain }));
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
import { readFeedAnswer } from "./feed";
import { newChatItems, type NewChatItems } from "./newChatItems";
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
  h.runAskAgain.mockClear();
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

it("NDG-2: an old question has its own button beside the row, and only a press runs it", () => {
  const old = {
    signal_id: "chat:t-old", app: "chat", kind: "agent_ask_expired", folded: [], group: "needs_you",
    title: "This question is too old to answer", why: "Asked on 21 Dec at 10:30.", at: null,
    href: "/chat?do=open-chat&fill.session=t-old",
    acts: [{ id: "ask-again", label: "Ask again", way: "tap", act: "ask_again", act_ref: "t-old" }],
  };
  const live = { ...old, signal_id: "chat:t-live", kind: "agent_asks", acts: [], href: "/chat?do=open-chat&fill.session=t-live" };
  const list = newChatItems(readFeedAnswer({ cards: [old, live] }));
  // No run waits on the old one, so the live question is first.
  expect(list?.rows.map((r) => [r.sessionId, !!r.askAgain])).toEqual([["t-live", false], ["t-old", true]]);
  act(() => root.render(createElement(NewChatItemsList, { items: list })));
  const buttons = miniDocument.querySelectorAll("button");
  expect(buttons).toHaveLength(3);
  expect(h.runAskAgain).not.toHaveBeenCalled();
  act(() => buttons[1].press());
  expect([h.openAssistant.mock.calls, h.runAskAgain.mock.calls.length]).toEqual([[[{ sessionId: "t-old" }]], 0]);
  act(() => buttons[2].press());
  expect(h.runAskAgain.mock.calls.map(([c, a]) => [c.signal_id, a.act])).toEqual([["chat:t-old", "ask_again"]]);
  expect(h.openAssistant).toHaveBeenCalledTimes(1);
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

/** `useReadOnShow` alone, with a spy as the feed read. */
function readProbe() {
  const refresh = vi.fn();
  const Probe = (p: { over: string | null; wanted: boolean }) => (useReadOnShow(p.over, p.wanted, refresh), null);
  const show = (over: string | null, wanted = true) => act(() => root.render(createElement(Probe, { over, wanted })));
  return { refresh, show };
}

it("the dock reads the feed again each time it comes back, and not on the first draw", () => {
  const { refresh, show } = readProbe();
  show("/");
  show(null);
  expect(refresh).not.toHaveBeenCalled();
  show("/");
  expect(refresh).toHaveBeenCalledTimes(1);
  show(null, false);
  show("/", false);
  expect(refresh).toHaveBeenCalledTimes(1);
  show(null);
  show("/");
  expect(refresh).toHaveBeenCalledTimes(2);
});

it("a new page under an open dock reads the feed again, once for each page", () => {
  const { refresh, show } = readProbe();
  show("/");
  show("/projects");
  expect(refresh).toHaveBeenCalledTimes(1);
  // Another draw on the same page asks nothing.
  show("/projects");
  expect(refresh).toHaveBeenCalledTimes(1);
  // A page that changed under the strip costs one read, when the strip opens.
  show(null);
  show("/crm");
  expect(refresh).toHaveBeenCalledTimes(2);
  // A chat that is not empty asks nothing.
  show("/email", false);
  expect(refresh).toHaveBeenCalledTimes(2);
});
