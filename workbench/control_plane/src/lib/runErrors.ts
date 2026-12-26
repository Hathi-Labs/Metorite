import { productName } from "@/lib/brand";

/**
 * What a failed chat turn says to the member: one stable code, and our words.
 *
 * Owner report, 2026-10-08. A Projects chat showed the member the raw Python
 * repr of an `APIConnectionError`, with a class name that ran past the edge
 * of the box, and then told them to run `sudo journalctl` on our server.
 *
 * ## The rule
 *
 * The SERVER names the failure, because it holds the exception
 * (`packages/acb_llm/acb_llm/run_errors.py`). This file maps the name to
 * words. **Nothing here parses a Python repr.** The raw text travels beside
 * the code, and the card shows it only inside the "Show full error" fold.
 *
 * `RUN_ERROR_WORDS` must hold every code in the Python `RUN_ERROR_CODES`.
 * `tests/unit/test_run_errors.py` reads this file and fails when they differ.
 * A code this file does not know draws the `unknown` words.
 *
 * Fences: `runErrors.test.ts` (the words, the fold, the retry target, and
 * no operator text for anyone) and `tests/unit/test_run_errors.py` (the
 * vocabulary).
 *
 * ⚠️ **No member sees an operator instruction, admin or not.** The org
 * admin flag is true for the admin of EVERY customer org, so it cannot
 * mark Metorite staff. The card shows the ref, and staff grep the logs
 * for it (owner call on PR #733, 2026-10-08).
 */

export type RunErrorCode =
  | "connection"
  | "timeout"
  | "rate_limited"
  | "credits"
  | "model_refused"
  | "permission"
  | "cancelled"
  | "run_in_progress"
  | "signed_out"
  | "updating"
  | "interrupted"
  | "run_restarted"
  | "run_restarted_steered"
  | "answer_in_other_account"
  | "too_many_runs"
  | "ai_unavailable"
  | "answered_once"
  | "answered_by_you"
  | "credit_cap"
  | "forwarded_thread"
  | "answer_cap"
  | "no_seat"
  | "org_suspended"
  | "no_org"
  | "unknown";

export interface RunErrorWords {
  title: string;
  body: string;
  /** False where pressing Retry cannot help, so the card offers none. */
  retry: boolean;
  /** `notice`: nothing failed for good, so the card draws as a status, not
   *  an error, and has no raw text to fold. Absent means `error`. */
  tone?: "notice";
  /** The button's words, where "Retry" is not the right verb. */
  action?: string;
}

