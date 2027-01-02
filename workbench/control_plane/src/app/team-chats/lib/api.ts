/**
 * The one client of `/api/team-chats` (TC-4, `team_chats.md` §7.2).
 *
 * Each path is a literal, so `tests/unit/test_chat_parity.py` can read every
 * request of this page. A failure throws `TeamChatError`, which carries the
 * CODE of the contract and our own sentence for it (`words.ts`). The sentence
 * of the server stays out.
 *
 * Privacy (§7.5): this file keeps nothing and logs nothing. The words of a
 * search go in the body of a POST and never in a URL. The list of the groups
 * goes through the one read cache, which lives in memory only.
 */

import { personDisplayName } from "@/lib/personName";

import { errorWords, type CameIn, type InsightKind, type Keep } from "./words";

export interface ChatReader {
  email: string;
  name: string;
  active: boolean;
}

/** One group. Only an admin gets `keep_days` and `readers`. */
export interface TeamChat {
  id: string;
  title: string;
  kind: string;
  message_count: number;
  first_at: string | null;
  last_at: string | null;
  can_read: boolean;
  /** True when the group has an open link of Connect WhatsApp, so new
   *  messages come in live (TC-9a, `team_chats.md` §7.13.1 item 6). */
  live: boolean;
  keep_days?: number | null;
  readers?: ChatReader[];
  /** If Mira answers in a linked group (FO-71b part 5). `waiting` is on, and
   *  silent: she does not know everyone there. Only an admin gets it. */
  answers?: "off" | "on" | "waiting" | "paused" | "away" | "capped";
}

/** The file of a message (FILES-2). Only a `stored` one has the last three. */
export interface ChatFile {
  id: string;
  state: "stored" | "too_large" | "org_full" | "failed";
  kind: "image" | "video" | "audio" | "document" | null;
  mime: string | null;
  size: number | null;
}

/** One file of the list of a group (FILES-2). The sender, the time and the name can be missing. */
export interface ListedFile extends ChatFile {
  message_id: string;
  sent_at: string | null;
  sender: string | null;
  name: string | null;
}

export interface FilePage {
  files: ListedFile[];
  more: boolean;
}

export interface ChatMessage {
  id: string;
  sent_at: string;
  kind: string;
  sender: string | null;
  body: string;
  media_name: string | null;
  /** What became of a voice note (TC-8d). An older gateway gives none. */
  voice?: string | null;
  edited: boolean;
  /** An older gateway gives none. */
  file?: ChatFile | null;
}

export interface MessagePage {
  messages: ChatMessage[];
  has_older: boolean;
  has_newer: boolean;
  /** Where messages may be missing in the time of this page (TC-8a). */
  holes: Hole[];
}

/** One open hole: messages may be missing between the two times. */
export interface Hole {
  from: string;
  to: string;
}

export interface FoundPage {
  messages: ChatMessage[];
  read_back_to: string | null;
  more: boolean;
}

/** What happened in one message of a group (TC-5b, `team_chats.md` §6.2). */
export interface Insight {
  id: string;
  kind: InsightKind;
  /** The line of the model, which is never empty. */
  label: string;
  /** False shows as "Maybe". */
  sure: boolean;
  state: "open" | "closed";
  message_id: string;
  sent_at: string;
  sender: string | null;
  /** The start of the message. It is empty for a voice note or a photo. */
  body: string;
}

/** The list, or the words of an answer that shows no group at all. */
export type ChatList =
  | { on: false; code: string; words: string }
  | {
      on: true;
      chats: TeamChat[];
      canManage: boolean;
      /** Metorite keeps the photos and the files of the groups (§7.15.9). For an admin only. */
      filesOn: boolean;
    };

/** The key of the list in the read cache. */
export const LIST_KEY = "/api/team-chats";

export class TeamChatError extends Error {
  readonly code: string;
  /** The emails of the people that the refusal names. */
  readonly emails: readonly string[];

  constructor(code: string, emails: readonly string[] = []) {
    super(errorWords(code, emails.map((e) => personDisplayName(null, e))));
    this.name = "TeamChatError";
    this.code = code;
    this.emails = emails;
  }
}

