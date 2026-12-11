/**
 * The offer line of a new request (`chat_organization.md` §7.4, CO-19b).
 *
 * When the typed words look like a new piece of work, one line shows above
 * the message box: "Looks like a new request · Start it in a new chat". A tap
 * moves the message, as Ctrl+Shift+Enter does (`lib/chatMove.ts`). Enter
 * never moves a message.
 *
 * The owner chose the strict rule, with no AI call (2026-12-11). So this file
 * is pure and runs in the browser. It makes no request, and it costs no
 * credit. The judge offers only when ALL of these hold:
 *
 * 1. the message has `OFFER_MIN_WORDS` words or more,
 * 2. its first word is an action verb of `ACTION_VERBS`,
 * 3. no word of `POINT_BACK_WORDS` is among its first `POINT_BACK_SPAN` words,
 * 4. it has a subject word, and it shares no subject word with the chat (the
 *    title and the recent messages that the browser already holds).
 *
 * The subject words follow the CO-4 fingerprint of the gateway
 * (`gateway/chat_join_shadow.py`, `fingerprint`): letters only, three or more,
 * no stop word, and a plural `s` goes. When the rule cannot tell, it does not
 * offer. `offerShown` adds the gates of the chat itself.
 *
 * Fence (R7): `chatMoveOffer.test.ts`.
 */

/** The words of the line. */
export const OFFER_COPY = {
  lead: "Looks like a new request",
  /** No reply runs: the move opens a new chat. */
  act: "Start it in a new chat",
  /** A reply runs: the new job starts beside it, and both run. */
  actRunning: "Start it alongside",
} as const;

/** The fewest words of a message that the line offers for. */
export const OFFER_MIN_WORDS = 8;

/** How many first words the point-back check reads. */
export const POINT_BACK_SPAN = 8;

/** How many of the newest messages of the chat the subject check reads. */
export const RECENT_MESSAGES = 12;

/** The most characters of one text that the subject check reads. */
export const TEXT_CHARS = 4000;

/**
 * The action verbs that can start a new request. Only the FIRST word counts.
 * "set up" is two words: `set` counts only when `up` comes after it.
 * Keep this the one list. The test reads it.
 */
export const ACTION_VERBS: readonly string[] = [
  "add",
  "analyse",
  "analyze",
  "arrange",
  "book",
  "build",
  "calculate",
  "compare",
  "compose",
  "create",
  "design",
  "draft",
  "email",
  "estimate",
  "file",
  "find",
  "generate",
  "invite",
  "list",
  "make",
  "organise",
  "organize",
  "outline",
  "plan",
  "prepare",
  "research",
  "review",
  "schedule",
  "send",
  "set up",
  "summarise",
  "summarize",
  "translate",
  "write",
];

/** Words that point back to the chat. One among the first words hides the line. */
export const POINT_BACK_WORDS: readonly string[] = [
  "again",
  "also",
  "it",
  "same",
  "that",
  "them",
  "these",
  "this",
  "those",
];

/** Common words that say nothing about a subject. The CO-4 list of the gateway. */
const STOP_WORDS: ReadonlySet<string> = new Set([
  "the", "and", "for", "are", "but", "not", "you", "all", "any", "can", "had", "her", "was",
  "one", "our", "out", "has", "him", "his", "how", "man", "new", "now", "old", "see", "two",
  "way", "who", "its", "did", "get", "may", "say", "she", "too", "use", "that", "with",
  "have", "this", "will", "your", "from", "they", "know", "want", "been", "good", "much",
  "some", "time", "very", "when", "come", "here", "just", "like", "long", "make", "many",
  "more", "only", "over", "such", "take", "than", "them", "well", "were", "what", "about",
  "after", "again", "also", "could", "each", "even", "first", "into", "most", "other",
  "should", "their", "there", "these", "thing", "think", "those", "through", "where",
  "which", "while", "would", "please", "thanks", "thank", "help", "need", "tell", "show",
  "give", "find", "hello", "okay", "yes", "lets", "today", "tomorrow", "yesterday",
]);

/** The shortest subject word. */
const WORD_MIN = 3;