/** The member's words for each code. Product words, no class names. */
export const RUN_ERROR_WORDS: Record<RunErrorCode, RunErrorWords> = {
  connection: {
    title: "Connection lost",
    body:
      `${productName()} lost its connection while answering. This usually happens when the app updates. ` +
      "Your message is saved. Press Retry.",
    retry: true,
  },
  timeout: {
    title: "The answer took too long",
    body:
      "The AI did not answer in time. Your message is saved. Press Retry. " +
      "If it happens again, ask for a smaller piece of work.",
    retry: true,
  },
  rate_limited: {
    title: "The AI is busy",
    body: "The AI service has too many requests right now. Wait a minute, then press Retry.",
    retry: true,
  },
  credits: {
    title: "Out of AI credits",
    body:
      "Your organization is out of AI credits. An admin can add credits in Settings, Billing. " +
      "Your message is saved.",
    retry: false,
  },
  model_refused: {
    title: "The AI could not take this request",
    body:
      "The AI model refused this request. Try a shorter message, or start a new chat " +
      "if this conversation is long.",
    retry: true,
  },
  permission: {
    title: "Not allowed",
    body:
      `${productName()} refused this request. You may not have access to it. ` +
      "Ask an admin of your organization.",
    retry: false,
  },
  // Task 6818: three 403s of the AI Router, each with its own cause.
  no_seat: {
    title: "You have no seat",
    body:
      `You need a seat in ${productName()} to use the AI. ` +
      "Ask an admin of your organization to give you one.",
    retry: false,
  },
  // The Router says it for a suspended, a cancelled and a deleted organization,
  // so the words hold for each. A payment alone does not open one again: our
  // operator does (`customer_console/payments.py`, fulfil). So support is the way.
  org_suspended: {
    title: "Your organization is not active",
    body:
      "Your organization is suspended or closed, so the AI cannot answer. " +
      `Ask an owner or an admin of your organization to contact ${productName()} support.`,
    retry: false,
  },
  // ⚠️ The Router does not say why it found none, because the answer would show
  // who is a member where. So these words say only that it found none, and they
  // never hint at another organization.
  no_org: {
    title: "Your organization was not found",
    body:
      "The AI could not find an organization for your account, so it did not answer. " +
      "Ask an admin of your organization to check your access.",
    retry: false,
  },
  // STU-J3b-2b: a 403 `build_cap_exceeded`, the cap of a Studio build.
  credit_cap: {
    title: "Credit cap reached",
    body:
      `This build used its 500 credits, so ${productName()} stopped. Your draft is saved. ` +
      "An admin can see the spend in Settings, Billing.",
    retry: false,
  },
  // RUN-CEIL-1 (task 4718): a 403 `run_ceiling_exceeded`. One answer used its
  // credits. The reply stays in the chat (`settleFailedTurn`), and Continue goes
  // on from it (`retryPlan`). The last line of the reply says what the chat
  // keeps, so the notice promises nothing. It holds no number, because an
  // organization can have another limit.
  answer_cap: {
    title: "This answer reached its limit",
    body:
      "It used the credits that one answer may use, so it stopped. " +
      "Press Continue to carry on, or ask for a smaller part.",
    retry: true,
    tone: "notice",
    action: "Continue",
  },
  cancelled: {
    title: "Stopped",
    body: "This answer stopped before it finished. Press Retry to ask again.",
    retry: true,
  },
  run_in_progress: {
    title: "Another answer is in progress",
    body:
      "Someone else in this conversation has an answer in progress. Nothing was lost. " +
      "Wait for it to finish, then press Retry.",
    retry: true,
  },
  signed_out: {
    title: "Signed out",
    body: "Your session ended. Sign in again, then send your message again.",
    retry: false,
  },
  // A restart (incident 2026-10-09, `lib/chatRecovery.ts`). Three notices,
  // not errors: nothing is lost, and each one says what happens next.
  updating: {
    title: `${productName()} is updating`,
    body: "Your message will send when it is back. You can also press Retry.",
    retry: true,
    tone: "notice",
  },
  interrupted: {
    title: "The assistant was interrupted by an update",
    body: "Its reply so far is saved. Press Continue to pick up where it stopped.",
    retry: true,
    tone: "notice",
    action: "Continue",
  },
  // The chat sends the answer when it draws this notice, so the words say
  // what HAS happened (owner report, 2026-10-13). RESUME-3a (§4.12.4 item 5):
  // only a card that cannot resume comes here now, and nothing restarted.
  run_restarted: {
    title: "The chat had stopped waiting",
    body: "Your answer went to it as a new message.",
    retry: false,
    tone: "notice",
  },
  // The resend met a live run, so it steered that run (#920, review of
  // #942). The server folded it into the reply that runs now.
  run_restarted_steered: {
    title: "The chat had stopped waiting",
    body: "Your answer went into the current reply.",
    retry: false,
    tone: "notice",
  },
  // WS-51 S2: the card belongs to another account. Nothing was sent.
  // `{account}` is the account's address, from the notice's `raw`. These are
  // the words when this browser holds no slot for that account, so the
  // notice only informs. With a slot, the chat draws
  // `otherAccountSwitchWords` instead: a card with a Switch button (owner
  // call, 2026-10-18).
  answer_in_other_account: {
    title: "This question is for another account",
    body: "Your answer was not sent. Sign in to {account} from the account menu to answer it.",
    retry: false,
    tone: "notice",
  },
  // WS-51 D-3: the member already has the most runs the cap allows. Nothing
  // was sent, saved or started, and the words go back to the composer. The
  // button opens the activity panel, so the member can stop a run. It is not
  // a retry, and nothing sends again by itself. `{limit}` is the cap, from
  // the refusal's own body (`runCapFromRaw`).
  too_many_runs: {
    title: "Too many assistants running",
    body: "You have {limit} assistants running. Wait for one to finish or stop one, then send again.",
    retry: true,
    tone: "notice",
    action: "Open activity",
  },
  // AO-3 (incident 2026-11-17): the AI could not answer at all. The server
  // names it when the Router answers 502 or 503 (every model refused, or it
  // was down). Nothing of the member's is lost, so it draws as a notice, with
  // the resting elephant (`AiRestingCardView`) and one "Try again". The words
  // name no vendor, no tier and no credits: the member cannot act on those.
  ai_unavailable: {
    title: "The AI is taking a breather",
    body:
      "It cannot answer right now. This is on our side, not yours. " +
      "Your message is saved, so try again in a few minutes.",
    retry: true,
    tone: "notice",
    action: "Try again",
  },
  // HRD-16: a run already took an answer for this card, from another device
  // or a double tap. The gateway refused the repeat with 409
  // `answered_once`, and the chat sent nothing again. Nothing is lost, so the
  // notice only informs (owner decision, 2026-11-23).
  answered_once: {
    title: "Someone already answered this",
    body: "Your answer was not sent, because the question was already answered.",
    retry: false,
    tone: "notice",
  },
  // Task 4036: the run already took THIS member's answer, and the response
  // to the first tap was lost. The words stay out of the composer, because a
  // send of them would act twice. Nothing is lost, so the notice only informs.
  answered_by_you: {
    title: "You already answered this",
    body: "Your answer was not sent again, because the assistant already has it.",
    retry: false,
    tone: "notice",
  },
  // Task 4731 (WB-45 follow-up): the gateway refused a web run with 409
  // `forwarded_thread`, because the thread holds a message that was
  // forwarded on WhatsApp (`_refuse_forward_thread`). The refusal holds for
  // as long as the thread exists, so Retry can never pass, and the card
  // offers none. Its body is the gateway's own `FORWARD_THREAD_REFUSAL`.
  forwarded_thread: {
    title: "This chat cannot go on here",
    body:
      "This chat holds a message that was forwarded on WhatsApp. " +
      "Start a new chat to go on in the web app.",
    retry: false,
  },
  unknown: {
    title: "Something went wrong",
    body: `${productName()} could not finish this answer. Press Retry. If it happens again, tell your admin.`,
    retry: true,
  },
};

