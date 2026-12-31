/**
 * NDG-2, live: the real `useFeed` and the real My Day card. A press on "Ask
 * again" asks the one assistant ONCE, and the card leaves. Drawing the card
 * asks nothing. The runner has a small DOM, and the network is a stub.
 */
import { miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null, status: "unauthenticated" }) }));
vi.mock("next/link", async () => {
  const { createElement: el } = await import("react");
  return { default: ({ children, href }: { children: React.ReactNode; href: string }) => el("a", { href }, children) };
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/" }));
vi.mock("./chatFlag", () => ({ shellChatOn: () => true, chatFirstOn: () => false }));
vi.mock("@/lib/useCachedResource", () => ({ useCachedResource: () => h.feed }));
vi.mock("@/lib/railSessions", () => ({
  findSession: async (id: string) => ({ id, agentName: "orchestrator", title: "Old", messageCount: 9, isOwner: true, participantCount: 1 }),
}));
const h = vi.hoisted(() => ({ feed: {} as object }));

import { __resetAssistantForTests, assistantState } from "./assistant";
import { type FeedCard as Card, readFeedAnswer } from "./feed";
import { ASK_AGAIN_MESSAGE, resetAskedForTests } from "./feedAskAgain";
import { FeedCard, useFeed } from "./FeedCard";

const answer = readFeedAnswer({
  cards: [{
    signal_id: "chat:t-old", app: "chat", kind: "agent_ask_expired", folded: [], group: "needs_you", score: 41,
    title: "This question is too old to answer", why: "Asked on 21 Dec at 10:30.", at: null,
    href: "/chat?do=open-chat&fill.session=t-old", state: "new", state_fp: "00c0ffee",
    acts: [{ id: "ask-again", label: "Ask again", class: "A", way: "tap", act: "ask_again", act_ref: "t-old" }],
  }],
});

function Page({ layout }: { layout: "card" | "row" }) {
  const feed = useFeed(true);
  const cards = (feed.answer?.cards ?? []).filter((c: Card) => !feed.hidden.has(c.signal_id));
  return cards.map((card) =>
    createElement(FeedCard, { key: card.signal_id, card, nowMs: null, layout, onAct: (a, from) => feed.act(card, a, from) }));
}

let root: Root;
let box: MiniElement;
beforeEach(() => {
  __resetAssistantForTests();
  resetAskedForTests();
  h.feed = { data: answer, loading: false, refreshing: false, error: null, refresh: () => {} };
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
  // The small DOM has no timers. The queue of the seen cards wants one.
  Object.assign(window, { setInterval: () => 0, clearInterval: () => {} });
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it.each(["card", "row"] as const)("a press on the My Day %s asks once, in the chat of the question", async (layout) => {
  await act(async () => root.render(createElement(Page, { layout })));
  expect(assistantState().ask).toBeNull();
  const again = miniDocument.querySelectorAll("button").filter((b) => (b.textContent ?? "").includes("Ask again"));
  // A row draws the act twice, once for a phone and once for a wide page. CSS shows one.
  expect(again).toHaveLength(layout === "row" ? 2 : 1);
  await act(async () => again[0].press());
  const first = assistantState();
  expect([first.sessionId, first.ask?.text, first.ask?.joinOnly]).toEqual(["t-old", ASK_AGAIN_MESSAGE, true]);
  expect(box.textContent ?? "").not.toContain("Ask again");
  await act(async () => again[again.length - 1].press());
  expect(assistantState().ask?.seq).toBe(first.ask?.seq);
});