/** The code of a failed answer. Three different 404s meet here. */
export function codeOf(status: number, body: unknown): { code: string; emails: string[] } {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object") {
    const { code, emails } = detail as { code?: unknown; emails?: unknown };
    if (typeof code === "string") {
      return {
        // `not_found` is the flag: Team chats is not on for the company.
        code: code === "not_found" ? "off" : code,
        emails: Array.isArray(emails) ? emails.filter((e): e is string => typeof e === "string") : [],
      };
    }
  }
  if (status === 401) return { code: "signed_out", emails: [] };
  if (status === 403) return { code: "not_allowed", emails: [] };
  // A 404 with no code is the flag too, and never a group.
  if (status === 404) return { code: "off", emails: [] };
  return { code: "no_answer", emails: [] };
}

/** The error of a thrown value. A value that is no refusal is a lost line. */
export function asTeamChatError(err: unknown): TeamChatError {
  return err instanceof TeamChatError ? err : new TeamChatError("offline");
}

/** The answers that end a read: the messages of the group leave the screen. */
const CLOSED = new Set(["no_chat", "off", "not_allowed", "signed_out"]);

export function closesGroup(error: TeamChatError): boolean {
  return CLOSED.has(error.code);
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}

async function send(request: () => Promise<Response>): Promise<unknown> {
  let res: Response;
  try {
    res = await request();
  } catch (err) {
    if (isAbort(err)) throw err;
    throw new TeamChatError("offline");
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok || body === null) {
    const { code, emails } = codeOf(res.ok ? 502 : res.status, body);
    throw new TeamChatError(code, emails);
  }
  return body;
}

// ── Reads ───────────────────────────────────────────────────────────────────

/** The group with the newest message first, and a group with none last. */
export function newestFirst(chats: readonly TeamChat[]): TeamChat[] {
  return [...chats].sort(
    (a, b) => (b.last_at ?? "").localeCompare(a.last_at ?? "") || a.title.localeCompare(b.title),
  );
}

/** The groups that I see, newest first. */
export async function listTeamChats(): Promise<ChatList> {
  let body: { chats?: TeamChat[]; can_manage?: boolean; files_on?: boolean };
  try {
    body = (await send(() => fetch("/api/team-chats", { cache: "no-store" }))) as typeof body;
  } catch (err) {
    // An answer that says no replaces the list, so the messages leave the screen.
    // A lost line is no answer, and it keeps what the person has.
    if (err instanceof TeamChatError && closesGroup(err)) {
      const words = err.code === "not_allowed" ? errorWords("no_access") : err.message;
      return { on: false, code: err.code, words };
    }
    throw err;
  }
  return {
    on: true,
    chats: newestFirst(body.chats ?? []),
    canManage: body.can_manage === true,
    filesOn: body.files_on === true,
  };
}

/** A place in a group. With none, the page holds the newest messages. */
export type Place = { around: string } | { before: string } | { after: string } | null;

export async function readMessages(
  chatId: string,
  place: Place,
  signal?: AbortSignal,
): Promise<MessagePage> {
  const params = new URLSearchParams(place ?? {});
  const body = (await send(() =>
    fetch(`/api/team-chats/${chatId}/messages?${params}`, { cache: "no-store", signal }),
  )) as Partial<MessagePage>;
  return {
    messages: body.messages ?? [],
    has_older: body.has_older === true,
    has_newer: body.has_newer === true,
    holes: body.holes ?? [],
  };
}

/** One page of the files of a group, newest first. `beforeId` is the last file of the page before. */
export async function readFiles(
  chatId: string,
  kind: ChatFile["kind"],
  beforeId?: string | null,
  signal?: AbortSignal,
): Promise<FilePage> {
  const params = new URLSearchParams({ ...(kind ? { kind } : {}), ...(beforeId ? { before_id: beforeId } : {}) });
  const body = (await send(() =>
    fetch(`/api/team-chats/${chatId}/files?${params}`, { cache: "no-store", signal }),
  )) as Partial<FilePage>;
  return { files: body.files ?? [], more: body.more === true };
}

