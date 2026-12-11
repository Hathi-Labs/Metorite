/**
 * "From your team chats" on My Day: the reads and the words (TC-6,
 * `team_chats.md` §6.3). `TeamChatsCard.tsx` draws them.
 *
 * ⚠️ An item holds the words of a group that only some people may read. So the
 * read goes through no cache of the app, keeps nothing and logs nothing. Each
 * fault reads as "no item", and a 404 is the normal answer of a company
 * without Team chats.
 *
 * Fence: `teamChatsCard.test.tsx`.
 */

import { cardTime } from "./feed";

export type TeamChatKind = "promise" | "question" | "problem";

export interface TeamChatItem {
  id: string;
  kind: TeamChatKind;
  label: string;
  /** A day, `YYYY-MM-DD`. */
  due_on: string | null;
  sent_at: string;
  sender: string | null;
  /** What the person wrote. It can be empty, such as for a photo. */
  body: string;
  chat_id: string;
  chat_title: string;
  message_id: string;
}

const KIND_WORDS: Readonly<Record<TeamChatKind, string>> = {
  promise: "Promised",
  question: "No answer yet",
  problem: "Problem",
};

/** `MAX_TITLE` of the gateway's `routes/team_chats/my_day.py`. */
export const MAX_TASK_TITLE = 200;

/** What an act gave. "gone": the member does not see this item any more. */
export type ActAnswer = "done" | "gone" | "failed";

/** The items, or none. "off": the company has no Team chats. It never throws. */
export async function fetchTeamChatItems(signal?: AbortSignal): Promise<TeamChatItem[] | "off"> {
  try {
    const res = await fetch("/api/team-chats/my-day", { cache: "no-store", signal });
    if (res.status === 404) return "off";
    if (!res.ok) return [];
    const { items } = (await res.json()) as { items?: TeamChatItem[] };
    return Array.isArray(items) ? items.filter((i) => i.kind in KIND_WORDS) : [];
  } catch {
    return [];
  }
}

/** A return to the tab reads again after this long. */
export const REREAD_MS = 60_000;

/**
 * Read the items now, and when the member comes back to the tab. After a 404
 * it reads no more, so a company without Team chats makes one call for each
 * visit. Returns the stop.
 */
export function watchTeamChatItems(
  doc: Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">,
  onItems: (items: TeamChatItem[]) => void,
  clock: () => number = Date.now,
): () => void {
  let last: AbortController | undefined;
  let readAt = 0;
  const read = async () => {
    readAt = clock();
    last?.abort();
    const mine = (last = new AbortController());
    const found = await fetchTeamChatItems(mine.signal);
    if (mine.signal.aborted) return;
    if (found === "off") stop();
    onItems(found === "off" ? [] : found);
  };
  const back = () => {
    if (doc.visibilityState === "visible" && clock() - readAt >= REREAD_MS) void read();
  };
  const stop = () => {
    last?.abort();
    doc.removeEventListener("visibilitychange", back);
  };
  doc.addEventListener("visibilitychange", back);
  void read();
  return stop;
}

export async function sendNotNeeded(id: string): Promise<ActAnswer> {
  try {
    const res = await fetch(`/api/team-chats/insights/${id}/not-needed`, { method: "POST", cache: "no-store" });
    return res.ok ? "done" : res.status === 404 ? "gone" : "failed";
  } catch {
    return "failed";
  }
}

/** The id of the one task of this item, or why there is none. */
export async function sendTask(id: string, title: string): Promise<{ taskId: string } | "gone" | "failed"> {
  try {
    const res = await fetch(`/api/team-chats/insights/${id}/task`, {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    if (res.status === 404) return "gone";
    const { task_id: taskId } = res.ok ? ((await res.json()) as { task_id?: unknown }) : {};
    return typeof taskId === "string" ? { taskId } : "failed";
  } catch {
    return "failed";
  }
}

/** The page of the group, at the message. */
export function messageHref(item: Pick<TeamChatItem, "chat_id" | "message_id">): string {
  return `/team-chats/${encodeURIComponent(item.chat_id)}?message=${encodeURIComponent(item.message_id)}`;
}

/** "due 12 Dec", for a promise that names a day. */
function dueWords(day: string | null): string {
  // A bare day reads as UTC. With a time it reads in the member's own zone.
  const at = day ? new Date(`${day}T00:00:00`) : null;
  return at && !Number.isNaN(at.getTime())
    ? `due ${at.toLocaleDateString(undefined, { day: "numeric", month: "short" })}`
    : "";
}

/** The line above the title: the kind, the group, the person and the time. */
export function itemLine(item: TeamChatItem, nowMs: number | null): { kind: string; rest: string } {
  const when = nowMs === null ? "" : cardTime({ kind: "team_chat", at: item.sent_at }, nowMs);
  return {
    kind: KIND_WORDS[item.kind],
    rest: [item.chat_title, item.sender, when, dueWords(item.due_on)].filter(Boolean).join(" · "),
  };
}
