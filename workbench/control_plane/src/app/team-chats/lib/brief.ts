/**
 * The Daily brief of Team chats (TC-9c, `team_chats.md` §7.13.3).
 *
 * Pure rules, with no DOM. The page calls `GET /api/team-chats/day` for a
 * window of the browser's own day, and it shows counts, never the text of a
 * message (D271). The label of an open item is words of the model. Only a
 * reader gets it, and the route decides who reads.
 */

import type { InsightKind } from "./words";

/** The two tabs. */
export type BriefDay = "today" | "yesterday";

export const BRIEF_DAYS: readonly { id: BriefDay; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "yesterday", label: "Yesterday" },
];

/** The words that Mira gets: "Summarize my WhatsApp groups for today". */
export const summarizeText = (day: BriefDay): string => `Summarize my WhatsApp groups for ${day}`;

/** An item of the day that waits: a promise, a question or a problem. */
export interface BriefItem {
  id: string;
  kind: InsightKind;
  /** The line of the model. It can hold words of a message. */
  label: string;
  /** False shows as "Maybe". */
  sure: boolean;
  state: "open" | "closed";
  message_id: string;
}

/** One group, as the route gives it without `messages`. */
export interface BriefGroup {
  id: string;
  title: string;
  message_count: number;
  people_count: number;
  /** The time of the newest message in the window, or null with none. */
  last_at: string | null;
  items: BriefItem[];
}

export interface BriefAnswer {
  groups: BriefGroup[];
}

/** The kinds that wait for a person (§7.13.3 item 2). A decision is not one. */
const WAITING: ReadonlySet<InsightKind> = new Set(["promise", "question", "problem"]);

/** The open items of the day: promises, questions and problems. */
export function openItems(group: BriefGroup): BriefItem[] {
  return group.items.filter((i) => i.state === "open" && WAITING.has(i.kind));
}

/** The window of a day in the zone of the browser, as two times with their offset. */
export function dayWindow(day: BriefDay, now: Date = new Date()): { start: string; end: string } {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - (day === "yesterday" ? 1 : 0));
  // `new Date(y, m, d + 1)` keeps a 23 or 25 hour day right at a clock change.
  const end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 1);
  return { start: withOffset(start), end: withOffset(end) };
}

const two = (n: number): string => String(n).padStart(2, "0");

/** An ISO time with the offset of the browser, such as `2026-12-14T00:00:00+05:30`. */
export function withOffset(d: Date): string {
  const minutes = -d.getTimezoneOffset();
  const sign = minutes >= 0 ? "+" : "-";
  const abs = Math.abs(minutes);
  return (
    `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}` +
    `T${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}` +
    `${sign}${two(Math.floor(abs / 60))}:${two(abs % 60)}`
  );
}

/** The groups with messages, the busiest first, and the count of the quiet ones. */
export function splitBrief(groups: readonly BriefGroup[]): { busy: BriefGroup[]; quiet: BriefGroup[] } {
  const busy = groups
    .filter((g) => g.message_count > 0)
    .sort(
      (a, b) =>
        b.message_count - a.message_count || (b.last_at ?? "").localeCompare(a.last_at ?? "") || a.title.localeCompare(b.title),
    );
  return { busy, quiet: groups.filter((g) => g.message_count <= 0) };
}

/** "No messages in 3 groups", or "No messages in 1 group". */
export function quietLine(count: number): string {
  return `No messages in ${count.toLocaleString()} ${count === 1 ? "group" : "groups"}`;
}

/** "5 people wrote", or "1 person wrote". */
export function peopleLine(count: number): string {
  return `${count.toLocaleString()} ${count === 1 ? "person" : "people"} wrote`;
}

/** The count of open items: "2 open", or an empty line with none. */
export function openLine(count: number): string {
  return count > 0 ? `${count.toLocaleString()} open` : "";
}

/** A member who reads no group sees no brief (§7.13.3 item 6). */
export function showsBrief(chats: readonly { can_read: boolean }[]): boolean {
  return chats.some((c) => c.can_read);
}

/** The shape that the route must give. A body of another shape draws no brief. */
export function parseBrief(body: unknown): BriefAnswer | null {
  const raw = (body as { groups?: unknown } | null)?.groups;
  if (!Array.isArray(raw)) return null;
  const groups: BriefGroup[] = [];
  for (const g of raw as Partial<BriefGroup>[]) {
    if (!g || typeof g.id !== "string" || typeof g.title !== "string") return null;
    groups.push({
      id: g.id,
      title: g.title,
      message_count: Number.isFinite(g.message_count) ? Number(g.message_count) : 0,
      people_count: Number.isFinite(g.people_count) ? Number(g.people_count) : 0,
      last_at: typeof g.last_at === "string" ? g.last_at : null,
      items: Array.isArray(g.items) ? g.items : [],
    });
  }
  return { groups };
}