/** The address of the bytes of one file. A PDF opens in a new tab with it. */
export function fileHref(chatId: string, fileId: string): string {
  return `/api/team-chats/${chatId}/files/${fileId}/content`;
}

/** The bytes of one file. The loader (`lib/files.ts`) is its one caller. */
export async function readFileBytes(chatId: string, fileId: string, signal?: AbortSignal): Promise<Blob> {
  let res: Response;
  try {
    res = await fetch(`/api/team-chats/${chatId}/files/${fileId}/content`, { cache: "no-store", signal });
    if (res.ok) return await res.blob();
  } catch (err) {
    if (isAbort(err)) throw err;
    throw new TeamChatError("offline");
  }
  const { code } = codeOf(res.status, await res.json().catch(() => null));
  throw new TeamChatError(code);
}

/** What happened in one group in the last 30 days, with the newest message first. */
export async function readInsights(chatId: string, signal?: AbortSignal): Promise<Insight[]> {
  const body = (await send(() =>
    fetch(`/api/team-chats/${chatId}/insights`, { cache: "no-store", signal }),
  )) as { insights?: Insight[] };
  return body.insights ?? [];
}

/** One item of a day. The page gets no text of a message (`team_chats.md` §7.13.3). */
export interface DayItem {
  id: string;
  kind: InsightKind;
  label: string;
  sure: boolean;
  state: "open" | "closed";
  due_on: string | null;
  message_id: string;
  sent_at: string;
}

/** One group of a day (TC-9b, `GET /team-chats/day`, §7.13.2). */
export interface DayChat {
  id: string;
  title: string;
  kind: string;
  live: boolean;
  message_count: number;
  people: number;
  newest_at: string | null;
  items: DayItem[];
}

/**
 * The window from `start` to `end` in each group that the member reads, most
 * messages first. Each time holds its offset, and the window is 48 hours at
 * most. A member who reads no group gets an empty list.
 */
export async function readDay(start: string, end: string, signal?: AbortSignal): Promise<DayChat[]> {
  const params = new URLSearchParams({ start, end });
  const body = (await send(() =>
    fetch(`/api/team-chats/day?${params}`, { cache: "no-store", signal }),
  )) as { chats?: DayChat[] };
  return body.chats ?? [];
}

/**
 * The messages of one group that hold each word, newest first. The words go in
 * the body. `lastHit` is the id of the last hit on the screen, and the answer
 * holds the hits after it. Many messages share one minute, so a time cannot say
 * where a page ends (`team_chats.md` §7.2).
 */
export async function searchMessages(
  chatId: string,
  words: string,
  lastHit?: string | null,
  signal?: AbortSignal,
): Promise<FoundPage> {
  const ask = { q: words, chat: chatId, ...(lastHit ? { before_id: lastHit } : {}) };
  const body = (await send(() =>
    fetch("/api/team-chats/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(ask),
      cache: "no-store",
      signal,
    }),
  )) as Partial<FoundPage>;
  return {
    messages: body.messages ?? [],
    read_back_to: body.read_back_to ?? null,
    more: body.more === true,
  };
}

// ── Writes, for an admin ────────────────────────────────────────────────────

/** How the phone writes a date. Only the date question of the page sets it. */
export type DateOrder = "dmy" | "mdy";

/** The time zone of this browser, which the phone most likely shares. */
export function browserZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}

export interface NewGroup {
  file: File;
  title: string;
  emails: readonly string[];
  keep: Keep;
  /** The time zone of the phone. The dialog shows it, and the person can change it. */
  tz: string;
  dateOrder?: DateOrder;
}

/** The form of a new group. Each person is one field of the same name. */
export function newGroupForm(group: NewGroup): FormData {
  const form = new FormData();
  form.append("file", group.file, group.file.name);
  form.append("title", group.title.trim());
  for (const email of group.emails) form.append("readers", email);
  form.append("keep_days", group.keep);
  form.append("tz", group.tz);
  if (group.dateOrder) form.append("date_order", group.dateOrder);
  return form;
}

/** A message that wants a file of the export that came in now (§7.15.9). */
export interface WantedFile {
  message_id: string;
  name: string;
}

