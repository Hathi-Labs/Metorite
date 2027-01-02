/**
 * Connect WhatsApp: what the dialog shows for each answer (TC-WA-3,
 * `team_chats.md` §7.12.6).
 *
 * Who does what: an admin opens Connect WhatsApp, reads the words of the
 * risk, ticks "I read this" and gets the QR code. The admin scans it with the
 * phone of the company, and the dialog then shows "Connected", the groups of
 * the number and a Pick for each one.
 *
 * Every decision is here, so a test can reach it. The component only draws
 * what these functions give.
 *
 * The QR code stays in memory. It never goes in a URL, a log, local storage
 * or an error report.
 */

import type { Hole, TeamChat, WaGroup, WaState, WaStatus } from "./api";
import { ANSWERS_GO, COPIES_STAY, FILES_NOT_BACK, filesGo, groupNotice, joinNames, shortDate, timeOf, type Person } from "./words";

/** How often the dialog asks for the state while a pairing runs (§7.12.2 rule 13). */
export const POLL_MS = 2_000;

/** What the dialog shows. */
export type Screen =
  | "loading"
  | "risk"
  | "starting"
  | "qr"
  | "by_other"
  | "connected"
  | "lost"
  | "none"
  | "logged_out"
  | "banned";

/** The states from which the admin can start a new connection. */
const MAY_START: ReadonlySet<WaState> = new Set(["none", "logged_out", "banned"]);

/**
 * The screen for an answer. `askedRisk` is true after the admin pressed
 * Connect: the words of the risk come before any QR code.
 */
export function screenOf(status: WaStatus | null, askedRisk: boolean): Screen {
  if (status === null) return "loading";
  if (askedRisk && MAY_START.has(status.state)) return "risk";
  switch (status.state) {
    case "pairing":
      if (status.pairing_by_other) return "by_other";
      return status.qr ? "qr" : "starting";
    case "connected":
      return "connected";
    case "disconnected":
      return "lost";
    case "logged_out":
      return "logged_out";
    case "banned":
      return "banned";
    default:
      return "none";
  }
}

/** True while the dialog asks for the state each `POLL_MS`. */
export function polls(screen: Screen): boolean {
  return screen === "starting" || screen === "qr" || screen === "by_other";
}

/** True when the QR code on the screen must be drawn again. */
export function qrChanged(shown: string | null, next: WaStatus | null): boolean {
  return (next?.qr ?? null) !== shown;
}

/** True when the screen may start a connection: the admin may press Connect. */
export function mayStart(screen: Screen): boolean {
  return screen === "none" || screen === "logged_out" || screen === "banned";
}

/**
 * The codes of a first read that hide the entry. The flag is off, or the
 * member is no admin. Each other answer shows the entry, and the dialog
 * says what went wrong.
 */
const HIDES = new Set(["off", "not_found", "not_allowed", "signed_out", "no_access"]);

export function entryShows(code: string | null): boolean {
  return code === null || !HIDES.has(code);
}

/** The words of the entry next to "Add a group". */
export function entryLabel(state: WaState | null): string {
  return state === "connected" ? "WhatsApp" : "Connect WhatsApp";
}

// ── The words ───────────────────────────────────────────────────────────────

/** The words of the risk (§7.12). The page shows them before the first QR code. */
export const RISK_WORDS: readonly string[] = [
  "This is not WhatsApp's official connection.",
  "WhatsApp can block a number that uses it.",
  "Use a company number that has been in normal use for one to two weeks. Never use the number of a person.",
  "Ask the people in each group first, and post the notice in the group.",
];

/** One more line of the risk, for a company that can also turn the team messages on (WN-10). */
export const TEAM_RISK_LINE =
  "The number can also send messages to your team. It does this only after you turn it on here.";

/** The words of the risk for this company. */
export function riskWords(status: WaStatus | null): readonly string[] {
  return status?.team === undefined ? RISK_WORDS : [...RISK_WORDS, TEAM_RISK_LINE];
}

/** What an admin reads before the number may write to the team (WN-10, §7.12.8). */
export const TEAM_WORDS: readonly string[] = [
  "After you turn this on, the number sends messages about work to the members of your company.",
  "It writes only to a member who linked their phone and said yes. It never writes to a customer.",
  "WhatsApp can block a number that sends messages this way. The groups of the number then stop too.",
  "It also reads what a linked member writes to it, to answer them. It ignores a private message from anyone else.",
];

