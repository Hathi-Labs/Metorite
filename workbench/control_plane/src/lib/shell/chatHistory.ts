/**
 * The session picker of the one assistant (D99, `navigation_shell.md` §7.1),
 * shaped as Claude Code's in an editor (owner, 2026-10-12): one list, newest
 * first, each chat with a short age ("now", "4m", "1d"), and the archived
 * chats under their own fold with a count. Pure, so the tests read it.
 *
 * Every chat of the member shows, whatever its agent. A chat records its
 * agent, so an old chat with a specialist still opens with that specialist.
 *
 * Fence (R7): `chatHistory.test.ts`.
 */

import type { FileEntry } from "@/components/ArtifactSidebar";
import type { ChatSession } from "@/lib/sessions";

/**
 * A file the chat wrote, merged into the files it already listed. One row
 * per path: a create and an update of one file are one row, and a later
 * event that leaves out the size or the type keeps the earlier one. The
 * same rule as `/chat` (`app/chat/page.tsx`, `onArtifact`).
 */
export function mergeFileEntry(
  prev: readonly FileEntry[],
  entry: { path: string; size?: number; mimeType?: string },
  modifiedAt: string,
): FileEntry[] {
  if (!entry.path) return [...prev];
  const prior = prev.find((f) => f.path === entry.path);
  const next: FileEntry = {
    path: entry.path,
    name: entry.path.split("/").pop() ?? entry.path,
    size: entry.size ?? prior?.size ?? 0,
    modified_at: modifiedAt,
    mime_type: entry.mimeType ?? prior?.mime_type ?? "",
  };
  return [...prev.filter((f) => f.path !== entry.path), next];
}

/** The Artifacts address of one chat's files (NS-6 slice 6c). */
export function chatFilesHref(sessionId: string): string {
  return `/artifacts?session=${encodeURIComponent(sessionId)}`;
}

/** A chat's name in the list: the member's name for it, else its first words. */
export function sessionTitle(s: Pick<ChatSession, "title">): string {
  return s.title?.trim() || "New chat";
}

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

/**
 * A chat's age, short: "now" under a minute, then minutes, hours, days and
 * weeks. From 8 weeks it is the date, "12 Oct". A time in the future (a clock
 * that runs fast) reads "now".
 */