/**
 * The answer of a file. `files` is absent when Metorite keeps no files, and for
 * an admin who does not read the group.
 */
export interface BroughtIn {
  counts: CameIn;
  files?: WantedFile[];
  files_more?: boolean;
}

export async function addGroup(group: NewGroup): Promise<BroughtIn & { chat: TeamChat }> {
  const body = newGroupForm(group);
  return (await send(() => fetch("/api/team-chats", { method: "POST", body }))) as BroughtIn & {
    chat: TeamChat;
  };
}

/**
 * Bring a newer file in to a group that is here.
 *
 * It sends NO time zone. The server then takes the zone of the last file. A
 * zone that differs changes the key of each message, and the history doubles
 * (`team_chats.md` §5).
 */
export async function bringInFile(
  chatId: string,
  file: File,
  dateOrder?: DateOrder,
): Promise<BroughtIn> {
  const body = new FormData();
  body.append("file", file, file.name);
  if (dateOrder) body.append("date_order", dateOrder);
  return (await send(() =>
    fetch(`/api/team-chats/${chatId}/import`, { method: "POST", body }),
  )) as BroughtIn;
}

/**
 * Send one file of an export to its message (§7.15.9 item 5). The name goes in
 * the body only. The server finds the type in the bytes, so the page names none.
 */
export async function sendExportFile(
  chatId: string,
  messageId: string,
  name: string,
  bytes: Uint8Array,
  signal: AbortSignal,
): Promise<void> {
  const body = new FormData();
  body.append("name", name);
  body.append("file", new Blob([bytes as BlobPart], { type: "application/octet-stream" }), "file");
  await send(() => fetch(`/api/team-chats/${chatId}/files/${messageId}`, { method: "POST", body, signal }));
}

/**
 * A change of ONE thing. A key that did not change must not go.
 *
 * The people go as what the admin CHANGED, never as the whole list. A page
 * that is out of date then cannot give the read back to a person whom another
 * admin took off.
 */
export type GroupChange =
  | { title: string }
  | { add_readers?: string[]; remove_readers?: string[] }
  | { keep_days: number | null };

/** What the admin changed, from the list that the dialog opened with. */
export function peopleChange(
  before: readonly string[],
  after: readonly string[],
): { add_readers?: string[]; remove_readers?: string[] } | null {
  const add = after.filter((e) => !before.includes(e));
  const remove = before.filter((e) => !after.includes(e));
  if (add.length === 0 && remove.length === 0) return null;
  return {
    ...(add.length ? { add_readers: add } : {}),
    ...(remove.length ? { remove_readers: remove } : {}),
  };
}