/**
 * True for a notice that only informs: it has no button, because nothing is
 * lost and the member has nothing to do. The chat draws it as a slim line
 * with a Dismiss control (owner report, 2026-10-17). A notice with an action,
 * and every error, keeps its card until the member acts.
 */
export function isInfoOnlyNotice(words: RunErrorWords): boolean {
  return words.tone === "notice" && !words.retry && !words.action;
}

/**
 * The other-account notice when this browser holds a slot for that account
 * (owner call, 2026-10-18). Dismissing the info-only line left the member
 * stuck, because only the other account can answer the question. So the
 * notice has an action, the switch, and keeps its card until the member
 * acts (`isInfoOnlyNotice` is false). `account` is the slot's address, and
 * the button carries it.
 */
export function otherAccountSwitchWords(account: string): RunErrorWords {
  return {
    title: RUN_ERROR_WORDS.answer_in_other_account.title,
    body: "Your answer was not sent. Switch to {account} to answer it.",
    retry: true,
    tone: "notice",
    action: `Switch to ${account.trim()}`,
  };
}

/**
 * The other-account notice when that account is the active one now, such as
 * after a switch in another tab (review of #1131). Nothing to switch, so the
 * notice only informs, and tells the member to answer again.
 */
export const OTHER_ACCOUNT_ACTIVE_WORDS: RunErrorWords = {
  title: "You can answer this question now",
  body: "{account} is the active account now. Answer the question again.",
  retry: false,
  tone: "notice",
};