const VERB_SET: ReadonlySet<string> = new Set(ACTION_VERBS.filter((v) => !v.includes(" ")));
const POINT_BACK_SET: ReadonlySet<string> = new Set(POINT_BACK_WORDS);

/** The words of a text, in order, lower case, with no punctuation at either end. */
export function wordsOf(text: string): string[] {
  return text
    .toLowerCase()
    .split(/\s+/)
    .map((w) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ""))
    .filter((w) => w.length > 0);
}

/** A plain stem: a plural `s` goes, so `invoices` meets `invoice`. */
function stem(word: string): string {
  return word.length > 4 && word.endsWith("s") && !word.endsWith("ss") ? word.slice(0, -1) : word;
}

/**
 * The subject words of a text: letters only, `WORD_MIN` or more, no stop
 * word, no action verb and no point-back word. A plural `s` goes.
 */
export function subjectWords(text: string): Set<string> {
  const found = new Set<string>();
  for (const raw of text.slice(0, TEXT_CHARS).toLowerCase().match(/\p{L}+/gu) ?? []) {
    if (raw.length < WORD_MIN || STOP_WORDS.has(raw) || VERB_SET.has(raw) || POINT_BACK_SET.has(raw)) {
      continue;
    }
    found.add(stem(raw));
  }
  return found;
}

/** Does the message start with an action verb of `ACTION_VERBS`? */
export function startsWithAction(words: readonly string[]): boolean {
  const first = words[0];
  if (!first) return false;
  if (first === "set") return words[1] === "up";
  return VERB_SET.has(first);
}

/** Is a point-back word among the first `POINT_BACK_SPAN` words? */
export function pointsBack(words: readonly string[]): boolean {
  return words.slice(0, POINT_BACK_SPAN).some((w) => POINT_BACK_SET.has(w));
}

/**
 * The strict judge: do the typed words look like a new piece of work, apart
 * from this chat? *chatTexts* are the title and the recent messages that the
 * browser holds. A chat with no subject word cannot be told apart, so it
 * gets no offer.
 */
export function looksLikeNewRequest(text: string, chatTexts: readonly string[]): boolean {
  const words = wordsOf(text);
  if (words.length < OFFER_MIN_WORDS) return false;
  if (!startsWithAction(words)) return false;
  if (pointsBack(words)) return false;
  const mine = subjectWords(text);
  if (mine.size === 0) return false;
  const chat = new Set<string>();
  for (const t of chatTexts) for (const w of subjectWords(t)) chat.add(w);
  if (chat.size === 0) return false;
  for (const w of mine) if (chat.has(w)) return false;
  return true;
}

/** The texts of the chat that the judge reads: the title, then the newest messages. */
export function chatTextsOf(
  title: string | null | undefined,
  messages: ReadonlyArray<{ role: string; content: string }>,
): string[] {
  const recent = messages
    .filter((m) => m.role === "user" || m.role === "assistant")
    .slice(-RECENT_MESSAGES)
    .map((m) => m.content);
  return title ? [title, ...recent] : recent;
}

/**
 * Does the chat show the offer line? Every gate must hold, then the judge.
 *
 * - `flagOn`: the shell read said `chat_move_offer` (needs `CHAT_MOVE_ORGS` too).
 * - `canMove`: the dock passed the move. An app rail and a Studio build
 *   thread get no move, so they get no line.
 * - `ownAssistant`: the member's own assistant, never a group chat.
 * - `waiting`: a question or an approval waits on the member.
 * - `loading`: the history still loads.
 */
export function offerShown(a: {
  flagOn: boolean;
  canMove: boolean;
  ownAssistant: boolean;
  room: boolean;
  waiting: boolean;
  loading: boolean;
  text: string;
  chatTexts: readonly string[];
}): boolean {
  if (!a.flagOn || !a.canMove || !a.ownAssistant || a.room || a.waiting || a.loading) return false;
  return looksLikeNewRequest(a.text, a.chatTexts);
}

/** The words of the act: "Start it alongside" while a reply runs. */
export function offerAct(runActive: boolean): string {
  return runActive ? OFFER_COPY.actRunning : OFFER_COPY.act;
}