export async function changeGroup(chatId: string, change: GroupChange): Promise<TeamChat> {
  const body = (await send(() =>
    fetch(`/api/team-chats/${chatId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(change),
    }),
  )) as { chat: TeamChat };
  return body.chat;
}

export async function removeGroup(chatId: string): Promise<void> {
  await send(() => fetch(`/api/team-chats/${chatId}`, { method: "DELETE" }));
}

// ── Connect WhatsApp, for an admin (TC-WA-3, `team_chats.md` §7.12.6) ─────────

/** The state of the WhatsApp number of the company, as the server says it. */
export type WaState = "none" | "pairing" | "connected" | "disconnected" | "logged_out" | "banned";

/**
 * The number of the company. `qr` comes only to the admin who started the
 * pairing. Keep it in memory only: never in a URL, a log or local storage.
 */
export interface WaStatus {
  state: WaState;
  name: string;
  last_message_at: string | null;
  pairing_by_other: boolean;
  holes: { count: number; oldest_from: string | null; shown: Hole[] };
  /** How many photos and files the number brought to all groups. Absent with none. */
  live_files?: number;
  qr?: string;
  qr_expires_at?: string | null;
  /** WN-10: the number also writes to the team. Absent when the company has no such switch. */
  team?: boolean;
}

/**
 * One group of the number. `file_channel_id` is a group from a file with the
 * same name. `kept_channel_id` is the group of an earlier link: a new link goes
 * on with it, and it keeps its readers and its time.
 */
export interface WaGroup {
  id: string;
  title: string;
  size: number;
  linked: boolean;
  file_channel_id: string | null;
  kept_channel_id?: string | null;
  /** How many photos and files an Unlink deletes. Absent with none. */
  live_files?: number;
  /** Mira answers in this linked group, and an Unlink ends it. Absent while her answers are off. */
  answers_on?: boolean;
  /** The number left this linked group. Its link is still open, so an admin can unlink it. */
  left?: boolean;
}

/** What the admin picked for one group. */
export interface WaLink {
  group_id: string;
  title: string;
  readers: string[];
  keep_days: number | null;
  notice_confirmed: boolean;
  join_channel_id?: string;
}

const WA_JSON = { "Content-Type": "application/json" };

export async function readWhatsApp(signal?: AbortSignal): Promise<WaStatus> {
  return (await send(() =>
    fetch("/api/team-chats/whatsapp", { cache: "no-store", signal }),
  )) as WaStatus;
}

/** Start a pairing. The admin ticked that they read the words of the risk. */
export async function connectWhatsApp(): Promise<WaStatus> {
  return (await send(() =>
    fetch("/api/team-chats/whatsapp/connect", {
      method: "POST",
      headers: WA_JSON,
      body: JSON.stringify({ risk_read: true }),
      cache: "no-store",
    }),
  )) as WaStatus;
}

export async function cancelWhatsApp(): Promise<WaStatus> {
  return (await send(() =>
    fetch("/api/team-chats/whatsapp/cancel", { method: "POST", headers: WA_JSON, body: "{}", cache: "no-store" }),
  )) as WaStatus;
}

/** The groups of the number, and the flags of the files and of Mira's answers, as the server says them now. */
export async function readWhatsAppGroups(
  signal?: AbortSignal,
): Promise<{ groups: WaGroup[]; filesOn: boolean; answersOpen: boolean }> {
  const body = (await send(() =>
    fetch("/api/team-chats/whatsapp/groups", { cache: "no-store", signal }),
  )) as { groups?: WaGroup[]; files_on?: boolean; answers_open?: boolean };
  return { groups: body.groups ?? [], filesOn: body.files_on === true, answersOpen: body.answers_open === true };
}

export async function linkWhatsAppGroup(link: WaLink): Promise<{ chat: TeamChat; joined: boolean }> {
  return (await send(() =>
    fetch("/api/team-chats/whatsapp/link", {
      method: "POST",
      headers: WA_JSON,
      body: JSON.stringify(link),
      cache: "no-store",
    }),
  )) as { chat: TeamChat; joined: boolean };
}

export async function unlinkWhatsAppGroup(groupId: string): Promise<void> {
  await send(() =>
    fetch("/api/team-chats/whatsapp/unlink", {
      method: "POST",
      headers: WA_JSON,
      body: JSON.stringify({ group_id: groupId }),
      cache: "no-store",
    }),
  );
}

/** Let the number write to the team, or stop it. For "on", the admin ticked the words (WN-10). */
export async function setWhatsAppTeam(on: boolean): Promise<WaStatus> {
  return (await send(() =>
    fetch("/api/team-chats/whatsapp/team", {
      method: "POST",
      headers: WA_JSON,
      body: JSON.stringify(on ? { on, risk_read: true } : { on }),
      cache: "no-store",
    }),
  )) as WaStatus;
}

/** Log the number out. The messages that are here stay. */
export async function disconnectWhatsApp(): Promise<WaStatus> {
  return (await send(() =>
    fetch("/api/team-chats/whatsapp/disconnect", { method: "POST", headers: WA_JSON, body: "{}", cache: "no-store" }),
  )) as WaStatus;
}

// ── What Mira answers in a linked group, for an admin (FO-71b part 5) ─────────

/** What Mira may use beside the words of the group. Empty is nothing more. */
export interface AnswerShare {
  projects: string[];
  /** Each kind of record, with the details of it that she may say. */
  records: Record<string, string[]>;
}

/** What one team can open, so an admin can share no more than that. */
export interface AnswerChoices {
  team: string | null;
  projects: { id: string; name: string; parent: string | null }[];
  records: boolean;
}

export interface AnswerSettings {
  on: boolean;
  /** The settings that this page saw. A save sends it back. */
  seen: string | null;
  team: string | null;
  share: AnswerShare;
  teams: { slug: string; name: string }[];
  choices: AnswerChoices;
  details: Record<string, { key: string; label: string }[]>;
  paused: { group: boolean; company: boolean };
  /** If a person may ask Mira for a task here. Null when the company has no cards. */
  tasks: boolean | null;
}

export interface AnswerSave {
  on: boolean;
  team: string;
  share: AnswerShare;
  tasks: boolean | null;
  seen: string | null;
  notice_confirmed: boolean;
}

/** The settings of one group. `team` asks what another team can open. */
export async function readAnswers(chatId: string, team?: string, signal?: AbortSignal): Promise<AnswerSettings> {
  const params = new URLSearchParams(team ? { team } : {});
  return (await send(() =>
    fetch(`/api/team-chats/${chatId}/answers?${params}`, { cache: "no-store", signal }),
  )) as AnswerSettings;
}

export async function saveAnswers(chatId: string, change: AnswerSave): Promise<AnswerSettings> {
  return (await send(() =>
    fetch(`/api/team-chats/${chatId}/answers`, {
      method: "POST",
      headers: WA_JSON,
      body: JSON.stringify(change),
      cache: "no-store",
    }),
  )) as AnswerSettings;
}

/** Pause the answers of this group, or of every group of the company. */
export async function pauseAnswers(chatId: string, where: "group" | "company", paused: boolean): Promise<AnswerSettings> {
  return (await send(() =>
    fetch(`/api/team-chats/${chatId}/answers/pause`, {
      method: "POST",
      headers: WA_JSON,
      body: JSON.stringify({ where, paused }),
      cache: "no-store",
    }),
  )) as AnswerSettings;
}

/** One person of a linked group. The name is what the person gave in WhatsApp. */
export interface GroupPerson {
  id: string;
  name: string | null;
  phone: string | null;
  /** The email of the member that this person is, or null. */
  member: string | null;
  member_name?: string | null;
  how: "verified" | "matched" | null;
  guest: boolean;
}

export interface PeopleOfGroup {
  chat_id: string;
  title: string;
  /** False when WhatsApp did not say who is in the group. */
  known: boolean;
  asked_at: string | null;
  unmatched: number;
  people: GroupPerson[];
}

const groupsOf = (body: unknown) => (body as { groups?: PeopleOfGroup[] }).groups ?? [];

export async function readGroupPeople(signal?: AbortSignal): Promise<PeopleOfGroup[]> {
  return groupsOf(await send(() => fetch("/api/team-chats/people", { cache: "no-store", signal })));
}

/** Ask WhatsApp again who is in the group. */
export async function refreshGroupPeople(chatId: string): Promise<PeopleOfGroup[]> {
  return groupsOf(await send(() =>
    fetch("/api/team-chats/people/refresh", { method: "POST", headers: WA_JSON, body: JSON.stringify({ chat_id: chatId }), cache: "no-store" }),
  ));
}

export async function matchPerson(personId: string, member: string): Promise<PeopleOfGroup[]> {
  return groupsOf(await send(() =>
    fetch("/api/team-chats/people/match", { method: "POST", headers: WA_JSON, body: JSON.stringify({ person_id: personId, member }), cache: "no-store" }),
  ));
}

export async function unmatchPerson(personId: string): Promise<PeopleOfGroup[]> {
  return groupsOf(await send(() =>
    fetch("/api/team-chats/people/unmatch", { method: "POST", headers: WA_JSON, body: JSON.stringify({ person_id: personId }), cache: "no-store" }),
  ));
}

export async function markGuest(personId: string, guest: boolean): Promise<PeopleOfGroup[]> {
  return groupsOf(await send(() =>
    fetch("/api/team-chats/people/guest", { method: "POST", headers: WA_JSON, body: JSON.stringify({ person_id: personId, guest }), cache: "no-store" }),
  ));
}