export function relativeAge(updatedAt: string, now: number): string {
  const at = Date.parse(updatedAt);
  if (!Number.isFinite(at)) return "";
  const gone = now - at;
  if (gone < MIN) return "now";
  if (gone < HOUR) return `${Math.floor(gone / MIN)}m`;
  if (gone < DAY) return `${Math.floor(gone / HOUR)}h`;
  if (gone < 7 * DAY) return `${Math.floor(gone / DAY)}d`;
  if (gone < 56 * DAY) return `${Math.floor(gone / (7 * DAY))}w`;
  return new Date(at).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** The chat list's date groups, newest first. */
export const DATE_GROUPS = ["Today", "Yesterday", "Previous 7 days", "Previous 30 days", "Older"] as const;

/**
 * The chats by day, newest group first (CO-0, owner 2026-11-02). A flat
 * list of thirty chats reads as one wall. Topics replace the groups when
 * CO-2 ships. A group with no chat is left out.
 */
export function dateGroups<T extends Pick<ChatSession, "updatedAt">>(
  sessions: readonly T[],
  now: number,
): { label: (typeof DATE_GROUPS)[number]; items: T[] }[] {
  const midnight = new Date(now);
  midnight.setHours(0, 0, 0, 0);
  const today = midnight.getTime();
  const from = [today, today - DAY, today - 7 * DAY, today - 30 * DAY];
  const out = DATE_GROUPS.map((label) => ({ label, items: [] as T[] }));
  for (const s of sessions) {
    const at = Date.parse(s.updatedAt) || 0;
    const i = from.findIndex((start) => at >= start);
    out[i < 0 ? DATE_GROUPS.length - 1 : i].items.push(s);
  }
  return out.filter((g) => g.items.length > 0);
}

/** The group of the chats that the member pinned (CO-11). */
export const PINNED_GROUP = "Pinned" as const;

/** A group of the chat list: Pinned, or a day group. */
export type ChatGroupLabel = typeof PINNED_GROUP | (typeof DATE_GROUPS)[number];

/**
 * True when the member pinned the chat and it is not archived (CO-11). An
 * archive takes a chat out of Pinned. The server says the same thing, and the
 * list keeps the rule too, for a mark that this page wrote first.
 */
export function isPinned(s: Pick<ChatSession, "pinnedAt" | "archivedAt">): boolean {
  return Boolean(s.pinnedAt) && !s.archivedAt;
}

/**
 * The chat list's groups (CO-11, `chat_organization.md` §18). With the pin
 * switch on, the pinned chats come first, newest pin first, and each other
 * chat goes to its day group. A pinned chat shows once, in Pinned. With the
 * switch off this is `dateGroups`, so the list draws as before.
 */
export function chatGroups<T extends Pick<ChatSession, "updatedAt" | "pinnedAt" | "archivedAt">>(
  sessions: readonly T[],
  now: number,
  pinsOn: boolean,
): { label: ChatGroupLabel; items: T[] }[] {
  if (!pinsOn) return dateGroups(sessions, now);
  const at = (s: T) => Date.parse(s.pinnedAt ?? "") || 0;
  const pinned = sessions.filter(isPinned).sort((a, b) => at(b) - at(a));
  const rest = sessions.filter((s) => !isPinned(s));
  const groups: { label: ChatGroupLabel; items: T[] }[] = dateGroups(rest, now);
  return pinned.length > 0 ? [{ label: PINNED_GROUP, items: pinned }, ...groups] : groups;
}

/**
 * A group of the chat list with topics (CO-2b): Pinned, a topic, or a day.
 * `topicId` is set on a topic group only. It is the group's key, apart from
 * its label: a company topic and a private topic can share a name, and a
 * topic can be called "Today".
 */
export interface ChatGroup<T> {
  label: string;
  items: T[];
  topicId?: string;
  /** True on the Recent group only (CO-2c): its rows are copies of rows below. */
  recent?: true;
}

/** The group of the five chats used last (CO-2c). It shows with topics on. */
export const RECENT_GROUP = "Recent" as const;

/** The group of the chats with no topic (CO-2c). It shows with topics on. */
export const OTHER_GROUP = "Other" as const;

/** How many chats the Recent group holds (CO-2c). */
export const RECENT_COUNT = 5;

/** The time of a chat's last use: `updatedAt`, or 0 when it does not parse. */
function usedAt(s: Pick<ChatSession, "updatedAt">): number {
  return Date.parse(s.updatedAt) || 0;
}

/** Newest first. A tie goes by id, so each device draws the same order. */
function newestFirst<T extends Pick<ChatSession, "id" | "updatedAt">>(a: T, b: T): number {
  return usedAt(b) - usedAt(a) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}

/** The key of a group section: a topic by its id, never by its name. */
export function groupKey<T>(g: ChatGroup<T>): string {
  return g.recent ? "recent" : g.topicId ? `topic:${g.topicId}` : g.label;
}

/**
 * The id of a chat row in the DOM and its React key. A chat in Recent shows
 * twice, so the copy in Recent takes a prefix and the two ids differ.
 */
export function rowKey<T>(g: ChatGroup<T>, sessionId: string): string {
  return g.recent ? `recent:${sessionId}` : sessionId;
}

/**
 * The rows in the order that Tab walks them: each group from the top, each
 * row once. The copy in Recent comes first, then the copy in its own group.
 */
export function walkOrder<T extends { id: string }>(groups: readonly ChatGroup<T>[]): string[] {
  return groups.flatMap((g) => g.items.map((s) => rowKey(g, s.id)));
}

/**
 * The topic of a chat that the list shows, or null (CO-2b). The server sends
 * a topic only when it shows to the member, so a chat in a hidden topic comes
 * with null and sits under its day. A chat with an id and no name sits there
 * too.
 */
export function shownTopic(s: Pick<ChatSession, "topicId" | "topicName">): { id: string; name: string } | null {
  const id = s.topicId ?? "";
  const name = s.topicName ?? "";
  return id && name.trim() ? { id, name } : null;
}

/**
 * The chat list's groups with topics (CO-2b and CO-2c, `chat_organization.md`
 * §6.1). With the topic switch on: Recent first, the five chats with the
 * newest `updatedAt`. Then Pinned, as `chatGroups` orders it. Then one group
 * for each topic, and one "Other" group for the chats with no topic. Those
 * groups go by the `updatedAt` of their newest chat, newest first, and each
 * holds its chats newest first. A tie goes by id. A chat in Recent shows
 * again in its own group: Pinned, its topic, or Other. With the switch off
 * this is `chatGroups`, so the list draws as before.
 */
export function topicGroups<
  T extends Pick<ChatSession, "id" | "updatedAt" | "pinnedAt" | "archivedAt" | "topicId" | "topicName">,
>(sessions: readonly T[], now: number, topicsOn: boolean, pinsOn: boolean): ChatGroup<T>[] {
  if (!topicsOn) return chatGroups(sessions, now, pinsOn);
  const pinned = pinsOn ? sessions.filter(isPinned) : [];
  const rest = pinsOn ? sessions.filter((s) => !isPinned(s)) : [...sessions];
  const byTopic = new Map<string, ChatGroup<T>>();
  const loose: ChatGroup<T> = { label: OTHER_GROUP, items: [] };
  for (const s of [...rest].sort(newestFirst)) {
    const topic = shownTopic(s);
    if (!topic) {
      loose.items.push(s);
      continue;
    }
    const group = byTopic.get(topic.id) ?? { label: topic.name, items: [], topicId: topic.id };
    group.items.push(s);
    byTopic.set(topic.id, group);
  }
  // Items are newest first, so the first item is the newest chat of a group.
  const groups = [...byTopic.values(), ...(loose.items.length > 0 ? [loose] : [])].sort(
    (a, b) =>
      usedAt(b.items[0]) - usedAt(a.items[0]) ||
      (groupKey(a) < groupKey(b) ? -1 : groupKey(a) > groupKey(b) ? 1 : 0),
  );
  // Pinned keeps the order of CO-11: `chatGroups` of the pinned chats alone.
  const head: ChatGroup<T>[] = pinned.length > 0 ? chatGroups(pinned, now, true) : [];
  const recent = [...sessions].sort(newestFirst).slice(0, RECENT_COUNT);
  const top: ChatGroup<T>[] = recent.length > 0 ? [{ label: RECENT_GROUP, items: recent, recent: true }] : [];
  return [...top, ...head, ...groups];
}

/**
 * What the picker draws for the open chats (CO-2c). A search gives null: the
 * picker then draws one flat list, with no Recent and no groups. Else it is
 * `topicGroups`.
 */
export function pickerGroups<
  T extends Pick<ChatSession, "id" | "updatedAt" | "pinnedAt" | "archivedAt" | "topicId" | "topicName">,
>(sessions: readonly T[], query: string, now: number, topicsOn: boolean, pinsOn: boolean): ChatGroup<T>[] | null {
  return query ? null : topicGroups(sessions, now, topicsOn, pinsOn);
}

/**
 * The words a search matches: the name and the last preview, folded. A
 * blank query keeps every chat.
 */
export function matchesQuery(s: Pick<ChatSession, "title" | "lastPreview">, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return `${sessionTitle(s)} ${s.lastPreview ?? ""}`.toLowerCase().includes(q);
}

export interface SessionLists {
  /** The chats in the list, newest first. */
  open: ChatSession[];
  /** The archived chats, newest first. */
  archived: ChatSession[];
}

/**
 * True for the chat of a My Day item that nobody wrote in (WS-59 NDG-3,
 * `proactive_reach.md` §19.1). A tap on a nudge makes such a chat, so the
 * lists leave it out. My Day still opens it. A pin or an archive is an act of
 * the member, so that chat shows. A shared chat shows to the other people.
 */
export function isQuietItemChat(
  s: Pick<ChatSession, "isItemChat" | "hasUserMessage" | "isOwner" | "pinnedAt" | "archivedAt">,
): boolean {
  return (
    s.isItemChat === true &&
    s.hasUserMessage === false &&
    s.isOwner === true &&
    !s.archivedAt &&
    !isPinned(s)
  );
}

/**
 * The picker's two lists, each newest first, after the search. An empty chat
 * is dropped unless it is `keepId`, the chat on screen, because a list of
 * "New chat" rows hides the real ones. A quiet item chat is dropped too.
 */
export function splitSessions(
  sessions: readonly ChatSession[],
  query = "",
  keepId: string | null = null,
): SessionLists {
  const shown = sessions
    .filter((s) => s.id === keepId || (s.messageCount > 0 && !isQuietItemChat(s)))
    .filter((s) => matchesQuery(s, query))
    .slice()
    .sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0));
  return {
    open: shown.filter((s) => !s.archivedAt),
    archived: shown.filter((s) => Boolean(s.archivedAt)),
  };
}

