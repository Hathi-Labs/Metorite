/**
 * typedAnswer — which waiting question a message from the composer answers.
 *
 * Owner report, 2026-10-23. The assistant asked "What is Venna's email?",
 * and the owner typed "Veena is the name" in the message box. It went as a
 * steer, so the run still waited on the card, and the status read "Waiting
 * for your answer" for minutes. A person who types while one question waits
 * is answering it, as in a chat with a colleague.
 *
 * The rule: the text answers a question only when exactly one question
 * waits and the run is parked on it. A card of several questions, two
 * waiting cards, an `ask_user` prompt that only takes picks, and a CRM card
 * keep the steer.
 *
 * ASK-1 (task 5887, owner report 2026-12-10): a steer no longer sits behind
 * the card. The SERVER closes a waiting question card on a new steer
 * (`ask_tools.watch_question`), and the run reads the words at once. So a
 * card of one question takes typed text even when the model asked for picks
 * only: the server opens the box on every card but a CRM one. A CRM card
 * keeps the steer, because its pick saves a CRM rule and typed words are no
 * pick. A card of several questions sends the picks made so far with the
 * steer (`cardPicksOf`), so the model asks again only for what is missing.
 * `question_resolved` folds the card in each tab (`questionResolvedFold`).
 *
 * Pure, so the node-env vitest holds it. Fence: `src/lib/typedAnswer.test.ts`.
 */

import type { ElicitationAnswers, ElicitationQuestion } from "./elicitationAnswer";
import { ASK_USER_HEADER, formattedAnswers } from "./elicitationAnswer";

/** The caption under the box when a send answers the waiting question. */
export const ANSWER_CAPTION = "Answers the question above";

interface Waits {
  answered?: string;
  declined?: boolean;
}

export interface TypedAnswerSources {
  /** An `ask_user` prompt. */
  userInput: (Waits & { requestId: string; allowFreeform: boolean; question?: string }) | null;
  /** A question card. Only one with a request id parks a run. */
  elicitation: (Waits & { requestId?: string; questions: readonly ElicitationQuestion[] }) | null;
}

export type TypedAnswerTarget = "userInput" | "elicitation" | null;

const waits = (w: Waits | null): boolean => !!w && w.answered === undefined && !w.declined;

// ── ASK-2 (task 5888): the message box is the answer box ─────────────────

/** The placeholder of the empty box while a question waits. */
export const ANSWER_PLACEHOLDER = "Type your answer, or pick one above";
/** The name of the Send control while a question waits. */
export const ANSWER_SEND_LABEL = "Answer";
/** The longest question that the caption names. The row is one line. */
const CAPTION_CAP = 80;

function oneLine(text: string): string {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length > CAPTION_CAP ? `${t.slice(0, CAPTION_CAP - 1)}…` : t;
}

/**
 * The caption over the box while a question waits, before any typing:
 * "Answering: <question>" (owner, 2026-12-10). Null when the words do not
 * answer a question: no question waits, two cards wait, an `ask_user` prompt
 * takes picks only, or a CRM card waits (its pick saves a rule, so words
 * steer). A card of several questions takes the words with its picks
 * (ASK-1), so it names the count.
 */
export function answeringCaption(s: TypedAnswerSources): string | null {
  const u = waits(s.userInput) ? s.userInput : null;
  const e = waits(s.elicitation) && s.elicitation?.requestId ? s.elicitation : null;
  if (u && e) return null;
  if (u) return u.allowFreeform && "question" in u && typeof u.question === "string" && u.question.trim()
    ? `Answering: ${oneLine(u.question)}` : null;
  if (!e || e.questions.length === 0 || e.questions.some((q) => q.crm_question)) return null;
  if (e.questions.length > 1) return `Answering: ${e.questions.length} questions`;
  const q = e.questions[0];
  return `Answering: ${oneLine(q.question || q.header || "the question above")}`;
}

