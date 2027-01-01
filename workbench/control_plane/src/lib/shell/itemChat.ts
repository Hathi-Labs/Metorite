/**
 * NDG-4 (Metorite task 7006, `proactive_reach.md` §19.1): the act "Open chat" of
 * a "Needs you" item. Each item has one chat. The server finds the item again as
 * the member, and it makes or finds the chat (`item_chat.py`). This file asks,
 * and it opens the answer.
 *
 *   - With the one assistant, the chat opens where the member is: beside the page
 *     on a computer, and over it on a phone. Else the browser goes to the link.
 *   - One item, one request at a time. The control turns while it waits.
 *   - The answer can be late. When the member went to another page or chat, or
 *     pressed another item, or closed the assistant, the late chat does not replace what they do now.
 *   - A 404 is an item that closed, so the feed reads again and the card leaves.
 *
 * Fence: `itemChat.test.tsx`.
 */
import { type MouseEvent, useSyncExternalStore } from "react";

import { safeLocalPath } from "@/lib/orgLink";
import { findSession } from "@/lib/railSessions";

import { assistantState, openAssistant } from "./assistant";
import { shellChatOn } from "./chatFlag";
import { askOpenChat, type FeedAct } from "./feed";
import { type MenuDeps, rereadFeed } from "./feedState";

/** The act, and its icon. */
export const OPEN_CHAT_LABEL = "Open chat";
export const OPEN_CHAT_ICON = "MessageCircle";
/** The act that a chat question already carries (`feed.py`). */
export const isOpenChatAct = (act: Pick<FeedAct, "id" | "way">): boolean => act.id === "open-chat" && act.way === "open";

export const ITEM_GONE = "This item is closed, or you cannot open it now.";
export const ITEM_RETRY = "The chat could not open now. Try again.";

/** The items whose chat opens now. */
const busy = new Set<string>();
const watchers = new Set<() => void>();
/** The newest press. An older press never opens over it. */
let newest = 0;

function setBusy(signalId: string, on: boolean): void {
  if (on) busy.add(signalId);
  else busy.delete(signalId);
  for (const tell of watchers) tell();
}

export const chatOpens = (signalId: string): boolean => busy.has(signalId);

/** True while the chat of this item opens, so its control shows it. */
export function useChatOpens(signalId: string): boolean {
  return useSyncExternalStore(
    (tell) => {
      watchers.add(tell);
      return () => void watchers.delete(tell);
    },
    () => chatOpens(signalId),
    () => false,
  );
}

/** Where the member is: the page, the chat that they chose, and the assistant (open, and how often a new chat was asked for). */
export interface Place {
  page: string;
  chat: string | null;
  open: boolean;
  fresh: number;
}

const placeNow = (): Place => {
  const { sessionId, open, freshSeq } = assistantState();
  return { page: typeof window === "undefined" ? "" : window.location.pathname, chat: sessionId, open, fresh: freshSeq };
};

/** What the act reads and writes, so a test drives it with no network and no dock. */
export interface OpenItemChatDeps {
  toast: MenuDeps["toast"];
  ask?: (signalId: string) => Promise<Response>;
  find?: (sessionId: string) => Promise<unknown>;
  open?: typeof openAssistant;
  go?: (href: string) => void;
  reread?: () => void;
  oneAssistant?: () => boolean;
  place?: () => Place;
}

/** Open the chat of one item. "blocked" while the same item opens already, and "left" when the member moved on. It never throws. */
export async function openItemChat(signalId: string, deps: OpenItemChatDeps): Promise<"opened" | "gone" | "retry" | "blocked" | "left"> {
  if (busy.has(signalId)) return "blocked";
  setBusy(signalId, true);
  const press = ++newest;
  const place = deps.place ?? placeNow;
  const from = place();
  const left = () => {
    const at = place();
    return (
      press !== newest ||
      at.page !== from.page ||
      (at.chat !== null && at.chat !== from.chat) ||
      (from.open && !at.open) ||
      at.fresh !== from.fresh
    );
  };
  const refuse = (kind: "gone" | "retry") => {
    deps.toast({ key: `feed-open-chat:${signalId}`, title: kind === "gone" ? ITEM_GONE : ITEM_RETRY, variant: "error" });
    if (kind === "gone") (deps.reread ?? rereadFeed)();
    return kind;
  };
  try {
    const res = await (deps.ask ?? askOpenChat)(signalId);
    if (res.status === 404) return refuse("gone");
    if (!res.ok) return refuse("retry");
    const answer = (await res.json()) as { session_id?: unknown; href?: unknown };
    const chat = typeof answer.session_id === "string" && answer.session_id ? answer.session_id : null;
    if (chat && (deps.oneAssistant ?? shellChatOn)()) {
      // A chat that the server made now is not in this browser's list yet.
      if (!(await (deps.find ?? findSession)(chat))) return refuse("retry");
      if (left()) return "left";
      (deps.open ?? openAssistant)({ sessionId: chat });
      return "opened";
    }
    const href = safeLocalPath(answer.href);
    if (!href) return refuse("retry");
    if (left()) return "left";
    (deps.go ?? ((to: string) => window.location.assign(to)))(href);
    return "opened";
  } catch {
    return refuse("retry");
  } finally {
    setBusy(signalId, false);
  }
}

/** A plain press takes the act. A press for a new tab stays the link. */
export function plainPress(e: Pick<MouseEvent, "button" | "metaKey" | "ctrlKey" | "shiftKey" | "altKey">): boolean {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}