/** The line below the heading: on, or off. */
export function teamLine(on: boolean): string {
  return on
    ? "On. Members link their phone in My Profile, under Chat on WhatsApp."
    : "Off. This number sends no message to your team.";
}

/** The steps on the phone, next to the QR code. */
export const SCAN_STEPS: readonly string[] = [
  "Open WhatsApp on the phone of the company.",
  "Tap Settings, then Linked devices, then Link a device.",
  "Point the phone at this code.",
];

/** A day and a time: "11 Dec, 10:05". */
function moment(iso: string, now: Date): string {
  return `${shortDate(iso, now)}, ${timeOf(iso)}`;
}

/** "Last message 11 Dec, 10:05." or "No message yet." */
export function lastMessageLine(iso: string | null, now: Date = new Date()): string {
  return iso ? `Last message ${moment(iso, now)}.` : "No message yet.";
}

/** "Messages may be missing from 11 Dec, 05:00 to 11 Dec, 06:00." More than one
 * hole gives "Messages may be missing at 2 times between ... and ...". */
export function holeLine(hole: Hole, now: Date = new Date(), times = 1): string {
  const [from, to] = [moment(hole.from, now), moment(hole.to, now)];
  if (from === to) return `Messages may be missing at ${from}.`;
  if (times > 1) return `Messages may be missing at ${times.toLocaleString()} times between ${from} and ${to}.`;
  return `Messages may be missing from ${from} to ${to}.`;
}

/** One line for each hole that the server shows, and a count of the others. */
export function holeLines(holes: WaStatus["holes"], now: Date = new Date()): string[] {
  const lines = holes.shown.map((h) => holeLine(h, now));
  const more = holes.count - holes.shown.length;
  if (more > 0) lines.push(`${more} more ${more === 1 ? "time" : "times"} may have missing messages.`);
  return lines;
}

/** "3 people", "1 person". */
export function groupSize(n: number): string {
  return `${n.toLocaleString()} ${n === 1 ? "person" : "people"}`;
}

/** The title of a state, for its badge. */
export function stateTitle(screen: Screen): string {
  switch (screen) {
    case "connected":
      return "Connected";
    case "logged_out":
      return "WhatsApp logged this device out";
    case "banned":
      return "WhatsApp blocked or banned this number";
    case "qr":
    case "starting":
    case "by_other":
      return "Connecting";
    default:
      return "Not connected";
  }
}

/** The badge tone of a state. A status colour, never the accent. */
export function stateTone(screen: Screen): "success" | "warning" | "destructive" | "neutral" | "info" {
  if (screen === "connected") return "success";
  if (screen === "banned") return "destructive";
  if (screen === "logged_out" || screen === "lost") return "warning";
  if (screen === "qr" || screen === "starting" || screen === "by_other") return "info";
  return "neutral";
}

/** The line under a state that is not connected: what happened, and what to do. */
export function stateLine(screen: Screen): string | null {
  switch (screen) {
    case "none":
      return "Connect the WhatsApp number of the company to bring in the messages of its groups.";
    case "lost":
      return "The phone lost its connection. It connects again by itself when the phone is online.";
    case "logged_out":
      return "Connect again to bring in new messages. The messages that are here stay.";
    case "banned":
      return "WhatsApp stopped this number. Connect another company number to go on. The messages that are here stay.";
    case "by_other":
      return "A connection is in progress. Another admin is connecting the number now.";
    default:
      return null;
  }
}

/**
 * The words of the confirm of Disconnect. `count` is `live_files` of the status. A
 * company that left the flag still has its files, so the count alone names them too.
 * On the flag the words stay with no count, because a file can come in while the
 * question is open.
 */
export function disconnectWords(filesOn: boolean, count = 0): string {
  const files = filesOn || count > 0 ? `${filesGo(count, "in")} ${COPIES_STAY} ` : "";
  return `The number stops bringing in new messages. The messages that are here stay. ${files}You can connect again later.`;
}

/**
 * A press on Disconnect: the words of the question, and the status that the page read
 * for them. A file can come in at any minute, and an unlink takes some, so the press
 * counts them again. With no answer the words name the files with no number. With no
 * flag and no file there is no request. `words` is null when the number is out already.
 */
