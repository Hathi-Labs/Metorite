/**
 * The words of Team chats (TC-4, `team_chats.md` §7.2 and §7.5).
 *
 * Every sentence that a person reads about an error, a date, a count or the
 * people of a group comes from here, so one test can read them all. The
 * server also sends a sentence with each refusal. The page never shows it. It
 * shows the sentence of this file for the CODE, so a server word such as
 * "import" never reaches a person.
 *
 * Plain words only. Not "channel", "import", "parser", "reader", "org" or
 * "retention". `words.test.ts` refuses them.
 */

import { personDisplayName } from "@/lib/personName";

// ── Errors ──────────────────────────────────────────────────────────────────

/** The sentence when no other one fits. */
export const SOMETHING_WRONG = "That did not work. Try again in a minute.";

/** A file that ran out of time. It can have worked, so nobody sends it again before a look. */
const TOOK_TOO_LONG =
  "This took too long, but it may have worked. Close this, and check the list before you try again.";

const ERRORS: Readonly<Record<string, string>> = {
  // The page itself.
  off: "Team chats is not on for your company yet.",
  not_found: "Team chats is not on for your company yet.",
  signed_out: "You are signed out. Sign in again.",
  not_allowed: "Only an admin can do this. Ask an admin in your company.",
  no_access: "You cannot open Team chats. Ask an admin in your company.",
  offline: "The connection dropped. Check your internet, and try again.",
  not_a_chat_file: "Choose the .txt or .zip file that WhatsApp made.",
  share_lost: "The file did not arrive. Share it from WhatsApp again, or choose it here.",
  // 409
  busy: "Someone in your company is changing Team chats right now. Try again in a minute.",
  title_taken: "You already have a group with this name. Give this one another name.",
  date_order_unknown: "We need to know how this phone writes a date.",
  // 404
  no_chat: "You cannot read this group. Ask an admin to add you to it.",
  no_message: "This message is not here any more.",
  // 413
  too_large: "This file is too big. Export the chat again, and choose Without media.",
  too_many_messages: "This group has too many messages. We can take 100,000 at most.",
  // 422
  bad_title: "Give the group a name of 1 to 120 letters.",
  bad_keep_days: "Choose how long to keep the messages.",
  bad_timezone: "We do not know this time zone. Change it, and try again.",
  bad_date_order: "Choose one of the two dates.",
  no_readers: "Choose one person or more who can read it.",
  unknown_reader: "Someone on the list is not in your company. Take them off, and try again.",
  inactive_reader: "Someone on the list has no active account. Take them off, and try again.",
  no_file: "Choose the file from your phone first.",
  no_messages:
    "There are no WhatsApp messages in this file. Export the chat again, and choose the new file.",
  bad_change: "That did not save. Try again.",
  bad_page: "We could not open that place in the group. Try again.",
  no_words: "Type a word to search for.",
  bad_search: "That search did not work. Try other words.",
  bad_sender: "We could not find that person in the group. Pick them from the list.",
  bad_time: "We could not read that date. Try again.",
  bad_request: "That did not work. Try again.",
  zip_bad: "This file is damaged. Export the chat again, and choose the new file.",
  zip_encrypted: "This file has a password, so we cannot open it. Export the chat again.",
  zip_no_chat: "There is no chat in this file. Export the group from WhatsApp again.",
  zip_many_chats: "This file holds more than one chat. Add one group at a time.",
  // The page opens the zip itself (FILES-6b, §7.15.9).
  zip_format: "We cannot open this kind of zip. Export the chat again, and choose Without media.",
  zip_gone: "We cannot read this file any more. Choose it again.",
  // 400, 411
  bad_form: "The file did not arrive. Try again.",
  // 500, 502, 503, 504
  import_failed: "We could not bring in the messages, and nothing was saved. Try again.",
  search_timeout: "The search took too long. Try one more word, or another word.",
  db_busy: "We are busy right now. Try again in a minute.",
  /** `db_busy` of an upload: two files run on the server already. */
  file_busy: "We are busy with another file. Try again in a minute.",
  store_failed: "That did not save. Try again in a minute.",
  no_answer: "We got no answer. Try again in a minute.",
  timeout: TOOK_TOO_LONG,
  import_timeout: TOOK_TOO_LONG,
  // Connect WhatsApp (TC-WA-3, §7.12.6).
  risk_not_read: "Read the words about the risk, and tick the box.",
  pairing_by_other: "Another admin is connecting the number now. Try again when they are done.",
  exists: "A number is connected already. Disconnect it first.",
  full: "We cannot connect more numbers now. Try again later.",
  try_again: "WhatsApp did not start. Try again in a minute.",
  wa_unavailable: "We cannot reach WhatsApp now. Try again in a minute.",
  not_connected: "Connect the WhatsApp number first.",
  no_notice: "Post the notice in the group, and tick the box.",
  linked: "This group is linked already.",
  linked_elsewhere: "Another group here gets these messages already.",
  bad_group: "That is not a WhatsApp group. Choose a group from the list.",
  not_linked: "This group is not linked.",
  // What Mira answers in a group (FO-71b part 5).
  changed: "Another admin changed this a moment ago. This is what is saved now, so look at it again.",
  no_team: "Choose a team of your company.",
  team_cannot_open: "This team cannot open all that you chose. Look at the list again.",
  no_id: "WhatsApp does not show who this person is, so you cannot match them. Approve them as a guest, or ask them to link their own WhatsApp first.",
  no_person: "This person is not in the group now. Check again who is in it.",
  verified: "Someone in your company proved that this phone is theirs, so you cannot match it to another person.",
  is_member: "This person is in your company, so they are not a guest.",
  not_active: "Choose a person with an active account.",
  not_member: "Only an active person of your company can do this.",
  no_channel: "That group from a file is not here any more. Close this, and try again.",
};