/**
 * The body of a notice, with `{account}` filled in from its `raw` text
 * (WS-51 S2). A body with no placeholder is returned as it is.
 */
export function noticeBody(words: RunErrorWords, raw: string): string {
  if (words.body.includes("{limit}")) {
    const cap = runCapFromRaw(raw);
    return words.body.replace("{limit}", cap ? String(cap.limit) : "too many");
  }
  return words.body.replace("{account}", raw.trim() || "the account that asked");
}

/** The run cap's refusal (WS-51 D-3), as the gateway sends it. */
export interface RunCapRefusal {
  limit: number;
  /** The thread ids of the member's live runs. */
  running: string[];
}

/**
 * Read the gateway's 429 `too_many_runs` body: the bare JSON, or the chat
 * route's SSE error frame that carries it. Anything else is null.
 */
export function runCapFromRaw(raw: string): RunCapRefusal | null {
  let text = raw.trim();
  const frame = /^data:\s*(\{[\s\S]*\})\s*$/.exec(text);
  if (frame) {
    try {
      const evt = JSON.parse(frame[1]) as { content?: unknown };
      text = String(evt.content ?? "").trim();
    } catch {
      return null;
    }
  }
  try {
    const body = JSON.parse(text) as { error?: unknown; limit?: unknown; running?: unknown };
    if (body?.error !== "too_many_runs") return null;
    const limit = Number(body.limit);
    return {
      limit: Number.isFinite(limit) && limit > 0 ? Math.floor(limit) : 0,
      running: Array.isArray(body.running) ? body.running.map(String) : [],
    };
  } catch {
    return null;
  }
}

/** What the error card draws. Stored in the thread as `__ERROR__<json>`. */
export interface RunErrorView {
  code: RunErrorCode;
  /** A short id the server also logged, or null when no server named one. */
  ref: string | null;
  /** The raw failure text. Shown inside the fold, and copied, only. */
  raw: string;
  /** The HTTP status of a refused REQUEST (task 5635). Absent for an error
   *  inside a stream. `refusalWordsFor` reads it. */
  status?: number;
  /** The id of the member's turn that the server refused (task 5635). Retry
   *  sends that same turn again, so the server saves no second row. */
  turnId?: string;
  /** When the one automatic retry of a 503 goes (epoch ms), if one waits. */
  retryAt?: number;
}

/**
 * The words of a refused chat request (task 5635, incident 2026-12-08).
 *
 * A new chat's first run got 403, and the chat showed nothing. A member on a
 * chat of another organization got 403 seven times in one second, and saw
 * nothing. Now each refusal of `/api/agent/chat` or of
 * `/api/chat/sessions/{id}/messages` shows one row with these words and a
 * Retry button.
 *
 * ⚠️ The 403 words are ONE constant, because the owner has an open question
 * on them. They name no other organization and no other member. Change the
 * words here only. Fence: `chatRefusal.test.ts`.
 */