export async function askDisconnect(
  filesOn: boolean,
  known: WaStatus | null,
  read: () => Promise<WaStatus>,
): Promise<{ words: string | null; next: WaStatus | null }> {
  if (!filesOn && !known?.live_files) return { words: disconnectWords(false), next: null };
  try {
    const next = await read();
    const out = !["connected", "lost"].includes(screenOf(next, false));
    return { words: out ? null : disconnectWords(filesOn, next.live_files), next };
  } catch {
    return { words: disconnectWords(true), next: null };
  }
}

/** The line under the groups of the number: what an Unlink with no question does. */
export const UNLINK_LINE = "Unlink stops new messages. The messages that are here stay until you remove the group.";

/** True when an Unlink of this group ends more than its new messages, so the page asks first. */
function asksFirst(g: WaGroup): boolean {
  return (g.live_files ?? 0) > 0 || g.answers_on === true;
}

/** False when an Unlink of each linked group asks first, because the question then says it. */
export function unlinkLineShows(groups: readonly WaGroup[] | null): boolean {
  const linked = (groups ?? []).filter((g) => g.linked);
  return linked.length === 0 || linked.some((g) => !asksFirst(g));
}

/**
 * True when a press on Unlink reads the list again first. `open` is the flag of the files
 * or of Mira's answers: a file can come in, and another admin can turn her answers on.
 */
export function countsAgain(open: boolean, groups: readonly WaGroup[]): boolean {
  return open || groups.some(asksFirst);
}

/**
 * The question before an Unlink that deletes `count` files, and its button. `answers` is
 * true when Mira answers in the group, because the Unlink ends that too. A count of
 * null is a group that the number left: the list does not hold it any more, so nobody
 * knows how many files it has. Its link can still be open, so the question lets it end.
 */
export function unlinkQuestion(count: number | null, answers = false): { body: string; button: string } {
  const gone = count === null ? "This group is not in the list any more. " : "";
  const files = count === 0 ? "" : ` ${filesGo(count ?? 0, "to the group")} ${COPIES_STAY} ${FILES_NOT_BACK}`;
  return {
    body: `${gone}New messages stop coming in. The messages that are here stay.${files}${answers ? ` ${ANSWERS_GO}` : ""}`,
    button: !count ? "Unlink" : `Unlink and delete ${count === 1 ? "1 file" : `${count.toLocaleString("en-US")} files`}`,
  };
}

/** The people of a group, for the toast after a link. */
export function linkedLine(title: string, names: readonly string[]): string {
  return `${title} is linked. ${joinNames([...names])} can read it.`;
}

// ── The pick form ───────────────────────────────────────────────────────────

/** The line in place of the notice while no reader is picked. */
export const NO_READER_LINE = "Pick at least one reader first. The notice then names them.";

/** The notice for the picked readers, or null while there is none. */
export function pickNotice(readers: readonly Person[], admin: Person, filesOn: boolean): string | null {
  return readers.length === 0 ? null : groupNotice(readers, admin, filesOn);
}

/**
 * The people who read the group that the link goes on with (TC-WA-3b): the
 * group of an earlier link, else the joined group from a file. The store keeps
 * them, so the notice names them. Null when the page does not know that group,
 * because then no notice is true.
 */
export function stayingReaders(
  group: WaGroup,
  join: boolean,
  chats: readonly TeamChat[],
): Person[] | null {
  const id = group.kept_channel_id ?? (join ? group.file_channel_id : null);
  if (!id) return [];
  const readers = chats.find((c) => c.id === id)?.readers;
  return readers ? readers.filter((r) => r.active).map((r) => ({ email: r.email, name: r.name })) : null;
}

/** The people of both lists, each address once, the ones who stay first. */
export function allReaders(stay: readonly Person[], picked: readonly Person[]): Person[] {
  const known = new Set(stay.map((p) => p.email.toLowerCase()));
  return [...stay, ...picked.filter((p) => !known.has(p.email.toLowerCase()))];
}

/** "Link group" works with one reader or more, the notice ticked, and no send in flight. */
export function mayLink(readers: readonly Person[], posted: boolean, sending: boolean): boolean {
  return readers.length > 0 && posted && !sending;
}
