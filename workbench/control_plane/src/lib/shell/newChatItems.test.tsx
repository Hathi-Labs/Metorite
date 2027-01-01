/**
 * The open items in the empty state of a new chat (NDG-1,
 * `proactive_reach.md` §19.2). The runner has no DOM, so this reads the drawn
 * list, the pure rules and the source of the chat.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { readFeedAnswer } from "./feed";
import NewChatItemsList from "./NewChatItemsList";
import { listedAsRoom, newChatItems, newChatItemsPending, newChatItemsWanted, newChatRowAct } from "./newChatItems";
import { newChatItemsOn } from "./shellPrefs";
import { offerState } from "@/components/profile/InterviewOffer";

const card = (id: string, over: Record<string, unknown> = {}) => ({
  signal_id: `tasks:${id}`,
  app: "tasks",
  kind: "overdue",
  group: "needs_you",
  title: `Task ${id}`,
  why: "Due yesterday.",
  href: `/projects?task=${id}`,
  acts: [],
  ...over,
});

const question = card("q", {
  signal_id: "chat:t-9",
  app: "chat",
  kind: "agent_asks",
  title: "Mira asked you a question",
  href: "/chat?do=open-chat&fill.session=t-9",
});

const answer = (...cards: unknown[]) => readFeedAnswer({ cards });

const draw = (a: ReturnType<typeof answer> | undefined) =>
  renderToStaticMarkup(<NewChatItemsList items={newChatItems(a)} />);

const EMPTY_CHAT = { flagOn: true, isOrchestrator: true, isRoom: false, loadingHistory: false, messageCount: 0 };

describe("rule 1: the count and at most 3 rows of Needs you", () => {
  it("counts the whole group, draws 3, and skips the other groups", () => {
    const a = answer(card("now", { group: "now" }), card("1"), card("2"), card("3"), card("4"), card("f", { group: "fyi" }));
    const items = newChatItems(a)!;
    expect(items.count).toBe(4);
    expect(items.rows.map((r) => r.title)).toEqual(["Task 1", "Task 2", "Task 3"]);
    const html = draw(a);
    expect(html).toContain('data-new-chat-count="">4<');
    expect(html.match(/<li/g)).toHaveLength(3);
    expect(html).not.toContain("Task 4");
    expect(html).not.toContain("Task now");
  });
});

describe("the order of the list", () => {
  it("a chat question at position 24 is row 1, and the count does not change", () => {
    const tasks = Array.from({ length: 23 }, (_, i) => card(String(i + 1)));
    const items = newChatItems(answer(...tasks, question))!;
    expect(items.count).toBe(24);
    expect(items.rows.map((r) => r.signalId)).toEqual(["chat:t-9", "tasks:1", "tasks:2"]);
  });

  it("keeps the order of the feed inside each part", () => {
    const second = card("q2", { ...question, signal_id: "chat:t-2" });
    const items = newChatItems(answer(card("1"), question, card("2"), second))!;
    expect(items.rows.map((r) => r.signalId)).toEqual(["chat:t-9", "chat:t-2", "tasks:1"]);
  });
});

describe("the offer, the list and the pills", () => {
  const read = (data: unknown, error: string | null = null) => ({ data: data as never, error });
  const ask = { hidden: false, profileOn: "on" as const, messageCount: 0, isOrchestrator: true, isRoom: false };
  const chat = () => readFileSync(path.join(__dirname, "../../components/AgentChat.tsx"), "utf8");

  it("the offer draws, so the list waits", () => {
    expect(offerState({ ...ask, read: read({ learning: true }) })).toBe("shows");
    expect(chat()).toContain('interviewOffer.state === "none"');
  });

  it("the list waits while a read is out, and draws once the offer is answered", () => {
    expect(offerState({ ...ask, profileOn: "pending", read: read(undefined) })).toBe("pending");
    expect(offerState({ ...ask, read: read(undefined) })).toBe("pending");
    expect(offerState({ ...ask, hidden: true, read: read({ learning: true }) })).toBe("none");
    expect(offerState({ ...ask, read: read({ learning: true, interview: { started_at: "x" } }) })).toBe("none");
    expect(offerState({ ...ask, profileOn: "off", read: read(undefined) })).toBe("none");
    expect(offerState({ ...ask, read: read(undefined, "down") })).toBe("none");
  });

  it("a new chat keeps its top, and does not stick to the bottom", () => {
    expect(chat()).toContain('newItemsFeedWanted ? "justify-end-safe" : "justify-end"');
    expect(chat()).toContain("getNearBottom: () => !keepTopRef.current && isNearBottomRef.current");
    expect(chat()).toContain("if (!keepTopRef.current && isNearBottomRef.current)");
    expect(chat()).toContain("if (keepTopRef.current && !newItemsFeedWanted) isNearBottomRef.current = true;");
    expect(chat()).toContain("showScrollBtn && !newItemsFeedWanted");
    expect(chat()).toContain("if (newItemsFeedWanted && threadRef.current) threadRef.current.scrollTop = 0;");
  });

  it("the pills draw only with no list, and never under the Get to know me card", () => {
    expect(chat()).toMatch(/\{!openItems && !openItemsPending && !pillsGiveWay && \(\s*<SuggestionPills\s+suggestions=\{starters\}/);
    // Only with the flag on, so an organization with the flag off keeps its pills.
    expect(chat()).toContain('const pillsGiveWay = newItemsFeedWanted && interviewOffer.state === "shows";');
  });

  it("the pills wait while a read may still bring the list, so nothing moves under a pointer", () => {
    const out = { data: undefined, error: null };
    const none = { data: { cards: [] }, error: null };
    const pending = (o: Partial<Parameters<typeof newChatItemsPending>[0]>) =>
      newChatItemsPending({ wanted: true, offer: "none", feed: out, ...o });
    expect(pending({})).toBe(true);
    expect(pending({ offer: "pending", feed: none })).toBe(true);
    expect(pending({ feed: none })).toBe(false);
    expect(pending({ feed: { data: undefined, error: "down" } })).toBe(false);
    expect(pending({ offer: "shows" })).toBe(false);
    // Flag off, a room or a chat with a message: the pills draw at once, as before.
    expect(pending({ wanted: false, offer: "pending" })).toBe(false);
    expect(chat()).toContain("wanted: newItemsFeedWanted && !isRoom, offer: interviewOffer.state, feed: starterFeed,");
  });

  it("the dock names the page it stands over, and none under the phone strip", () => {
    const dock = readFileSync(path.join(__dirname, "AssistantDock.tsx"), "utf8");
    expect(dock).toContain("over={strip ? null : pathname}");
  });

  it("the list reads again on focus and when the dock comes back", () => {
    expect(chat()).toContain("{ revalidateOnFocus: newItemsFeedWanted }");
    expect(chat()).toContain("useReadOnShow(visible ? over : null, newItemsFeedWanted, starterFeed.refresh);");
  });

  it("a chat question says its reason at each width, and another card on a phone only", () => {
    const why = (html: string) => /<span class="([^"]*)">(?:Asked|Due)/.exec(html)![1];
    expect(why(draw(answer({ ...question, why: "Asked at 09:10." })))).not.toContain("sm:hidden");
    expect(why(draw(answer(card("1"))))).toContain("sm:hidden");
  });
});

describe("rule 2: where a row goes", () => {
  it("a chat question carries its chat, and its link opens that chat", () => {
    const [row] = newChatItems(answer(question))!.rows;
    expect(row.sessionId).toBe("t-9");
    expect(draw(answer(question))).toContain('href="/chat?do=open-chat&amp;fill.session=t-9"');
  });

  it("with the one assistant, a chat question opens in place, and another item stays a link", () => {
    const [q] = newChatItems(answer(question))!.rows;
    const [task] = newChatItems(answer(card("1")))!.rows;
    expect(newChatRowAct(q, true)).toEqual({ open: "t-9" });
    expect(newChatRowAct(q, false)).toEqual({ href: "/chat?do=open-chat&fill.session=t-9" });
    for (const one of [true, false]) expect(newChatRowAct(task, one)).toEqual({ href: "/projects?task=1" });
    expect(newChatRowAct({ href: "", sessionId: null, signalId: "tasks:1" }, true)).toBeNull();
  });

  it("only a chat question opens a chat, also when another card links to one", () => {
    const talk = card("m", { app: "chat", kind: "mention", href: "/chat?do=open-chat&fill.session=t-7" });
    const [row] = newChatItems(answer(talk))!.rows;
    expect(row.sessionId).toBeNull();
    expect(newChatRowAct(row, true)).toEqual({ href: "/chat?do=open-chat&fill.session=t-7" });
  });

  it("another item opens its source", () => {
    const [row] = newChatItems(answer(card("1")))!.rows;
    expect(row.sessionId).toBeNull();
    expect(draw(answer(card("1")))).toContain('href="/projects?task=1"');
  });

  it("a card with no door opens its link act, and never an address outside the app", () => {
    const acts = [{ id: "o", label: "Open", way: "open", href: "/crm?deal=2" }];
    expect(newChatItems(answer(card("1", { href: "", acts })))!.rows[0].href).toBe("/crm?deal=2");
    expect(newChatItems(answer(card("1", { href: "https://evil.example" })))!.rows[0].href).toBe("");
  });
});

describe("a room draws no list", () => {
  it("the chat list names a room: another owner, a second member, or the whole company", () => {
    const own = { id: "a", isOwner: true, participantCount: 1, visibility: "private" as const };
    expect(listedAsRoom([own], "a")).toBe(false);
    expect(listedAsRoom([{ id: "a" }], "a")).toBe(false);
    expect(listedAsRoom([{ ...own, isOwner: false }], "a")).toBe(true);
    expect(listedAsRoom([{ ...own, participantCount: 2 }], "a")).toBe(true);
    expect(listedAsRoom([{ ...own, visibility: "org" }], "a")).toBe(true);
    // Another chat of the list says nothing, and a chat not listed yet is new.
    expect(listedAsRoom([{ ...own, participantCount: 2 }], "b")).toBe(false);
    expect(listedAsRoom([], "a")).toBe(false);
  });

  it("the chat asks the chat list before the feed read, and the room read at the draw", () => {
    const chat = readFileSync(path.join(__dirname, "../../components/AgentChat.tsx"), "utf8");
    expect(chat).toContain("isRoom: newChatItemsFlag && messages.length === 0 && listedAsRoom(getSessions(), sessionId),");
    expect(chat).toContain('const openItems = newItemsFeedWanted && !isRoom && interviewOffer.state === "none"');
  });
});

describe("rule 3: the list goes at the first message", () => {
  it("is wanted in an empty chat only", () => {
    expect(newChatItemsWanted(EMPTY_CHAT)).toBe(true);
    expect(newChatItemsWanted({ ...EMPTY_CHAT, messageCount: 1 })).toBe(false);
    expect(newChatItemsWanted({ ...EMPTY_CHAT, loadingHistory: true })).toBe(false);
    expect(newChatItemsWanted({ ...EMPTY_CHAT, isOrchestrator: false })).toBe(false);
    expect(newChatItemsWanted({ ...EMPTY_CHAT, isRoom: true })).toBe(false);
  });

  it("the chat draws it once, inside the empty state, and reads the feed once", () => {
    const chat = readFileSync(path.join(__dirname, "../../components/AgentChat.tsx"), "utf8");
    const mounts = chat.split("<NewChatItemsList");
    expect(mounts).toHaveLength(2);
    const before = mounts[0];
    // The mount sits after the empty-state test and before the message list.
    expect(before.lastIndexOf("!loadingHistory && messages.length === 0 && (")).toBeGreaterThan(-1);
    expect(before.indexOf("{visibleMessages.map((msg")).toBe(-1);
    expect(chat.match(/fetchFeed\(/g)).toHaveLength(1);
  });
});

describe("rule 4: with nothing to say, the empty state is as before", () => {
  it("draws nothing with no open item, a slow read or a failed read", () => {
    expect(draw(answer())).toBe("");
    expect(draw(answer(card("1", { group: "fyi" })))).toBe("");
    expect(draw(undefined)).toBe("");
  });

  it("the chat gives the switch of the server to the rule", () => {
    const chat = readFileSync(path.join(__dirname, "../../components/AgentChat.tsx"), "utf8");
    expect(chat).toContain("const newChatItemsFlag = useNewChatItemsOn();");
    expect(chat).toMatch(/newChatItemsWanted\(\{\s*flagOn: newChatItemsFlag,/);
  });

  it("is off unless the server says the flag is on", () => {
    expect(newChatItemsWanted({ ...EMPTY_CHAT, flagOn: false })).toBe(false);
    expect(newChatItemsOn({ new_chat_items: true })).toBe(true);
    for (const body of [null, {}, { new_chat_items: false }, { new_chat_items: "true" }]) {
      expect(newChatItemsOn(body)).toBe(false);
    }
  });
});