export const CHAT_REFUSAL_WORDS = {
  forbidden: {
    title: "You cannot open this chat",
    body:
      "You cannot open this chat in this organization. If it belongs to another " +
      "organization, switch to it, or start a new chat.",
    retry: true,
  },
  /** The gateway's 403 `no_membership` (task 6025): the no-company screen's words. */
  noMembership: {
    title: "This address is not a member of any company here",
    body: "Sign in with another address, or ask an admin to invite this one.",
    retry: false,
  },
  /** `assert_can_run_agent_in_session` (task 6875): the member can open the
   *  chat, and a rule of the shared chat stops the run. A retry changes nothing. */
  roomSize: {
    title: "Too many people can read this chat",
    body:
      "The assistant does not work in a chat that so many people can read. " +
      "Start a new chat, or share this one with fewer people.",
    retry: false,
  },
  roomAccess: {
    title: "Someone in this chat cannot use this assistant",
    body:
      "Everyone in a shared chat reads the answer, so each person must have access " +
      "to the assistant. Ask an admin for the access, or start a new chat.",
    retry: false,
  },
  hiddenReply: {
    title: "Someone in this chat cannot read an earlier reply",
    body:
      "The assistant could repeat that reply to them, so it does not work in this chat. " +
      "Start a new chat to go on.",
    retry: false,
  },
  /** The gateway's 410 `chat_deleted` (task 6075): another tab or device
   *  still shows the chat. Nothing failed, so it draws as a slim notice. */
  deleted: {
    title: "This chat was deleted",
    body: "Start a new chat to go on.",
    retry: false,
    tone: "notice",
  },
  unavailable: {
    title: "Could not reach this chat",
    body: "We could not reach this chat just now. Try again in a moment.",
    retry: true,
  },
  server: {
    title: "Something went wrong",
    body: "Something went wrong on our side. Try again.",
    retry: true,
  },
} as const satisfies Record<string, RunErrorWords>;

/**
 * A 403 that names the member's ROLE in a room the member can read, such as
 * a viewer who may not send (`RoomAccess.denied` in `gateway/rooms.py`). It
 * is not a refusal of the chat, so the chat words do not fit it.
 */
export function isRoomRoleRefusal(raw: string): boolean {
  return /in this room, which cannot/i.test(raw);
}

/**
 * The words for a refused request, or null when the code's own words fit.
 * Only a view with a `status` gets them: a 403 that refused the chat, a 503,
 * or another 5xx that has no better code.
 */
export function refusalWordsFor(view: RunErrorView): RunErrorWords | null {
  const status = view.status;
  if (typeof status !== "number") return null;
  if (status === 410) return CHAT_REFUSAL_WORDS.deleted;
  if (status === 403) {
    if (/\bno_membership\b/.test(view.raw)) return CHAT_REFUSAL_WORDS.noMembership;
    if (/people can read this chat, so no agent runs/.test(view.raw)) return CHAT_REFUSAL_WORDS.roomSize;
    if (/not runnable by every participant/.test(view.raw)) return CHAT_REFUSAL_WORDS.roomAccess;
    if (hiddenReplyOf(view.raw)) return CHAT_REFUSAL_WORDS.hiddenReply;
    return view.code === "permission" && !isRoomRoleRefusal(view.raw) ? CHAT_REFUSAL_WORDS.forbidden : null;
  }
  if (status === 503) return view.code === "connection" ? CHAT_REFUSAL_WORDS.unavailable : null;
  if (status >= 500 && (view.code === "unknown" || view.code === "connection")) return CHAT_REFUSAL_WORDS.server;
  return null;
}

/** True for the 403 of a chat with a reply that one person may not read (task 6875). */
export function hiddenReplyOf(raw: string): boolean {
  return /holds a reply that a person in it may not read/.test(raw);
}

/** The longest wait the chat takes from a `Retry-After` header. */
export const RETRY_AFTER_MAX_MS = 30_000;

/**
 * A `Retry-After` header as a wait in ms: whole seconds, or an HTTP date.
 * Null when it is absent or bad. The wait is held between 1 s and
 * `RETRY_AFTER_MAX_MS`.
 */
export function retryAfterMs(header: string | null | undefined, now: number = Date.now()): number | null {
  const v = (header ?? "").trim();
  if (!v) return null;
  let ms: number;
  if (/^\d+$/.test(v)) ms = Number(v) * 1000;
  else {
    const at = Date.parse(v);
    if (!Number.isFinite(at)) return null;
    ms = at - now;
  }
  return Math.min(Math.max(ms, 1000), RETRY_AFTER_MAX_MS);
}

