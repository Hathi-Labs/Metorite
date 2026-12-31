/**
 * The rules of one group on the screen (TC-4): what a message shows, how the
 * messages stand in runs and days, and how pages join. Pure, so `node` tests
 * them.
 */

import type { ChatMessage, Hole, MessagePage } from "./api";
import { dayKey, dayLine } from "./words";

// ── One message ─────────────────────────────────────────────────────────────

/** What a message shows: a quiet line for what we do not hold, and its words. */
export interface MessageView {
  quiet: string | null;
  /** The Lucide name beside the quiet line. */
  icon: string | null;
  text: string;
}

type Thing = readonly [what: string, icon: string];

/** The first line that a phone writes in place of a photo or a file. */
const PLACEHOLDERS: Readonly<Record<string, Thing>> = {
  "<media omitted>": ["Photo or file", "Image"],
  "image omitted": ["Photo", "Image"],
  "video omitted": ["Video", "Video"],
  "video note omitted": ["Video", "Video"],
  "gif omitted": ["GIF", "Image"],
  "sticker omitted": ["Sticker", "Sticker"],
  "audio omitted": ["Voice note", "Mic"],
  "voice message omitted": ["Voice note", "Mic"],
  "document omitted": ["File", "FileText"],
  "contact card omitted": ["Contact", "User"],
};

const UNKNOWN_THING: Thing = ["Photo or file", "Image"];

function thingOfFile(name: string): Thing {
  if (/^stk-/i.test(name)) return ["Sticker", "Sticker"];
  if (/\.(?:jpe?g|png|webp|heic|gif)$/i.test(name)) return ["Photo", "Image"];
  if (/\.(?:mp4|mov|3gp|mkv)$/i.test(name)) return ["Video", "Video"];
  if (/\.(?:opus|ogg|m4a|aac|mp3|amr)$/i.test(name)) return ["Voice note", "Mic"];
  if (/\.vcf$/i.test(name)) return ["Contact", "User"];
  return [`File “${name}”`, "FileText"];
}

/**
 * What a voice note says of itself (team_chats.md §7.11 item 9). A note that
 * nobody read, and one whose reading never ended, keep the first label.
 */
const VOICE_LINES: Readonly<Record<string, string>> = {
  done: "Voice note",
  empty: "Voice note, no words in it",
  no_credits: "Voice note. Your organization is out of AI credits.",
  too_long: "Voice note, too long to read",
  failed: "Voice note, could not be read",
};

function voiceLine(state: string | null | undefined): string {
  return state && Object.hasOwn(VOICE_LINES, state) ? VOICE_LINES[state] : "Voice note, not brought in";
}

/**
 * True when the first line is the one of a phone, and no word of a person.
 * An export writes `IMG-1.jpg (file attached)` on Android and
 * `<attached: IMG-1.jpg>` on an iPhone. The live number sends the caption
 * alone, and some phones send the name again as the caption.
 */
function phoneLine(first: string, mediaName: string | null): boolean {
  const name = mediaName?.trim().toLowerCase();
  if (!name) return false;
  const line = first.trim().toLowerCase();
  if (line === name) return true;
  const named = /^<attached:(.*)>$/.exec(line)?.[1] ?? line.replace(/ \(file attached\)$/, "");
  return named.trim() === name;
}

export function messageView(m: ChatMessage): MessageView {
  if (m.kind === "deleted") return { quiet: "Deleted", icon: null, text: "" };
  if (m.kind === "voice") {
    return { quiet: voiceLine(m.voice), icon: "Mic", text: m.body.trim() };
  }
  if (m.kind !== "media") return { quiet: null, icon: null, text: m.body };

  const [first, ...rest] = m.body.split("\n");
  const line = first.trim().toLowerCase();
  if (m.file) {
    const text = phoneLine(first, m.media_name) ? rest.join("\n") : m.body;
    return { quiet: null, icon: null, text: text.trim() };
  }
  const placeholder = Object.hasOwn(PLACEHOLDERS, line) ? PLACEHOLDERS[line] : null;
  // The phone writes the name of the file on the first line. The rest is a caption.
  const named = m.media_name !== null && line.includes(m.media_name.toLowerCase());
  const [what, icon] = placeholder ?? (m.media_name ? thingOfFile(m.media_name) : UNKNOWN_THING);
  const caption = placeholder || named ? rest.join("\n") : m.body;
  return { quiet: `${what}, not brought in`, icon, text: caption.trim() };
}

/**
 * The words of a message that a quote shows, on one line. It leaves out the
 * line that a phone writes in place of a photo. A voice note gives "".
 */
export function quoteOf(body: string): string {
  const [first, ...rest] = body.trim().split("\n");
  const words = Object.hasOwn(PLACEHOLDERS, first.trim().toLowerCase()) ? rest.join(" ") : body;
  return words.replace(/\s+/g, " ").trim();
}

// ── Runs and days ───────────────────────────────────────────────────────────

export type ThreadItem =
  | { kind: "day"; key: string; label: string }
  /** A line of WhatsApp itself, such as "Arun added Meena". */
  | { kind: "note"; key: string; message: ChatMessage }
  /** `times` holes, apart from each other, in one time (TC-8a). */
  | { kind: "hole"; key: string; hole: Hole; times: number }
  /** The messages of one person in a row. */
  | { kind: "run"; key: string; sender: string; messages: ChatMessage[] };

