/**
 * WAIT-1a: one waiting chat shows once and counts once on My Day. The feed's
 * card wins over the row of "AI waiting on you" (`aiWaiting.ts`).
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ActivityRow } from "@/lib/runActivity";

import { aiRowsBeside, type FeedBeside, type Placed } from "./aiWaiting";
import { type FeedGroupId, feedNeedsCount, readFeedAnswer } from "./feed";
import { type Feed, FeedColumn } from "./FeedCard";

const row = (threadId: string, startedAt: string | null = null): ActivityRow => ({
  threadId, agentName: "orchestrator", title: `Chat ${threadId}`, startedAt, state: "needs_input", lastStep: null,
});
const LIVE = "2026-12-29T09:00:00+05:30";

const chatCard = (id: string) => ({
  signal_id: `chat:${id}`, app: "chat", kind: "agent_asks", folded: [], group: "needs_you", score: 43,
  title: "Metorite asked you a question", why: "Asked today at 09:10.", at: LIVE,
  href: `/chat?do=open-chat&fill.session=${id}`, acts: [], state: "seen", updated: false, still_open: false,
  visits: 1, state_fp: "00c0ffee",
});
const taskCard = (n: number) => ({ ...chatCard(`x${n}`), signal_id: `tasks:${n}`, app: "tasks", kind: "overdue" });

const answerOf = (cards: object[], extra: Record<string, unknown> = {}) =>
  readFeedAnswer({ cards, groups: [{ id: "needs_you", count: cards.length }], sources: { chat: "ok" }, capped: [], ...extra });
const beside = (cards: object[], extra: Record<string, unknown> = {}, rest: Partial<FeedBeside> = {}): FeedBeside =>
  ({ answer: answerOf(cards, extra), error: null, hidden: new Set(), ...rest });
const left = (rows: ActivityRow[], feed: FeedBeside, placed?: Placed) => aiRowsBeside(rows, feed, placed).map((r) => r.threadId);
const at = (id: string, group: FeedGroupId): Placed => new Map([[id, { group }]]);
const BOTH = [row("a"), row("a", LIVE)];

describe("the three reasons that take a row away", () => {
  it("a. the feed holds the chat's card, and another chat stays", () => {
    expect(left([row("a", LIVE), row("b", LIVE)], beside([chatCard("a")]))).toEqual(["b"]);
  });

  it("a card of another app with the same id takes no row", () => {
    expect(left([row("1", LIVE)], beside([taskCard(1)]))).toEqual(["1"]);
  });

  it("NDG-2: the card of a question that got too old takes no row, also after a press", () => {
    const old = { ...chatCard("a"), kind: "agent_ask_expired" };
    for (const r of BOTH) {
      expect(left([r], beside([old]), at("chat:a", "needs_you"))).toEqual(["a"]);
      expect(left([r], beside([old], {}, { hidden: new Set(["chat:a"]) }))).toEqual(["a"]);
    }
  });

  it("b. the member just hid the card, with the card in the answer or gone from it", () => {
    const hidden = new Set(["chat:a"]);
    for (const r of BOTH) {
      expect(left([r], beside([chatCard("a")], {}, { hidden }))).toEqual([]);
      expect(left([r], beside([], {}, { hidden }))).toEqual([]);
    }
  });

  it("c. the answer names the chat as hidden, for a live run and for a parked one", () => {
    for (const r of BOTH) {
      expect(left([r, row("b")], beside([], { hidden_chats: ["chat:a"] }))).toEqual(["b"]);
      // An old answer after a failed refresh may miss a new question.
      expect(left([r], beside([], { hidden_chats: ["chat:a"] }, { error: "down" }))).toEqual(["a"]);
    }
  });
});

describe("a question never leaves the page without a reason", () => {
  it("stays with no answer, and with the source off, failed or cut", () => {
    for (const r of BOTH) {
      expect(left([r], { answer: undefined, error: null, hidden: new Set() })).toEqual(["a"]);
      for (const extra of [{ sources: {} }, { sources: { chat: "absent" } }, { sources: { chat: "failed" } }, { capped: ["chat"] }]) {
        expect(left([r], beside([], extra))).toEqual(["a"]);
      }
      expect(left([r], beside([], {}, { error: "down" }))).toEqual(["a"]);
    }
  });

  it("stays when the source reads ok and holds no card for the chat", () => {
    // A room lookup that failed, a refused thread id, or a park after the poll.
    for (const r of BOTH) expect(left([r], beside([]))).toEqual(["a"]);
  });

  it("stays while its card is in Later, as the answer or as the visit has it", () => {
    const later = { ...chatCard("a"), group: "later" };
    for (const r of BOTH) {
      expect(left([r], beside([later]))).toEqual(["a"]);
      expect(left([r], beside([chatCard("a")]), at("chat:a", "later"))).toEqual(["a"]);
      // The visit still draws the card in Needs you, so the row waits.
      expect(left([r], beside([later]), at("chat:a", "needs_you"))).toEqual([]);
    }
  });

  it("stays while its card waits behind the pill of new cards", () => {
    expect(left([row("a")], beside([chatCard("a")]), new Map())).toEqual(["a"]);
    expect(left([row("a")], beside([chatCard("a")]), at("chat:a", "needs_you"))).toEqual([]);
    // A place of a card that left the answer is no card.
    expect(left([row("a")], beside([]), at("chat:a", "needs_you"))).toEqual(["a"]);
  });
});

describe("the answer's hidden chats", () => {
  it("reads defensively", () => {
    expect(readFeedAnswer({}).hidden_chats).toEqual([]);
    for (const raw of ["chat:a", null, 3, { a: 1 }]) expect(readFeedAnswer({ hidden_chats: raw }).hidden_chats).toEqual([]);
    expect(readFeedAnswer({ hidden_chats: ["chat:a", 4, null, "tasks:1", "chat:"] }).hidden_chats).toEqual(["chat:a"]);
  });
});

describe("the page", () => {
  const feedOf = (cards: object[]): Feed => ({
    answer: answerOf(cards), loading: false, error: null, refresh: () => {}, marked: new Set(), errors: {}, act: () => {},
    hidden: new Set(), menuErrors: {}, menu: () => {}, seen: () => {},
  });
  const draw = (cards: object[], ai: ActivityRow[]) =>
    renderToStaticMarkup(createElement(FeedColumn, { feed: feedOf(cards), now: null, ai }));

  it("the column draws one question once", () => {
    const html = draw([chatCard("a")], [row("a")]);
    expect(html).toContain('data-testid="feed-card-chat:a"');
    expect(html).not.toContain('data-testid="ai-waiting"');
    // With no card for the chat, the group draws it, as before.
    const before = renderToStaticMarkup(createElement(FeedColumn, {
      feed: { ...feedOf([]), answer: answerOf([], { sources: {} }) }, now: null, ai: [row("a")],
    }));
    expect(before).toContain('data-testid="ai-waiting"');
  });

  it("WAIT-2: a card that See all hides keeps the row of its chat, and a card in view takes it", () => {
    const column = (cards: object[], refresh: boolean) =>
      renderToStaticMarkup(createElement(FeedColumn, { feed: feedOf(cards), now: null, ai: [row("a")], refresh }));
    const five = [1, 2, 3, 4, 5].map(taskCard);
    const cut = column([...five, chatCard("a")], true);
    expect(cut).toContain("See all 6");
    expect(cut).toContain('data-testid="ai-waiting"');
    // The same six cards with no cut, and the card in the first five.
    expect(column([...five, chatCard("a")], false)).not.toContain('data-testid="ai-waiting"');
    expect(column([chatCard("a"), taskCard(1)], true)).not.toContain('data-testid="ai-waiting"');
    // Past the first 20 cards, in both layouts: "Show more" cuts the card too.
    const many = Array.from({ length: 22 }, (_, n) => ({ ...taskCard(n + 1), kind: "due_today" }));
    for (const refresh of [true, false]) {
      expect(column([...many, chatCard("a")], refresh), String(refresh)).toContain('data-testid="ai-waiting"');
      expect(column([chatCard("a"), ...many], refresh), String(refresh)).not.toContain('data-testid="ai-waiting"');
    }
  });

  it("the count takes one question once", () => {
    const feed = feedOf([chatCard("a"), taskCard(1)]);
    expect(feedNeedsCount(feed.answer!, feed.marked, feed.hidden) + aiRowsBeside([row("a"), row("b", LIVE)], feed).length).toBe(3);
  });

  it("a question in Later counts once, on its row", () => {
    const feed = feedOf([{ ...chatCard("a"), group: "later" }, taskCard(1)]);
    expect(feedNeedsCount(feed.answer!, feed.marked, feed.hidden)).toBe(1);
    expect(aiRowsBeside([row("a")], feed)).toHaveLength(1);
  });

  it("both counts of the page read the rows beside the feed", () => {
    const page = readFileSync(path.join(__dirname, "MyDayPage.tsx"), "utf8");
    expect(page).toContain("const aiCount = fromFeed ? aiRowsBeside(aiWaiting, feed).length : aiWaiting.length;");
    expect(page.match(/feedNeedsCount\(feedAnswer, feed\.marked, feed\.hidden\) \+ aiCount/g)).toHaveLength(2);
    expect(page).not.toMatch(/feedNeedsCount\([^)]*\) \+ aiWaiting/);
  });
});