/**
 * The header that names a 503 of the gateway's room check (task 5635). The
 * gateway sets it in `RoomAccess.refusal_headers` (`gateway/rooms.py`). The
 * chat proxies pass it on.
 */
export const REFUSAL_MARKER_HEADER = "x-refusal";

/** The value of `REFUSAL_MARKER_HEADER` on a 503 of the room check. */
export const ROOM_CHECK_REFUSAL = "room_check";

/**
 * The `Retry-After` of a room-check 503, or null for any other answer.
 *
 * Caddy's deploy page, the gateway's `db_busy` 503 and its directory 503
 * also send a `Retry-After`. Those are an app update, so the chat must not
 * read them as a refusal. Each read of a chat answer goes through this
 * function, so only an answer with the marker gives a value. Fence:
 * `chatRefusal.test.ts` ("only the room-check marker").
 */
export function roomCheckRetryAfter(headers: Pick<Headers, "get"> | null | undefined): string | null {
  const marker = headers?.get?.(REFUSAL_MARKER_HEADER) ?? null;
  if ((marker ?? "").trim().toLowerCase() !== ROOM_CHECK_REFUSAL) return null;
  return headers?.get?.("retry-after") ?? null;
}

/**
 * Does the chat show NO row for this refused load or save (task 5635)? A
 * 403 that names the member's role in a room they can read shows none: the
 * chat is open to them. `showSyncRefusal` and the save line both ask this.
 * The save line stops only for a refusal with a row, because the row's
 * Retry is the one way the line opens again.
 */
export function syncRefusalHidesRow(status: number | null, text: string): boolean {
  return status === 403 && isRoomRoleRefusal(text);
}

/**
 * Does a refused load, save or poll of a chat show its row (task 5635)?
 * Yes for a 403, for a 503 that names a Retry-After (the gateway's room
 * check could not answer), and for any other 5xx. The caller passes the
 * value of `roomCheckRetryAfter`, never the raw header. No for an app update: a
 * 502, a 504 or a bare 503. The shell shows its own notice for those, and
 * the chat goes on as before.
 */
export function refusalShowsRow(status: number, retryAfter: string | null | undefined): boolean {
  // 410: the member deleted the chat on another tab or device (task 6075).
  if (status === 403 || status === 410) return true;
  if (status === 503) return retryAfterMs(retryAfter) !== null;
  return status >= 500 && status !== 502 && status !== 504;
}

export function isRunErrorCode(v: unknown): v is RunErrorCode {
  return typeof v === "string" && Object.prototype.hasOwnProperty.call(RUN_ERROR_WORDS, v);
}

/**
 * The code for an HTTP status the chat route received.
 *
 * Mirrors `classify_status` in `run_errors.py`, for the failures that never
 * reached the executor (the gateway refused the request, or the route could
 * not reach it). `runErrors.test.ts` pins the same table.
 *
 * Three statuses differ on purpose, because here they come from the GATEWAY,
 * not from the model. A 401 is the member's session (`signed_out`). A 404 is
 * a missing session or route, not a model that refused (`unknown`). A 502 or
 * a 503 is the app itself, which is updating (`connection`). On the server
 * the same statuses come from the AI Router (`ai_unavailable`, AO-3).
 */
export function codeForStatus(status: number): RunErrorCode {
  if (status === 402) return "credits";
  if (status === 403) return "permission";
  if (status === 429) return "rate_limited";
  if (status === 409) return "run_in_progress";
  if (status === 401) return "signed_out";
  if (status === 408 || status === 504) return "timeout";
  if (status === 400 || status === 413 || status === 422) return "model_refused";
  if (status === 502 || status === 503) return "connection";
  return "unknown";
}

/**
 * The code for a refusal from the gateway, read from its status AND body.
 *
 * A 429 is the AI service that is busy (`rate_limited`), except the run cap
 * (WS-51 D-3), whose body names `too_many_runs`. The chat route calls this,
 * so the frame it sends carries the right code.
 */