/** The name that a run shows when the source gives none. */
export const NO_NAME = "Someone";

const ms = (iso: string) => new Date(iso).getTime();

/**
 * The holes between two messages as one time, and how many there are. Two that
 * touch count as one. The count matters: a quiet group with two short holes in
 * a week did not lose a week. *holes* holds one or more, by start.
 */
function oneHole(holes: readonly Hole[]): { hole: Hole; times: number } {
  let { from, to } = holes[0];
  let times = 1;
  for (const next of holes.slice(1)) {
    if (ms(next.from) > ms(to)) times += 1;
    if (ms(next.to) > ms(to)) to = next.to;
  }
  return { hole: { from, to }, times };
}

/**
 * The thread on the screen. A hole stands above the first message that is
 * later than its start. Holes with no message between them show as one line.
 */
export function threadItems(
  messages: readonly ChatMessage[],
  now: Date = new Date(),
  holes: readonly Hole[] = [],
): ThreadItem[] {
  const out: ThreadItem[] = [];
  let day: string | null = null;
  const left = [...holes].sort((a, b) => ms(a.from) - ms(b.from));
  const putHoles = (until: number) => {
    const here: Hole[] = [];
    while (left.length > 0 && ms(left[0].from) < until) here.push(left.shift()!);
    if (here.length > 0) {
      const { hole, times } = oneHole(here);
      out.push({ kind: "hole", key: `hole-${hole.from}`, hole, times });
    }
  };
  for (const m of messages) {
    putHoles(ms(m.sent_at));
    const key = dayKey(m.sent_at);
    if (key !== day) {
      day = key;
      out.push({ kind: "day", key: `day-${key}`, label: dayLine(m.sent_at, now) });
    }
    if (m.kind === "system") {
      out.push({ kind: "note", key: m.id, message: m });
      continue;
    }
    const sender = m.sender?.trim() || NO_NAME;
    const last = out[out.length - 1];
    if (last.kind === "run" && last.sender === sender) last.messages.push(m);
    else out.push({ kind: "run", key: m.id, sender, messages: [m] });
  }
  putHoles(Infinity);
  return out;
}

// ── Pages ───────────────────────────────────────────────────────────────────

export interface Thread {
  messages: ChatMessage[];
  hasOlder: boolean;
  hasNewer: boolean;
  holes: Hole[];
}

export function threadOf(page: MessagePage): Thread {
  return { messages: page.messages, hasOlder: page.has_older, hasNewer: page.has_newer, holes: page.holes };
}

/** The holes of two pages. A hole that both hold shows once. */
function joinHoles(a: readonly Hole[], b: readonly Hole[]): Hole[] {
  return [...new Map([...a, ...b].map((h) => [`${h.from} ${h.to}`, h])).values()];
}

/** A page of older messages goes on top. A message shows once. */
export function addOlder(thread: Thread, page: MessagePage): Thread {
  const here = new Set(thread.messages.map((m) => m.id));
  return {
    ...thread,
    messages: [...page.messages.filter((m) => !here.has(m.id)), ...thread.messages],
    hasOlder: page.has_older,
    holes: joinHoles(thread.holes, page.holes),
  };
}

/** A page of newer messages goes at the bottom. */
export function addNewer(thread: Thread, page: MessagePage): Thread {
  const here = new Set(thread.messages.map((m) => m.id));
  return {
    ...thread,
    messages: [...thread.messages, ...page.messages.filter((m) => !here.has(m.id))],
    hasNewer: page.has_newer,
    holes: joinHoles(thread.holes, page.holes),
  };
}

/** Read the next page before the person reaches the edge, in CSS pixels. */
export const EDGE_PX = 600;

export interface Box {
  scrollTop: number;
  scrollHeight: number;
  clientHeight: number;
}

export function nearTop(box: Box): boolean {
  return box.scrollTop < EDGE_PX;
}

export function nearEnd(box: Box): boolean {
  return box.scrollHeight - box.scrollTop - box.clientHeight < EDGE_PX;
}

/**
 * Where the box must stand after older messages went on top, so the message
 * that the person reads does not move.
 */
export function heldScrollTop(
  before: Pick<Box, "scrollTop" | "scrollHeight">,
  heightNow: number,
): number {
  return before.scrollTop + (heightNow - before.scrollHeight);
}

// ── Search ──────────────────────────────────────────────────────────────────

/** How much of a long message a search hit shows, and how much before the word. */
const SNIPPET = 220;
const LEAD = 60;

/** The part of a text around the first word of the search. */
export function snippet(text: string, words: string): string {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= SNIPPET) return flat;
  const low = flat.toLowerCase();
  const found = words
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => low.indexOf(w))
    .filter((i) => i >= 0);
  const at = found.length ? Math.min(...found) : 0;
  if (at <= LEAD) return `${flat.slice(0, SNIPPET)}…`;
  const start = flat.lastIndexOf(" ", at - LEAD) + 1 || at - LEAD;
  const end = start + SNIPPET;
  return `…${flat.slice(start, end)}${end < flat.length ? "…" : ""}`;
}
