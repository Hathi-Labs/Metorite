/** WAIT-2 (`chatAsk.ts`): two waiting chats differ, and the text of a model stays data. */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { cardTitle } from "./chatAsk";
import { readFeedAnswer, sourceLine } from "./feed";
import { FeedCard } from "./FeedCard";
import { newChatItems } from "./newChatItems";
import { todayBand } from "./todayBandModel";

const wire = (id: string, facts: Record<string, unknown>, over: Record<string, unknown> = {}) => ({
  signal_id: `chat:${id}`, app: "chat", kind: "agent_asks", folded: [], group: "needs_you", score: 43,
  title: "Metorite asked you a question", why: "Asked today at 09:10.", at: null,
  href: `/chat?do=open-chat&fill.session=${id}`, acts: [], facts, ...over,
});
const read = (...cards: object[]) =>
  readFeedAnswer({ cards, groups: [{ id: "needs_you", count: cards.length }], sources: { chat: "ok" }, capped: [] });

const PLAN = wire("a", { ask: "Send the plan to the team?", chat: "Quarterly plan" });
const HIRING = wire("b", { ask: "Which role comes first?", chat: "Hiring" });

describe("two waiting chats give two different rows", () => {
  const cards = read(PLAN, HIRING).cards;

  it("on My Day: the question in quotes, the chat and the time", () => {
    const html = cards.map((card) => renderToStaticMarkup(<FeedCard card={card} layout="row" nowMs={null} onAct={() => {}} />));
    expect(html[0]).toContain("“Send the plan to the team?”");
    expect(html[0]).toContain("Chat · Quarterly plan");
    expect(html[0]).toContain("Asked today at 09:10.");
    expect(html[1]).toContain("“Which role comes first?”");
    expect(html[1]).toContain("Chat · Hiring");
  });

  it("in the list of a new chat", () => {
    expect(newChatItems(read(PLAN, HIRING))!.rows.map((r) => [r.title, r.why])).toEqual([
      ["“Send the plan to the team?”", "Quarterly plan · Asked today at 09:10."],
      ["“Which role comes first?”", "Hiring · Asked today at 09:10."],
    ]);
  });
});

describe("the other lists of My Day", () => {
  it("the Do first band shows the two questions and their chats", () => {
    const items = todayBand(read(PLAN, HIRING), new Set(), new Set());
    expect(items.map((i) => [i.title, i.reason])).toEqual([
      ["“Send the plan to the team?”", "Quarterly plan · Asked today at 09:10."],
      ["“Which role comes first?”", "Hiring · Asked today at 09:10."],
    ]);
  });
});

describe("the text of a model is data", () => {
  it("draws markup as text, and a quote in it never ends ours", () => {
    const [card] = read(wire("a", { ask: 'Do it?" <img src=x> ” now', chat: "<b>x</b>" })).cards;
    expect(cardTitle(card)).toBe("“Do it?' <img src=x> ' now”");
    const html = renderToStaticMarkup(<FeedCard card={card} layout="row" nowMs={null} onAct={() => {}} />);
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<b>x");
  });

  it("keeps the fixed words with no fact, a bad fact, or an old gateway", () => {
    for (const facts of [{}, { ask: 7, chat: null }, { ask: "  " }]) {
      const [card] = read(wire("a", facts)).cards;
      expect(cardTitle(card)).toBe("Metorite asked you a question");
      expect(sourceLine(card)).toBe("Chat · Waiting for your answer");
    }
  });

  it("reads the facts of a chat card only, and no question of an old one", () => {
    const [task, old] = read(
      wire("t", { ask: "x", chat: "y" }, { signal_id: "tasks:1", app: "tasks", kind: "overdue", title: "Pay" }),
      wire("o", { ask: "x", chat: "Hiring" }, { kind: "agent_ask_expired", title: "This question is too old to answer" }),
    ).cards;
    expect([cardTitle(task), task.chat]).toEqual(["Pay", undefined]);
    expect([cardTitle(old), old.chat]).toEqual(["This question is too old to answer", "Hiring"]);
  });
});
