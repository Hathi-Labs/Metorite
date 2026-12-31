/**
 * WAIT-1a, live: the real column over two answers. A card that arrives during
 * a visit waits behind the "N new" pill, so the row of its chat stays until
 * the member takes the new cards in. No question leaves the page in between.
 */
import { miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null, status: "unauthenticated" }) }));
// The bar only measures its own width, and the small DOM has no layout.
vi.mock("./NeedsTabBar", () => ({ default: () => null }));
vi.mock("next/link", async () => {
  const { createElement: el } = await import("react");
  return { default: ({ children, href }: { children: React.ReactNode; href: string }) => el("a", { href }, children) };
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/" }));

import type { ActivityRow } from "@/lib/runActivity";

import { readFeedAnswer } from "./feed";
import { type Feed, FeedColumn } from "./FeedCard";

const AT = "2026-12-29T09:00:00+05:30";
const run: ActivityRow = { threadId: "a", agentName: "orchestrator", title: "Chat a", startedAt: null, state: "needs_input", lastStep: null };
const cardOf = (signal_id: string, app: string, kind: string) => ({
  signal_id, app, kind, folded: [], group: "needs_you", score: 43, title: `Title of ${signal_id}`, why: "Why.", at: AT,
  href: "/chat", acts: [], state: "seen", updated: false, still_open: false, visits: 1, state_fp: "00c0ffee",
});
const task = cardOf("tasks:1", "tasks", "overdue");
const chat = cardOf("chat:a", "chat", "agent_asks");
const feedOf = (cards: object[]): Feed => ({
  answer: readFeedAnswer({ cards, groups: [{ id: "needs_you", count: cards.length }], sources: { chat: "ok" }, capped: [] }),
  loading: false, error: null, refresh: () => {}, marked: new Set(), errors: {}, act: () => {},
  hidden: new Set(), menuErrors: {}, menu: () => {}, seen: () => {},
});

let root: Root;
let box: MiniElement;
beforeEach(() => {
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

const draw = (cards: object[]) => act(() => root.render(createElement(FeedColumn, { feed: feedOf(cards), now: null, ai: [run] })));
const text = () => box.textContent ?? "";

it("the row stays while its card waits behind the pill, and goes when the card draws", () => {
  draw([task]);
  expect(text()).toContain("Chat a");
  draw([task, chat]);
  expect(text()).toContain("1 new");
  expect(text()).not.toContain("Title of chat:a");
  expect(text()).toContain("Chat a");
  const pill = miniDocument.querySelectorAll("button").find((b) => (b.textContent ?? "").includes("1 new"));
  act(() => pill!.press());
  expect(text()).toContain("Title of chat:a");
  expect(text()).not.toContain("Chat a");
});
