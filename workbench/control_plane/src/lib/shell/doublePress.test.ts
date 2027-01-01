/**
 * Two presses on the real Done buttons of My Day (task 6714).
 *
 * The first press takes its row off the list, and the next row moves up under
 * the pointer. The second press of a double click then landed on that row and
 * completed it. Each case draws two rows, presses the Done of the first, and
 * then presses the Done of the second on the SAME spot.
 *
 * The runner has no DOM, so a mock of `Button` keeps the props of each button.
 *
 * A pick in a menu counts as the first press too: the menu closes, and the
 * second tap lands on the row that was under it.
 *
 * Mutations, each one red here: take the note out of `pickItem`, or take
 * `isSecondPress` out of one button of
 * `FeedCard`, `NeedsYouCard`, `ReminderActs`, `NextActionsCard` or
 * `TeamChatsCard` ("Not needed", task 6908), or `NewChatItemsList` ("Ask again").
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement, Fragment, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

type Click = (e: unknown) => void;
const drawn = vi.hoisted(() => [] as Array<{ onClick?: (e: unknown) => void; "aria-label"?: string }>);
const done = vi.hoisted(() => vi.fn());
vi.mock("@/components/ui/Button", () => ({
  default: (props: { onClick?: Click }) => {
    drawn.push(props);
    return null;
  },
}));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: () => ({ data: [{ id: "a", title: "A" }, { id: "b", title: "B" }], loading: false, refresh: () => {} }),
}));
vi.mock("@/app/tasks/lib/completeFromHome", async (orig) => ({
  ...(await orig<typeof import("@/app/tasks/lib/completeFromHome")>()),
  markDoneFromHome: done,
}));
vi.mock("./reminderActions", async (orig) => ({
  ...(await orig<typeof import("./reminderActions")>()),
  useReminderActions: () => ({ pending: new Set(), done, snooze: () => {} }),
}));

vi.mock("./chatFlag", () => ({ shellChatOn: () => true, chatFirstOn: () => false }));
vi.mock("./feedAskAgain", () => ({ runAskAgain: done }));

import { pickItem } from "@/components/ContextMenu";
import NextActionsCard from "@/app/tasks/components/NextActionsCard";

import { readFeedAnswer } from "./feed";
import { FeedCard } from "./FeedCard";
import type { NeedsItem } from "./needs";
import { newChatItems } from "./newChatItems";
import NewChatItemsList from "./NewChatItemsList";
import { NeedsList, type NeedsYou } from "./NeedsYouCard";
import type { ActRow } from "./reminderActions";
import ReminderActs from "./ReminderActs";
import { TeamChatsView } from "./TeamChatsCard";
import type { TeamChatItem } from "./teamChatItems";

let clock = 10_000;
beforeEach(() => {
  done.mockClear();
  clock += 10_000;
});

const press = (after: number, over: object = {}) => ({
  detail: 1,
  clientX: 300,
  clientY: 200,
  timeStamp: clock + after,
  currentTarget: null,
  stopPropagation: () => {},
  ...over,
});

/** The click handlers of the drawn buttons whose name matches, in order. */
function buttons(el: ReactElement, name: RegExp): Click[] {
  drawn.length = 0;
  renderToStaticMarkup(el);
  return drawn.filter((b) => name.test(b["aria-label"] ?? "")).map((b) => b.onClick!);
}

const needsItem = (id: string, act: "done" | "read"): NeedsItem => ({
  id: `tasks:${id}`,
  app: "tasks",
  kind: "overdue",
  title: id,
  detail: null,
  href: `/projects?task=${id}`,
  at: null,
  act,
  act_ref: id,
});
const needsList = (act: "done" | "read") =>
  createElement(NeedsList, {
    now: null,
    needs: {
      items: [needsItem("a", act), needsItem("b", act)],
      sources: {},
      errors: {},
      act: done,
      refresh: () => {},
    } as unknown as NeedsYou,
  });

const reminder = (id: string): ActRow => ({ id, key: `reminders:${id}`, title: id, phase: "fired", at: null, atMs: null });

const feedRows = (layout: "row" | undefined) =>
  createElement(
    Fragment,
    null,
    ...readFeedAnswer({
      cards: ["a", "b"].map((id) => ({
        signal_id: `tasks:${id}`,
        app: "tasks",
        source: "tasks",
        kind: "overdue",
        folded: [],
        group: "now",
        score: 50,
        title: id,
        why: null,
        at: null,
        href: `/projects?task=${id}`,
        acts: [{ id: "done", label: "Done", way: "tap", act: "done", act_ref: id }],
      })),
    }).cards.map((card) =>
      createElement(FeedCard, { key: card.signal_id, card, nowMs: null, onAct: done, ...(layout ? { layout } : {}) }),
    ),
  );

