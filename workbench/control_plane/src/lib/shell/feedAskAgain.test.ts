/**
 * NDG-2 (Metorite 7004): "Ask again" on a chat question that got too old. One
 * press sends one fixed message into the SAME chat, and nothing else sends it.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./chatFlag", () => ({ shellChatOn: () => flag.on, chatFirstOn: () => false }));
const flag = vi.hoisted(() => ({ on: true }));

import type { ChatSession } from "@/lib/sessions";

import { __resetAssistantForTests, assistantState, closeAssistant, consumeAsk } from "./assistant";
import { drawnActs, type FeedCard, readFeedAnswer, sourceLine, tapIcon } from "./feed";
import { ASK_AGAIN_FAILED, ASK_AGAIN_MESSAGE, type AskAgainDeps, resetAskedForTests, runAskAgain } from "./feedAskAgain";
import { FeedCard as Row } from "./FeedCard";
import { MENU_PENDING, type MenuOverlay, type StateItem } from "./feedState";

const raw = (fp = "00c0ffee", over: object = {}) => ({
  signal_id: "chat:t-old", app: "chat", kind: "agent_ask_expired", folded: [], group: "needs_you", score: 41,
  title: "This question is too old to answer", why: "Asked on 21 Dec at 10:30.", at: "2026-12-21T10:30:00+05:30",
  href: "/chat?do=open-chat&fill.session=t-old", state: "new", state_fp: fp,
  acts: [{ id: "ask-again", label: "Ask again", class: "A", way: "tap", act: "ask_again", act_ref: "t-old" }],
  ...over,
});
const cardOf = (fp?: string, over?: object): FeedCard => readFeedAnswer({ cards: [raw(fp, over)] }).cards[0];
const chat = (over: Partial<ChatSession> = {}): ChatSession =>
  ({ id: "t-old", agentName: "orchestrator", title: "Old", messageCount: 9, isOwner: true, participantCount: 1, ...over }) as ChatSession;

function rig(found: ChatSession | null = chat()) {
  let overlay: MenuOverlay = new Map();
  const posts: StateItem[][] = [];
  const toasts: string[] = [];
  const reread = vi.fn();
  const deps: AskAgainDeps = {
    overlay: (change) => { overlay = change(overlay); },
    toast: (t) => { toasts.push(t.title); },
    post: async (items) => { posts.push(items); return 200; },
    reread,
    now: () => 1000,
    find: async () => found,
  };
  return { deps, posts, toasts, reread, at: () => overlay.get("chat:t-old") };
}
const settle = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  flag.on = true;
  __resetAssistantForTests();
  resetAskedForTests();
});

describe("the press", () => {
  it("opens the same chat with the one fixed message, and then the card is dismissed", async () => {
    const r = rig();
    const card = cardOf();
    expect(await runAskAgain(card, card.acts[0], r.deps)).toBe("asked");
    const s = assistantState();
    expect([s.open, s.sessionId, s.ask?.text, s.ask?.joinOnly, s.ask?.typed]).toEqual([true, "t-old", ASK_AGAIN_MESSAGE, true, undefined]);
    // Until the chat sends the words, nothing is dismissed and the card is hidden.
    expect([r.posts, r.at()]).toEqual([[], MENU_PENDING]);
    consumeAsk(s.ask!.seq, "sent");
    await settle();
    expect(r.posts).toEqual([[{ signal_id: "chat:t-old", state_fp: "00c0ffee", kind: "agent_ask_expired", action: "dismiss", until: null }]]);
    expect([r.at(), r.reread.mock.calls.length, r.toasts]).toEqual([1000, 1, []]);
  });

  it("a second press sends nothing: before the send, after it, and from the other list", async () => {
    const r = rig();
    const other = rig();
    const card = cardOf();
    const first = runAskAgain(card, card.acts[0], r.deps);
    expect(await runAskAgain(card, card.acts[0], r.deps)).toBe("blocked");
    expect(r.at()).toBe(MENU_PENDING); // the block does not end the first hide
    await first;
    const seq = assistantState().ask!.seq;
    consumeAsk(seq, "sent");
    await settle();
    expect(await runAskAgain(cardOf(), card.acts[0], other.deps)).toBe("blocked");
    expect([assistantState().ask, other.at(), other.posts]).toEqual([null, 1000, []]);
  });

  it("a NEW question of the same chat can be asked again", async () => {
    const r = rig();
    await runAskAgain(cardOf(), cardOf().acts[0], r.deps);
    consumeAsk(assistantState().ask!.seq, "sent");
    await settle();
    expect(await runAskAgain(cardOf("11c0ffee"), cardOf().acts[0], r.deps)).toBe("asked");
    expect(assistantState().ask?.text).toBe(ASK_AGAIN_MESSAGE);
  });

  it.each([
    ["a chat that is gone", null],
    ["a room", chat({ participantCount: 2 })],
    ["a chat of another member", chat({ isOwner: false })],
    ["an archived chat", chat({ archivedAt: "2026-12-20T00:00:00Z" })],
  ])("%s opens nothing, says so, and keeps the card", async (_, found) => {
    const r = rig(found);
    expect(await runAskAgain(cardOf(), cardOf().acts[0], r.deps)).toBe("failed");
    expect([assistantState().open, assistantState().ask, r.at(), r.posts, r.toasts]).toEqual([false, null, undefined, [], [ASK_AGAIN_FAILED]]);
    // And the member can try again.
    expect(await runAskAgain(cardOf(), cardOf().acts[0], rig().deps)).toBe("asked");
  });

  it("words that no chat took bring the card back", async () => {
    const r = rig();
    await runAskAgain(cardOf(), cardOf().acts[0], r.deps);
    closeAssistant();
    await settle();
    expect([r.at(), r.posts, r.toasts]).toEqual([undefined, [], [ASK_AGAIN_FAILED]]);
  });

  it("a send that the server refuses later restores the card, after its dismiss", async () => {
    const r = rig();
    await runAskAgain(cardOf(), cardOf().acts[0], r.deps);
    const seq = assistantState().ask!.seq;
    consumeAsk(seq, "sent");
    consumeAsk(seq, "kept");
    await settle();
    expect(r.posts.map((p) => p[0].action)).toEqual(["dismiss", "restore"]);
    expect([r.at(), r.toasts]).toEqual([undefined, []]);
  });
});

describe("what the card says and draws", () => {
  it("one act, its icon and its source line", () => {
    const card = cardOf();
    expect(drawnActs(card).map((a) => a.label)).toEqual(["Ask again"]);
    expect(tapIcon(card.acts[0])).toBe("RefreshCw");
    expect(sourceLine(card)).toBe("Chat · No answer in time");
  });

  it("a phone row draws the words of Ask again on a line of its own, and of no other act", () => {
    const draw = (card: FeedCard) => {
      const html = renderToStaticMarkup(createElement(Row, { card, nowMs: null, onAct: () => {}, onMenu: () => {}, layout: "row" }));
      const button = /<button(?=[^>]*data-feed-quick-act="")[^>]*>(.*?)<\/button>/.exec(html)?.[1] ?? "";
      return { button, line: /<div class="([^"]*)" data-feed-phone-acts="">/.exec(html)?.[1] ?? "" };
    };
    const again = draw(cardOf());
    expect(again.button).toContain("Ask again");
    expect(again.line).toMatch(/sm:hidden.*basis-full/);
    const done = draw(cardOf("00c0ffee", {
      signal_id: "tasks:p1", app: "tasks", kind: "overdue", source: "tasks",
      acts: [{ id: "done", label: "Done", class: "A", way: "tap", act: "done", act_ref: "p1" }],
    }));
    expect(done.button).toContain("<svg");
    expect(done.button).not.toContain("Done");
    expect(done.line).not.toContain("basis-full");
  });

  it("no act without the one assistant, or with no chat named", () => {
    expect(drawnActs(cardOf("00c0ffee", { acts: [{ ...raw().acts[0], act_ref: null }] }))).toEqual([]);
    flag.on = false;
    expect(drawnActs(cardOf())).toEqual([]);
  });
});

describe("it needs a press", () => {
  it("only the two buttons call it, so a load, a reload and Back send nothing", () => {
    const dir = path.resolve(__dirname);
    const users = readdirSync(dir, { recursive: true, encoding: "utf8" })
      .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f) && f !== "feedAskAgain.ts")
      .filter((f) => readFileSync(path.join(dir, f), "utf8").includes("runAskAgain("));
    expect(users.sort()).toEqual(["FeedCard.tsx", "NewChatItemsList.tsx"]);
    // The words go nowhere but through the store of the page, never in an address.
    const src = readFileSync(path.join(dir, "feedAskAgain.ts"), "utf8");
    expect(src).not.toMatch(/router|location|searchParams|useEffect|fetch\(/);
  });
});
