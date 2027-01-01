/**
 * NDG-4 (task 7006, `proactive_reach.md` §19.1): "Open chat" of a "Needs you"
 * item, and the item in its own chat. Each test names the case that breaks it.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { readFeedAnswer } from "./feed";
import { type Feed, FeedCard, phoneMenuItems } from "./FeedCard";
import { isItemRow, ItemChatCardView } from "./ItemChatCard";
import { ITEM_GONE, ITEM_RETRY, chatOpens, OPEN_CHAT_LABEL, openItemChat, type Place, plainPress } from "./itemChat";
import { newChatItems, newChatRowAct } from "./newChatItems";

const ROW = `item-${"a".repeat(32)}`;
const raw = (over: Record<string, unknown> = {}) => ({
  signal_id: "tasks:t-1", app: "tasks", kind: "due_today", folded: [], group: "needs_you", score: 1,
  title: "Send the plan", why: "Due today.", at: null, href: "/tasks?task=t-1", state: "seen", state_fp: "00c0ffee",
  acts: [{ id: "done", label: "Done", way: "tap", act: "done", act_ref: "t-1", href: null }], facts: {},
  open_chat: true, chat_row: ROW, ...over,
});
const answerOf = (...cards: object[]) => readFeedAnswer({ cards, groups: [], needs: null, sources: {}, capped: [] });
const feedOf = (cards: object[], over: Partial<Feed> = {}): Feed => ({
  answer: answerOf(...cards), loading: false, error: null, refresh: () => {}, marked: new Set(), errors: {},
  act: () => {}, hidden: new Set(), menuErrors: {}, menu: () => {}, seen: () => {}, ...over,
});
const inChat = (feed: Feed) => renderToStaticMarkup(createElement(ItemChatCardView, { rowId: ROW, feed }));

const HERE: Place = { page: "/", chat: null, open: true, fresh: 1 };

describe("the marks of the server", () => {
  it("reads the two marks, and drops a value of another shape", () => {
    expect(answerOf(raw()).cards[0]).toMatchObject({ openChat: true, chatRow: ROW });
    const bad = answerOf(raw({ open_chat: "yes", chat_row: "item-x" })).cards[0];
    expect("openChat" in bad || "chatRow" in bad).toBe(false);
  });

  it("knows the first message of an item chat by its id alone", () => {
    expect(isItemRow(ROW)).toBe(true);
    for (const id of ["item-1", "msg-1", `closed-${"a".repeat(32)}`, `${ROW}0`]) expect(isItemRow(id), id).toBe(false);
  });
});

describe("the act on My Day", () => {
  const draw = (over: Record<string, unknown> = {}, onOpenChat: (() => void) | undefined = () => {}) =>
    renderToStaticMarkup(createElement(FeedCard, {
      card: answerOf(raw(over)).cards[0], nowMs: null, layout: "row", onAct: () => {}, onOpenChat,
    }));

  it("draws on a card with the mark, and on no other card", () => {
    expect(draw()).toContain(`aria-label="${OPEN_CHAT_LABEL}: Send the plan"`);
    expect(draw({ open_chat: undefined })).not.toContain("data-feed-open-chat");
  });

  it("a chat question keeps its one Open chat", () => {
    const link = { id: "open-chat", label: "Open chat", way: "open", act: null, act_ref: null, href: "/chat?do=open-chat&fill.session=t" };
    const html = draw({ signal_id: "chat:t", app: "chat", kind: "agent_asks", acts: [link], chat_row: undefined });
    expect(html).not.toContain("data-feed-open-chat");
    expect(html.match(/>Open chat</g)).toHaveLength(1);
  });

  it("a phone has it in the menu, once", () => {
    const open = vi.fn();
    const go = vi.fn();
    const card = answerOf(raw()).cards[0];
    const pick = (acts: typeof card.acts) =>
      phoneMenuItems(card, acts, () => {}, go, undefined, () => false, undefined, open).filter((i) => i.kind === "item" && i.label === OPEN_CHAT_LABEL);
    const own = { ...card.acts[0], id: "open-chat", label: OPEN_CHAT_LABEL, way: "open" as const, href: "/chat" };
    for (const acts of [[], [own]]) {
      const found = pick(acts);
      expect(found).toHaveLength(1);
      if (found[0].kind === "item") found[0].onSelect?.();
    }
    expect(open).toHaveBeenCalledTimes(2);
    expect(go).not.toHaveBeenCalled();
  });

  it("a press for a new tab stays a link", () => {
    const e = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };
    expect(plainPress(e)).toBe(true);
    expect(plainPress({ ...e, ctrlKey: true })).toBe(false);
    expect(plainPress({ ...e, button: 1 })).toBe(false);
  });
});

describe("opening the chat", () => {
  const reply = (status: number, body: unknown = {}) => async () => new Response(JSON.stringify(body), { status });
  const deps = (ask: () => Promise<Response>, over: object = {}) => ({
    ask, toast: vi.fn(), open: vi.fn(() => null), go: vi.fn(), reread: vi.fn(), find: async () => ({}), oneAssistant: () => true, place: () => HERE, ...over,
  });

  it("opens beside the page with the one assistant, and by link without it", async () => {
    const answer = { session_id: "c-1", href: "/chat?do=open-chat&fill.session=c-1" };
    const one = deps(reply(200, answer));
    expect(await openItemChat("tasks:1", one)).toBe("opened");
    expect(one.open).toHaveBeenCalledWith({ sessionId: "c-1" });
    expect(one.go).not.toHaveBeenCalled();
    const off = deps(reply(200, answer), { oneAssistant: () => false });
    await openItemChat("tasks:1", off);
    expect(off.open).not.toHaveBeenCalled();
    expect(off.go).toHaveBeenCalledWith(answer.href);
  });

  it("never follows a link of another site", async () => {
    const d = deps(reply(200, { session_id: null, href: "https://evil.example/x" }));
    expect(await openItemChat("tasks:1", d)).toBe("retry");
    expect(d.go).not.toHaveBeenCalled();
  });

  it("a closed item says so and reads the feed again, and a fault asks for a retry", async () => {
    const gone = deps(reply(404));
    expect(await openItemChat("tasks:1", gone)).toBe("gone");
    expect(gone.toast.mock.calls[0][0].title).toBe(ITEM_GONE);
    expect(gone.reread).toHaveBeenCalledOnce();
    const lost = deps(async () => { throw new TypeError("offline"); });
    for (const d of [deps(reply(503)), lost, deps(reply(200, { session_id: "c" }), { find: async () => null })]) {
      expect(await openItemChat("tasks:1", d)).toBe("retry");
      expect(d.toast.mock.calls[0][0].title).toBe(ITEM_RETRY);
      expect(d.reread).not.toHaveBeenCalled();
    }
  });

  it("two presses make one request, and a later press works again", async () => {
    let answer: (r: Response) => void = () => {};
    const ask = vi.fn(() => new Promise<Response>((r) => { answer = r; }));
    const first = openItemChat("tasks:1", deps(ask));
    expect(await openItemChat("tasks:1", deps(ask))).toBe("blocked");
    expect(chatOpens("tasks:1")).toBe(true);
    answer(new Response("{}", { status: 503 }));
    await first;
    expect(chatOpens("tasks:1")).toBe(false);
    expect(ask).toHaveBeenCalledOnce();
    expect(await openItemChat("tasks:1", deps(reply(404)))).toBe("gone");
  });
});

describe("a late answer", () => {
  const ok = () => new Response(JSON.stringify({ session_id: "c-1", href: "/chat" }));
  const start = (id: string, over: object = {}) => {
    let answer: (r: Response) => void = () => {};
    const open = vi.fn(() => null);
    const toast = vi.fn();
    const done = openItemChat(id, {
      ask: () => new Promise<Response>((r) => { answer = r; }), toast, open, find: async () => ({}), oneAssistant: () => true, ...over,
    });
    return { open, toast, done, answer: () => answer(ok()) };
  };

  it("does not replace the page or the chat that the member chose since", async () => {
    const moves: Partial<Place>[] = [{ page: "/email" }, { chat: "other" }, { open: false }, { fresh: 2 }];
    for (const next of moves) {
      let at = HERE;
      const late = start("tasks:1", { place: () => at });
      at = { ...HERE, ...next };
      late.answer();
      expect(await late.done).toBe("left");
      expect(late.open).not.toHaveBeenCalled();
      expect(late.toast).not.toHaveBeenCalled();
    }
  });

  it("the newest press wins", async () => {
    const old = start("tasks:1");
    const last = start("tasks:2");
    last.answer();
    old.answer();
    expect(await last.done).toBe("opened");
    expect(await old.done).toBe("left");
  });
});

describe("the item in its own chat", () => {
  it("shows the card of this chat, with the source and the acts", () => {
    const html = inChat(feedOf([raw({ signal_id: "tasks:t-2", title: "Another item", chat_row: `item-${"b".repeat(32)}` }), raw()]));
    expect(html).toContain('href="/tasks?task=t-1"');
    expect(html).toContain('aria-label="Done: Send the plan"');
    expect(html).not.toContain("Another item");
  });

  it("an act on My Day closes it here: the needs row is one store", () => {
    const row = answerOf(raw()).cards[0];
    expect(row.acts[0].act_ref).toBe("t-1");
    const html = inChat(feedOf([raw()], { marked: new Set(["tasks:t-1"]) }));
    expect(html).toContain("This item is closed.");
    expect(html).not.toContain("Done");
  });

  it("an item that is not in the feed draws nothing, and claims nothing", () => {
    expect(inChat(feedOf([]))).toBe("");
    expect(inChat(feedOf([], { answer: undefined, loading: true }))).toBe("");
  });
});

describe("the list of a new chat", () => {
  it("a row opens the chat of its item, and its source with the mark off", () => {
    const row = (over = {}) => newChatItems(answerOf(raw(over)))!.rows[0];
    expect(newChatRowAct(row(), true)).toEqual({ item: "tasks:t-1" });
    expect(newChatRowAct(row(), false)).toEqual({ href: "/tasks?task=t-1" });
    expect(newChatRowAct(row({ open_chat: undefined }), true)).toEqual({ href: "/tasks?task=t-1" });
  });
});