/** The question that typed text answers, or null for a steer. */
export function typedAnswerTarget(s: TypedAnswerSources): TypedAnswerTarget {
  const u = waits(s.userInput) ? s.userInput : null;
  const e = waits(s.elicitation) && s.elicitation?.requestId ? s.elicitation : null;
  // Two waiting cards: the text cannot say which one it answers.
  if (u && e) return null;
  if (u) return u.allowFreeform ? "userInput" : null;
  if (e && e.questions.length === 1 && !e.questions[0].crm_question) return "elicitation";
  return null;
}

/** The picks of a waiting question card that ride a steer (ASK-1). */
export interface CardPicks {
  request_id: string;
  answer: string;
}

/**
 * The picks and typed text that the member made on a waiting card before
 * writing in the message box, or null when there are none. Only a card with
 * a request id parks a run, so only it sends picks.
 */
export function cardPicksOf(
  requestId: string | undefined,
  questions: readonly ElicitationQuestion[],
  picks: ElicitationAnswers | undefined,
): CardPicks | null {
  if (!requestId || !picks) return null;
  const kept: ElicitationAnswers = {};
  for (const q of questions) {
    const selected = picks[q.header]?.selected ?? [];
    const freeform = picks[q.header]?.freeform?.trim();
    if (selected.length || freeform) kept[q.header] = { selected, ...(freeform ? { freeform } : {}) };
  }
  if (Object.keys(kept).length === 0) return null;
  return { request_id: requestId, answer: formattedAnswers(kept) };
}

/** The event that closes a question card in each tab (`ask_tools`). */
/** ASK-1: the words that mean "stop" and nothing else. A copy of the
 *  server's `orchestrator.steer._BARE_STOPS`, held equal by
 *  `tests/unit/test_question_closes_on_steer.py`. Typed while a card waits,
 *  they never answer it: they go as a message, and the server ends the run. */
export const BARE_STOPS: ReadonlySet<string> = new Set([
  "stop", "halt", "cancel", "abort", "quit", "wait",
  "stop it", "stop please", "please stop", "stop now",
  "never mind", "nevermind", "cancel that", "abort it",
]);
const STOP_TRIM = /^[\s.!?,;:'"\u201c\u201d\u2018\u2019]+|[\s.!?,;:'"\u201c\u201d\u2018\u2019]+$/g;

/** True when *text* means "stop" and nothing else (`steer.is_bare_stop`). */
export function isBareStop(text: string): boolean {
  return BARE_STOPS.has((text || "").replace(STOP_TRIM, "").trim().toLowerCase());
}

export const QUESTION_RESOLVED = "question_resolved";

/** The line of a card that the member's chat message closed. */
export const ANSWERED_IN_CHAT = "Answered in the chat";

/**
 * How a `question_resolved` event folds the card. `answered` and `chat` lock
 * it as answered, `declined` locks it as "Not answered". A timeout and a
 * cancel leave it as it is: a click on it then goes out as a message.
 */
export function questionResolvedFold(answer: unknown): "answered" | "declined" | "chat" | null {
  if (answer === "ANSWERED") return "answered";
  if (answer === "DECLINED") return "declined";
  if (answer === "CLOSED_BY_MESSAGE") return "chat";
  return null;
}

/**
 * The card answers that typed text makes, in the shape the card submits. The
 * text answers beside what the member already put on the card (`picks`): the
 * ticks of a question with several choices, and the words of its own text
 * line. A pick of a question with one choice gives way to the text.
 */
export function typedAnswers(
  target: Exclude<TypedAnswerTarget, null>,
  text: string,
  questions: readonly ElicitationQuestion[] = [],
  picks?: ElicitationAnswers | null,
): ElicitationAnswers {
  const header = target === "userInput" ? ASK_USER_HEADER : (questions[0]?.header ?? ASK_USER_HEADER);
  const made = target === "elicitation" ? picks?.[header] : undefined;
  const ticks = questions[0]?.multiSelect ? made?.selected ?? [] : [];
  const freeform = [made?.freeform?.trim(), text.trim()].filter(Boolean).join("\n");
  return { [header]: { ...(ticks.length ? { selected: [...ticks] } : {}), freeform } };
}