/** Every code that has a sentence. The test compares it with the contract. */
export const ERROR_CODES: readonly string[] = Object.keys(ERRORS);

/** The codes whose sentence can name the person that the server named. */
const ABOUT_PEOPLE: Readonly<Record<string, (name: string) => string>> = {
  unknown_reader: (name) => `${name} is not in your company. Take them off the list, and try again.`,
  inactive_reader: (name) => `${name} has no active account. Take them off the list, and try again.`,
};

/** The sentence for a code. `names` are the people that the refusal is about. */
export function errorWords(code: string, names: readonly string[] = []): string {
  const about = ABOUT_PEOPLE[code];
  if (about && names.length === 1) return about(names[0]);
  return ERRORS[code] ?? SOMETHING_WRONG;
}

// ── Counts and dates ────────────────────────────────────────────────────────

/** "4,213 messages", "1 message". */
export function messageCount(n: number): string {
  return `${n.toLocaleString()} ${n === 1 ? "message" : "messages"}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/**
 * A day with its month as a word, so a person in India and a person in the US
 * read the same day (`DESIGN_SYSTEM.md` §10). The year shows when it is not
 * this year, or when the caller asks for it.
 */
export function shortDate(iso: string, now: Date = new Date(), withYear = false): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const day = `${d.getDate()} ${MONTHS[d.getMonth()]}`;
  return withYear || d.getFullYear() !== now.getFullYear() ? `${day} ${d.getFullYear()}` : day;
}

/** "3 Mar to 9 Dec", or one day. Both years show when they differ. */
export function dateRange(first: string, last: string, now: Date = new Date()): string {
  const years = new Date(first).getFullYear() !== new Date(last).getFullYear();
  const from = shortDate(first, now, years);
  const to = shortDate(last, now, years);
  return from === to ? from : `${from} to ${to}`;
}

/** The local day of a time, as a key: "2026-12-09". */
export function dayKey(at: string | Date): string {
  const d = new Date(at);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** The line between two days: "Today", "Yesterday", "Tue 9 Dec". */
export function dayLine(iso: string, now: Date = new Date()): string {
  const key = dayKey(iso);
  if (key === dayKey(now)) return "Today";
  const before = new Date(now);
  before.setDate(before.getDate() - 1);
  if (key === dayKey(before)) return "Yesterday";
  return `${DAYS[new Date(iso).getDay()]} ${shortDate(iso, now)}`;
}

/** The time of a message, the way the browser of the person writes it. */
export function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

// ── People ──────────────────────────────────────────────────────────────────

export interface Person {
  email: string;
  name: string;
}

/** The label of a person, never an email address. */
export function nameOf(person: Person): string {
  return personDisplayName(person.name, person.email);
}

/** "Arun", "Arun and Meena", "Arun, Meena and Priya". */
export function joinNames(names: readonly string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** How many names the header shows before it says "and 17 others". */
const SHOWN = 3;

/** Who reads a group, with "You" first: "You, Arun and Meena can read this." */
export function whoReads(people: readonly Person[], me: string): string {
  const mine = people.some((p) => p.email === me);
  const others = people.filter((p) => p.email !== me).map(nameOf);
  if (!mine && others.length === 0) return "Nobody can read this now.";
  if (mine && others.length === 0) return "Only you can read this.";
  if (!mine && others.length === 1) return `Only ${others[0]} can read this.`;
  const all = [...(mine ? ["You"] : []), ...others];
  if (all.length <= SHOWN + 1) return `${joinNames(all)} can read this.`;
  return `${all.slice(0, SHOWN).join(", ")} and ${all.length - SHOWN} others can read this.`;
}

/** What is kept: "4,213 messages, 3 Mar to 9 Dec." */
export function whatIsKept(
  chat: { message_count: number; first_at: string | null; last_at: string | null },
  now: Date = new Date(),
): string {
  if (chat.message_count === 0 || !chat.first_at || !chat.last_at) return "No messages yet.";
  return `${messageCount(chat.message_count)}, ${dateRange(chat.first_at, chat.last_at, now)}.`;
}

/**
 * The notice for the group (`team_chats.md` §8). `filesOn` says that Metorite
 * keeps the photos and the files too, so the notice says it. The chat tool
 * `link_whatsapp_group` holds a copy, and a test keeps the two equal.
 */
export function groupNotice(people: readonly Person[], admin: Person, filesOn: boolean): string {
  return (
    "Our AI, Mira, reads this group for the company. " +
    (filesOn
      ? `We keep the messages, the photos and the files. These people can look them up: ${joinNames(people.map(nameOf))}. `
      : `These people can look it up: ${joinNames(people.map(nameOf))}. `) +
    `Ask ${nameOf(admin)} if you have a question.`
  );
}

// ── How long to keep ────────────────────────────────────────────────────────

/** A period, as the form of the server writes it. `none` has no end. */
export type Keep = "30" | "90" | "365" | "none";

export const KEEP_CHOICES: ReadonlyArray<{ value: Keep; label: string }> = [
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "365", label: "1 year" },
  { value: "none", label: "Until I remove it" },
];

export function keepOf(days: number | null | undefined): Keep {
  return KEEP_CHOICES.find((c) => c.value === String(days))?.value ?? "none";
}

export function keepDays(keep: Keep): number | null {
  return keep === "none" ? null : Number(keep);
}

/** The result of a new period: "Messages are kept for 90 days." */
export function keepLine(keep: Keep): string {
  if (keep === "none") return "Messages are kept until you remove the group.";
  return `Messages are kept for ${KEEP_CHOICES.find((c) => c.value === keep)?.label ?? ""}.`;
}

/** True when `next` erases more than `now` does. */
export function isShorter(next: Keep, now: Keep): boolean {
  return (keepDays(next) ?? Infinity) < (keepDays(now) ?? Infinity);
}

/**
 * An erase takes no copy that a reader saved to a chat with Mira (D275 point 3).
 * Each erase confirm says it, because the page cannot know if a copy exists. The
 * remove of the messages of one person (TC-L3) needs it too when it gets a button.
 */
export const COPIES_STAY = "Copies of files that a person saved stay with that person.";

/** A link again brings the new messages only. The card of `unlink_whatsapp_group` holds a copy. */
export const FILES_NOT_BACK = "A new link does not bring back a deleted file.";

/** An unlink ends Mira's answers in the group too. The card of `unlink_whatsapp_group` holds a copy. */
export const ANSWERS_GO = "Mira's answers in this group end, and she forgets what she may share.";

/** A linked group that the number left. The list of the chat tool `whatsapp_groups` holds a copy. */
export const LEFT_LINE = "The number is not in this group any more.";

/**
 * What a Disconnect ("in") and an unlink ("to the group") do to the files (§7.15.4,
 * D275 point 2). A count of 0 gives no number: the page does not know it, or a file
 * can still come in. The card of `unlink_whatsapp_group` holds a copy, and a test
 * keeps the two equal.
 */
export function filesGo(count: number, where: "in" | "to the group"): string {
  const what =
    count === 1 ? "photo or file" : count > 1 ? `${count.toLocaleString("en-US")} photos and files` : "photos and files";
  return `The ${what} that the number brought ${where} ${count === 1 ? "is" : "are"} deleted. The ones from an exported file stay.`;
}

/**
 * What a new time erases: "This erases the messages before 11 Nov. It cannot
 * be undone." and `COPIES_STAY`. Null when no message is that old, so there is
 * nothing to ask. The server gives no count of them, so the day says it.
 */
export function erasesWords(keep: Keep, firstAt: string | null | undefined, now: Date = new Date()): string | null {
  const days = keepDays(keep);
  if (days === null || !firstAt) return null;
  const before = new Date(now.getTime() - days * 24 * 60 * 60 * 1000);
  if (new Date(firstAt) >= before) return null;
  return `This erases the messages before ${shortDate(before.toISOString(), now)}. It cannot be undone. ${COPIES_STAY}`;
}

// ── The time zone of the phone ──────────────────────────────────────────────

/** "India time" for Asia/Kolkata. A zone that the browser does not know gives its own name. */
export function zoneName(zone: string): string {
  try {
    const parts = new Intl.DateTimeFormat("en", { timeZone: zone, timeZoneName: "longGeneric" }).formatToParts();
    const name = parts.find((p) => p.type === "timeZoneName")?.value ?? zone;
    return name.replace(/ Standard(?= Time$)/, "").replace(/ Time$/, " time");
  } catch {
    return zone;
  }
}

/** The quiet line of "Add a group": "The times in the file are in India time." */
export function zoneLine(zone: string): string {
  return `The times in the file are in ${zoneName(zone)}.`;
}

// ── What came in ────────────────────────────────────────────────────────────

export interface CameIn {
  added: number;
  too_old: number;
  first_at: string | null;
  last_at: string | null;
}

/**
 * The result of a file. A new group: "4,213 messages brought in, from 3 Mar
 * to 9 Dec." A newer file: "312 new messages brought in."
 */
export function cameInLine(counts: CameIn, isNew: boolean, now: Date = new Date()): string {
  if (counts.added > 0) {
    if (!isNew) {
      const n = counts.added.toLocaleString();
      return `${n} new ${counts.added === 1 ? "message" : "messages"} brought in.`;
    }
    const what = `${messageCount(counts.added)} brought in`;
    if (!counts.first_at || !counts.last_at) return `${what}.`;
    return `${what}, from ${dateRange(counts.first_at, counts.last_at, now)}.`;
  }
  if (!isNew) return "Nothing new in this file.";
  return counts.too_old > 0
    ? "The group is here, but each message in the file is older than the time that you keep."
    : "The group is here, but the file added no messages.";
}

/** The messages that were too old to keep, or null. */
export function leftOutLine(counts: CameIn): string | null {
  if (counts.too_old <= 0 || counts.added === 0) return null;
  const one = counts.too_old === 1;
  return `${messageCount(counts.too_old)} ${one ? "was" : "were"} too old to keep, so we left ${one ? "it" : "them"} out.`;
}

// ── What happened ───────────────────────────────────────────────────────────

export type InsightKind = "decision" | "promise" | "question" | "problem";

const HEADINGS: Readonly<Record<InsightKind, string>> = {
  decision: "Decided",
  promise: "Promised",
  question: "No answer yet",
  problem: "Problem",
};

/** The heading of an item (`team_chats.md` §6.2). An answered question says "Asked". */
export function insightHeading(kind: InsightKind, state: "open" | "closed"): string {
  return kind === "question" && state === "closed" ? "Asked" : HEADINGS[kind];
}

/** The one sentence of a group with no item. */
export const NOTHING_HAPPENED = "Nothing to show from the last 30 days.";

// ── Remove ──────────────────────────────────────────────────────────────────

/** What a remove does: "This erases 4,213 messages. It cannot be undone." and `COPIES_STAY`. */
export function removeWords(count: number): string {
  if (count === 0) return "This removes the group. It cannot be undone.";
  return `This erases ${messageCount(count)}. It cannot be undone. ${COPIES_STAY}`;
}

/** The cost of What happened. The dialog says it before a person adds a group (TC-L5, task 6165). */
export const CREDITS_LINE =
  "Mira reads new messages to find what happened in the group. This uses your company's AI credits.";
