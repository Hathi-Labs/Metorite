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

import { aiRowsBeside, type FeedBeside } from "./aiWaiting";
import { FEED_LIMIT, feedNeedsCount, readFeedAnswer } from "./feed";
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
const left = (rows: ActivityRow[], feed: FeedBeside, placed?: ReadonlySet<string>) =>
  aiRowsBeside(rows, feed, placed).map((r) => r.threadId);

describe("the card wins", () => {
  it("a chat with a card leaves the group, and another chat stays", () => {
    expect(left([row("a", LIVE), row("b", LIVE)], beside([chatCard("a")]))).toEqual(["b"]);
  });

  it("a card of another app with the same id takes no row", () => {
    expect(left([row("1", LIVE)], beside([taskCard(1)]))).toEqual(["1"]);
  });

  it("a snooze or a dismiss does not bring the row back", () => {
    // At once, from the menu, and after the next read, which holds no card.
    expect(left([row("a", LIVE)], beside([chatCard("a")], {}, { hidden: new Set(["chat:a"]) }))).toEqual([]);
    expect(left([row("a")], beside([]))).toEqual([]);
  });
});

describe("a question never leaves the page while the feed cannot speak for it", () => {
  it("stays with no answer, with the source off, and with the source failed", () => {
    expect(left([row("a")], { answer: undefined, error: null, hidden: new Set() })).toEqual(["a"]);
    expect(left([row("a")], beside([], { sources: {} }))).toEqual(["a"]);
    for (const state of ["absent", "failed"]) expect(left([row("a")], beside([], { sources: { chat: state } }))).toEqual(["a"]);
  });

  it("stays after a cap, a full feed or a failed refresh", () => {
    expect(left([row("a")], beside([], { capped: ["chat"] }))).toEqual(["a"]);
    const full = Array.from({ length: FEED_LIMIT }, (_, n) => taskCard(n));
    expect(left([row("a")], beside(full))).toEqual(["a"]);
    expect(left([row("a")], beside([], {}, { error: "down" }))).toEqual(["a"]);
  });

  it("a live run with no card stays, because it waits now", () => {
    expect(left([row("a", LIVE)], beside([]))).toEqual(["a"]);
  });

  it("stays while its card waits behind the pill of new cards", () => {
    expect(left([row("a")], beside([chatCard("a")]), new Set())).toEqual(["a"]);
    expect(left([row("a")], beside([chatCard("a")]), new Set(["chat:a"]))).toEqual([]);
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

  it("the count takes one question once", () => {
    const feed = feedOf([chatCard("a"), taskCard(1)]);
    expect(feedNeedsCount(feed.answer!, feed.marked, feed.hidden) + aiRowsBeside([row("a"), row("b", LIVE)], feed).length).toBe(3);
  });

  it("both counts of the page read the rows beside the feed", () => {
    const page = readFileSync(path.join(__dirname, "MyDayPage.tsx"), "utf8");
    expect(page).toContain("const aiCount = fromFeed ? aiRowsBeside(aiWaiting, feed).length : aiWaiting.length;");
    expect(page.match(/feedNeedsCount\(feedAnswer, feed\.marked, feed\.hidden\) \+ aiCount/g)).toHaveLength(2);
    expect(page).not.toMatch(/feedNeedsCount\([^)]*\) \+ aiWaiting/);
  });
});