/** The group of the daily briefs that nobody has answered (task 3564). */
export const BRIEFS_GROUP = "Daily briefs" as const;

/**
 * True when the chat folds into Daily briefs (task 3564, owner 2026-11-16).
 * The server marks a brief (`isBrief`). The chat folds only while the
 * viewer owns it and nobody typed in it, because a reply makes it a real
 * chat. A flag that the list leaves out never folds. A pinned or an archived
 * chat keeps its own group: Pinned wins, and Archived holds the archived.
 */
export function isFoldedBrief(
  s: Pick<ChatSession, "isBrief" | "hasUserMessage" | "isOwner" | "pinnedAt" | "archivedAt">,
): boolean {
  return (
    s.isBrief === true &&
    s.hasUserMessage === false &&
    s.isOwner === true &&
    !s.archivedAt &&
    !isPinned(s)
  );
}

/** The open chats, split into the main list and the folded daily briefs. */
export function foldBriefs<T extends Parameters<typeof isFoldedBrief>[0]>(
  open: readonly T[],
): { main: T[]; briefs: T[] } {
  return { main: open.filter((s) => !isFoldedBrief(s)), briefs: open.filter(isFoldedBrief) };
}

/** The open state of the Daily briefs group, and the chat it last opened for. */
export interface BriefsOpenState {
  open: boolean;
  /** The active chat that the group opened for, or null. */
  handled: string | null;
}

/**
 * The group opens when the chat on screen is a folded brief, for any reason:
 * the list loads late, or the member moves into one. It opens once for each
 * active chat, so a member who closed it keeps it closed on a re-render. A
 * move to a chat outside the group forgets the last one, so a return opens it
 * again. Pure, so the tests read every transition.
 */
export function nextBriefsOpen(
  state: BriefsOpenState,
  activeId: string,
  briefIds: readonly string[],
): BriefsOpenState {
  const inGroup = briefIds.includes(activeId);
  if (!inGroup) return state.handled === null ? state : { ...state, handled: null };
  if (state.handled === activeId) return state;
  return { open: true, handled: activeId };
}