export function codeForGatewayRefusal(status: number, body: string): RunErrorCode {
  if (status === 429 && runCapFromRaw(body)) return "too_many_runs";
  if (status === 409 && forwardedThreadOf(body)) return "forwarded_thread";
  return codeForStatus(status);
}

/**
 * True for the gateway's 409 `forwarded_thread` body (WB-45, task 4731):
 * `{"detail": {"error": "forwarded_thread", ...}}`, bare or inside the chat
 * route's SSE error frame. Any other body is false, so a plain 409 stays
 * `run_in_progress`.
 */
export function forwardedThreadOf(raw: string): boolean {
  let text = raw.trim();
  const frame = /^data:\s*(\{[\s\S]*\})\s*$/.exec(text);
  if (frame) {
    try {
      const evt = JSON.parse(frame[1]) as { content?: unknown };
      text = String(evt.content ?? "").trim();
    } catch {
      return false;
    }
  }
  // The `/agent/run` path prefixes its text with "Gateway error: ".
  const start = text.indexOf("{");
  if (start < 0) return false;
  try {
    const body = JSON.parse(text.slice(start)) as { detail?: { error?: unknown } };
    const d = body?.detail;
    return !!d && typeof d === "object" && d.error === "forwarded_thread";
  } catch {
    return false;
  }
}

/**
 * A stream error frame, thrown out of the SSE loop with its code intact.
 * The message stays the raw text, for the fold.
 */
export class ChatRunError extends Error {
  readonly code: RunErrorCode;
  readonly ref: string | null;
  constructor(raw: string, code: unknown, ref: unknown) {
    super(raw);
    this.name = "ChatRunError";
    this.code = isRunErrorCode(code) ? code : "unknown";
    this.ref = typeof ref === "string" && ref ? ref : null;
  }
}

/**
 * The view for a failed turn.
 *
 * A failed REQUEST (`status` set) carries the route's SSE error frame as its
 * body, so the frame's own code wins, then the status. A stream error
 * carries its code on the `ChatRunError`.
 */
export function runErrorView(a: {
  raw: string;
  code?: unknown;
  ref?: unknown;
  status?: number | null;
}): RunErrorView {
  let raw = a.raw;
  let code: unknown = a.code;
  let ref: unknown = a.ref;
  const frame = /^\s*data:\s*(\{[\s\S]*\})\s*$/.exec(raw);
  if (frame) {
    try {
      const evt = JSON.parse(frame[1]) as { type?: string; content?: unknown; code?: unknown; ref?: unknown };
      if (evt.type === "error") {
        raw = String(evt.content ?? raw);
        code = code ?? evt.code;
        ref = ref ?? evt.ref;
      }
    } catch {
      /* not a frame; keep the text as it is */
    }
  }
  const named: RunErrorCode = isRunErrorCode(code)
    ? code
    : typeof a.status === "number"
      ? codeForStatus(a.status)
      : "unknown";
  return {
    code: named,
    ref: typeof ref === "string" && ref ? ref : null,
    raw,
    // Task 5635: the card reads the status for the words of a refusal.
    ...(typeof a.status === "number" ? { status: a.status } : {}),
  };
}

/** Read a stored `__ERROR__` payload back. Anything malformed is `unknown`. */
export function parseStoredRunError(json: string): RunErrorView {
  try {
    const v = JSON.parse(json) as Partial<RunErrorView>;
    return {
      code: isRunErrorCode(v.code) ? v.code : "unknown",
      ref: typeof v.ref === "string" && v.ref ? v.ref : null,
      raw: typeof v.raw === "string" ? v.raw : "",
      ...(typeof v.status === "number" ? { status: v.status } : {}),
      ...(typeof v.turnId === "string" && v.turnId ? { turnId: v.turnId } : {}),
      ...(typeof v.retryAt === "number" ? { retryAt: v.retryAt } : {}),
    };
  } catch {
    return { code: "unknown", ref: null, raw: json };
  }
}