const chatItem = (id: string): TeamChatItem => ({
  id, kind: "promise", label: id, due_on: null, sent_at: "2026-12-10T10:00:00Z",
  sender: "Arun", body: id, chat_id: "c", chat_title: "Dispatch", message_id: id,
});
const teamChats = () =>
  createElement(TeamChatsView, {
    items: [chatItem("a"), chatItem("b")],
    made: {},
    errors: {},
    now: null,
    onTask: () => {},
    onNotNeeded: done,
  });

const oldQuestions = () =>
  createElement(NewChatItemsList, {
    items: newChatItems(readFeedAnswer({
      cards: ["a", "b"].map((id) => ({
        signal_id: `chat:${id}`, app: "chat", kind: "agent_ask_expired", folded: [], group: "needs_you",
        title: id, why: null, at: null, href: `/chat?do=open-chat&fill.session=${id}`,
        acts: [{ id: "ask-again", label: "Ask again", way: "tap", act: "ask_again", act_ref: id }],
      })),
    })),
  });

/** One drawn form of a row's Done: how many the row draws, and which one. */
const surfaces: [string, () => Click[]][] = [
  ["My tasks", () => buttons(createElement(NextActionsCard, { enabled: true, needs: [], needsSettled: true }), /^Complete /)],
  ["Needs you, Done", () => buttons(needsList("done"), /^Mark . done$/)],
  ["Needs you, Mark read", () => buttons(needsList("read"), /^Mark . read$/)],
  [
    "a reminder",
    () =>
      buttons(
        createElement(
          Fragment,
          null,
          ...["a", "b"].map((id) => createElement(ReminderActs, { key: id, row: reminder(id), refresh: () => {} })),
        ),
        /^Mark . done$/,
      ),
  ],
  // A feed row draws its Done twice: one for a phone, then one from `sm`.
  ["a feed row on a phone", () => buttons(feedRows("row"), /^Done: /).filter((_, i) => i % 2 === 0)],
  ["a feed row on a wide page", () => buttons(feedRows("row"), /^Done: /).filter((_, i) => i % 2 === 1)],
  ["a feed card", () => buttons(feedRows(undefined), /^Done: /)],
  ["an old question in a new chat, Ask again", () => buttons(oldQuestions(), /^Ask again: /)],
  ["a team chat item, Not needed", () => buttons(teamChats(), /^Not needed: /)],
];

describe.each(surfaces)("the button of %s", (_name, draw) => {
  it("acts once for a double press on one spot", () => {
    const acts = draw();
    expect(acts).toHaveLength(2);
    acts[0](press(0));
    // A double tap, or a double click that the browser counts anew on a new row.
    acts[1](press(200));
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("acts once when the browser counts the double click", () => {
    const acts = draw();
    acts[0](press(0));
    acts[1](press(200, { detail: 2, clientY: 240 }));
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("acts on each row for steady presses, a press on another row, and the keyboard", () => {
    const acts = draw();
    acts[0](press(0));
    acts[1](press(800));
    expect(done).toHaveBeenCalledTimes(2);
    acts[0](press(2000));
    acts[1](press(2200, { clientY: 244 }));
    expect(done).toHaveBeenCalledTimes(4);
    acts[0](press(2300, { detail: 0, clientX: 0, clientY: 0 }));
    acts[1](press(2400, { detail: 0, clientX: 0, clientY: 0 }));
    expect(done).toHaveBeenCalledTimes(6);
  });
});

describe("a pick in the menu of a feed row on a phone", () => {
  it("runs, and its second tap does not reach the Done under the menu", () => {
    const [under] = buttons(feedRows("row"), /^Done: /);
    const pick = vi.fn();
    const close = vi.fn();
    pickItem(press(0), { onSelect: pick }, close);
    under(press(200));
    expect(pick).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalledTimes(1);
    expect(done).not.toHaveBeenCalled();
    under(press(900));
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("runs at once after the tap that opened the menu", () => {
    const pick = vi.fn();
    pickItem(press(0), { onSelect: pick }, () => {});
    pickItem(press(100, { detail: 2 }), { onSelect: pick }, () => {});
    expect(pick).toHaveBeenCalledTimes(2);
  });

  it("is how the one menu picks an item", () => {
    const src = readFileSync(join(process.cwd(), "src/components/ContextMenu.tsx"), "utf8");
    expect(src).toContain("onClick={(e) => pickItem(e, it, onClose)}");
    expect(src.match(/\.onSelect\(\)/g)).toHaveLength(1);
  });
});
