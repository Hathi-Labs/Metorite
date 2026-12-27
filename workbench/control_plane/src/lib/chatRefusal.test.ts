/**
 * A refused chat request shows ONE row, with plain words and Retry (task 5635).
 *
 * Incident 2026-12-08. A new chat's first run got 403, and the chat showed
 * nothing. A member on a chat of another organization sent seven saves in
 * one second, each refused with 403, and saw nothing. These tests hold the
 * fix. Each names the mutation it was run against.
 */
import React, { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ErrorCardView } from "@/components/ChatErrorCard";
import { isUpdateOutage } from "@/lib/chatRecovery";
import { getSessionState, setSessionState, type ChatMessage } from "@/lib/chatStore";
import {
  CHAT_SYNC_REFUSAL_ID,
  autoRetryWait,
  clearSyncRefusal,
  refusalViewOf,
  refusedTurnOf,
  resetAutoRetries,
  settleFailedTurn,
  showSyncRefusal,
} from "@/lib/chatTurnFailure";
import {
  CHAT_REFUSAL_WORDS,
  RUN_ERROR_WORDS,
  codeForGatewayRefusal,
  parseStoredRunError,
  refusalShowsRow,
  refusalWordsFor,
  retryAfterMs,
  roomCheckRetryAfter,
  runErrorView,
  syncRefusalHidesRow,
  type RunErrorView,
} from "@/lib/runErrors";
import {
  bindChatScope,
  chatKey,
  fetchMessagesFromDb,
  getMessages,
  isSaveBlocked,
  onSaveRefused,
  queueSave,
  resetSaveLines,
  saveBlockedBy,
  unblockSave,
  type SaveRefusal,
} from "@/lib/sessions";

/** The gateway's refusal of a member who is not in the room. */
const NOT_IN_ROOM = JSON.stringify({ detail: "You are not a participant of this conversation." });
/** The gateway's refusal of a viewer who may not send. */
const VIEWER = JSON.stringify({ detail: "You are a viewer in this room, which cannot send messages. Ask an owner to change your role." });
/** The gateway's room check that could not answer (503, Retry-After: 2). */
const BUSY = JSON.stringify({ detail: "We could not check your access to this conversation just now. Please try again in a moment." });
/** The headers of the room-check 503 (`RoomAccess.refusal_headers`). */
const ROOM_CHECK = { "Retry-After": "2", "X-Refusal": "room_check" };
/** Caddy's deploy page (`handle_errors` in the Caddyfile): 503, Retry-After 10, no marker. */
const CADDY = { "Retry-After": "10" };
/** The gateway's `db_busy` 503 (`main.py`): Retry-After 3, no marker. */
const DB_BUSY = { "Retry-After": "3" };

/** What `app/api/agent/chat/route.ts` sends the browser for a refusal. */
const frame = (status: number, body: string) =>
  `data: ${JSON.stringify({ type: "error", content: body, code: codeForGatewayRefusal(status, body) })}\n\n`;

const textOf = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

function findElement(node: ReactNode, match: (props: Record<string, unknown>) => boolean): ReactElement | null {
  if (Array.isArray(node)) {
    for (const child of node) {
      const hit = findElement(child, match);
      if (hit) return hit;
    }
    return null;
  }
  if (!isValidElement(node)) return null;
  const props = node.props as Record<string, unknown>;
  if (match(props)) return node;
  return findElement(props.children as ReactNode, match);
}

/** The card's tree, with its two `useState` calls answered in place. */
function cardTree(error: RunErrorView, onRetry?: () => void): ReactNode {
  const spy = vi
    .spyOn(React, "useState")
    .mockImplementation(((init: unknown) => [typeof init === "function" ? (init as () => unknown)() : init, () => {}]) as unknown as typeof React.useState);
  try {
    return ErrorCardView({ error, onRetry });
  } finally {
    spy.mockRestore();
  }
}

const view = (status: number, body: string) => runErrorView({ raw: frame(status, body), status });

beforeEach(() => {
  resetAutoRetries();
  resetSaveLines();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the words of a refusal", () => {
  // `assert_can_run_agent_in_session` in acb_auth/deps.py. The big room is
  // fenced there too, by test_integration_access_r8.py.
  it.each([
    ["Forbidden: more than 200 people can read this chat, so no agent runs in it. Start a private chat.",
      CHAT_REFUSAL_WORDS.roomSize],
    ["Forbidden: agent 'orchestrator' is not runnable by every participant of this shared session.",
      CHAT_REFUSAL_WORDS.roomAccess],
    // HIDDEN_REPLY_REFUSAL in gateway/routes/chat.py.
    ["This chat holds a reply that a person in it may not read, so no agent runs in it. Start a new chat.",
      CHAT_REFUSAL_WORDS.hiddenReply],
  ])("names the rule of a shared chat, with no Retry: %s", (detail, words) => {
    expect(refusalWordsFor(view(403, JSON.stringify({ detail })))).toBe(words);
    expect(words.retry).toBe(false);
  });

  // Mutation: change one word of a constant, and this fails.
  it("holds the owner's words, each in one constant", () => {
    expect(CHAT_REFUSAL_WORDS.forbidden.body).toBe(
      "You cannot open this chat in this organization. If it belongs to another organization, switch to it, or start a new chat.",
    );
    expect(CHAT_REFUSAL_WORDS.unavailable.body).toBe("We could not reach this chat just now. Try again in a moment.");
    expect(CHAT_REFUSAL_WORDS.server.body).toBe("Something went wrong on our side. Try again.");
  });

  // Mutation: drop the 403 branch of `refusalWordsFor`, and the old
  // "spending limit" words return.
  it.each([
    [403, NOT_IN_ROOM, CHAT_REFUSAL_WORDS.forbidden],
    [503, BUSY, CHAT_REFUSAL_WORDS.unavailable],
    [500, "Internal Server Error", CHAT_REFUSAL_WORDS.server],
  ])("a %i draws its words and a Retry button", (status, body, words) => {
    const v = view(status, body);
    expect(refusalWordsFor(v)).toBe(words);
    const html = renderToStaticMarkup(createElement(ErrorCardView, { error: v, onRetry: () => {} }));
    const text = textOf(html);
    expect(text).toContain(words.title);
    expect(text).toContain(words.body);
    expect(html).toContain(`data-status="${status}"`);
    expect(html).toMatch(/role="alert"/);
    expect(text).toMatch(/\bRetry\b/);
  });

  // Task 6025: no retry and no "switch to it" for a person in no company.
  it("draws the no-company words for the 403 no_membership, with no Retry", () => {
    const v = view(403, JSON.stringify({ detail: "This account is not a member of any organization.", code: "no_membership" }));
    expect(refusalWordsFor(v)).toBe(CHAT_REFUSAL_WORDS.noMembership);
    const text = textOf(renderToStaticMarkup(createElement(ErrorCardView, { error: v, onRetry: () => {} })));
    expect(text).toContain("This address is not a member of any company here");
    expect(text).not.toMatch(/switch to it|\bRetry\b/);
  });

  // Task 6075: another tab or device still shows a chat that the member
  // deleted. Mutation: drop the 410 branch, and the error card returns.
  it("draws one plain sentence for a deleted chat, not an error", () => {
    const body = JSON.stringify({ detail: { error: "chat_deleted", message: "x" } });
    const v = view(410, `data: ${JSON.stringify({ type: "error", content: body, code: "unknown" })}`);
    expect(refusalWordsFor(v)).toBe(CHAT_REFUSAL_WORDS.deleted);
    const html = renderToStaticMarkup(createElement(ErrorCardView, { error: v, onRetry: () => {} }));
    const text = textOf(html);
    expect(text).toContain("This chat was deleted");
    expect(html).not.toContain('role="alert"');
    expect(text).not.toMatch(/\bRetry\b|error|wrong/i);
  });

  it("leaks nothing about another organization in the 403 words", () => {
    const text = `${CHAT_REFUSAL_WORDS.forbidden.title} ${CHAT_REFUSAL_WORDS.forbidden.body}`;
    expect(text).not.toMatch(/@|participant|owner|member|spending/i);
  });

  // Mutation: drop `isRoomRoleRefusal`, and a viewer reads "switch org".
  it("keeps the code's own words for a viewer who may not send", () => {
    const v = view(403, VIEWER);
    expect(refusalWordsFor(v)).toBeNull();
    const text = textOf(renderToStaticMarkup(createElement(ErrorCardView, { error: v })));
    expect(text).toContain(RUN_ERROR_WORDS.permission.title);
  });

  it("keeps the code's own words for an error inside a stream", () => {
    expect(refusalWordsFor(runErrorView({ raw: "boom", code: "permission" }))).toBeNull();
  });

  it("keeps the status, the turn and the wait through the stored row", () => {
    const stored = parseStoredRunError(JSON.stringify({ code: "connection", ref: null, raw: "x", status: 503, turnId: "u1", retryAt: 9 }));
    expect(stored).toMatchObject({ status: 503, turnId: "u1", retryAt: 9 });
  });
});

describe("the Retry button", () => {
  // Mutation: drop `onClick={onRetry}` from the card, and this fails.
  it.each([403, 503, 500])("calls the retry on a %i", (status) => {
    const onRetry = vi.fn();
    const tree = cardTree(view(status, status === 403 ? NOT_IN_ROOM : BUSY), onRetry);
    const button = findElement(tree, (p) => p.title === "Retry" && typeof p.onClick === "function");
    expect(button).not.toBeNull();
    (button!.props as { onClick: () => void }).onClick();
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("sends the same turn again, by its id, so the server saves no second row", () => {
    const msgs = [
      { id: "u1", role: "user" as const, content: "Plan the release" },
      { id: "card", role: "system" as const, content: `__ERROR__${JSON.stringify({ ...view(403, NOT_IN_ROOM), turnId: "u1" })}` },
    ];
    expect(refusedTurnOf(msgs, "card")).toEqual({ turnId: "u1", content: "Plan the release" });
    // A card of a stream error names no turn: the chat's one retry path takes it.
    expect(refusedTurnOf([{ id: "c2", role: "system", content: "__ERROR__{\"code\":\"unknown\"}" }], "c2")).toBeNull();
  });
});

/** A thread with one turn in flight, as `useAgentChat` leaves it. */
function turnInFlight(tid: string): { userMsgId: string; assistantId: string } {
  const user: ChatMessage = { id: `${tid}-u`, role: "user", content: "Hello", timestamp: 1 };
  const reply: ChatMessage = { id: `${tid}-a`, role: "assistant", content: "", timestamp: 2, streaming: true };
  setSessionState(tid, (prev) => ({ ...prev, messages: [user, reply] }));
  return { userMsgId: user.id, assistantId: reply.id };
}

describe("a refused run", () => {
  // Mutation: let `autoRetryWait` answer a 403, and the retry runs.
  it("shows its card at once, and a 403 schedules no retry", async () => {
    vi.useFakeTimers();
    const tid = "refusal-403";
    const ids = turnInFlight(tid);
    const autoRetry = vi.fn();
    const out = settleFailedTurn({
      threadId: tid, ...ids, content: "Hello", rawErr: frame(403, NOT_IN_ROOM), status: 403,
      retryAfter: "2", autoRetry,
    });
    expect(out).toBe("error");
    const card = getSessionState(tid).messages.find((m) => refusalViewOf(m));
    expect(card).toBeDefined();
    const v = refusalViewOf(card!)!;
    expect(v).toMatchObject({ status: 403, turnId: ids.userMsgId });
    expect(v.retryAt).toBeUndefined();
    expect(refusalWordsFor(v)).toBe(CHAT_REFUSAL_WORDS.forbidden);
    await vi.advanceTimersByTimeAsync(120_000);
    expect(autoRetry).not.toHaveBeenCalled();
  });

  // Mutation: drop the `_autoRetried` set, and a second 503 goes again too.
  it("a 503 with a Retry-After goes again ONCE, after the wait, with its card shown", async () => {
    vi.useFakeTimers();
    const tid = "refusal-503";
    const ids = turnInFlight(tid);
    const autoRetry = vi.fn();
    settleFailedTurn({
      threadId: tid, ...ids, content: "Hello", rawErr: frame(503, BUSY), status: 503,
      retryAfter: "2", autoRetry,
    });
    const card = getSessionState(tid).messages.find((m) => refusalViewOf(m))!;
    expect(refusalWordsFor(refusalViewOf(card)!)).toBe(CHAT_REFUSAL_WORDS.unavailable);
    await vi.advanceTimersByTimeAsync(1_999);
    expect(autoRetry).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(autoRetry).toHaveBeenCalledTimes(1);
    expect(autoRetry).toHaveBeenCalledWith(card.id);
    // The same turn refused again: no second automatic retry.
    settleFailedTurn({
      threadId: tid, userMsgId: ids.userMsgId, assistantId: "a2", content: "Hello",
      rawErr: frame(503, BUSY), status: 503, retryAfter: "2", autoRetry,
    });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(autoRetry).toHaveBeenCalledTimes(1);
  });

  it("a 503 with a Retry-After is no app update, so it is not held", () => {
    expect(isUpdateOutage({ status: 503, gotResponse: true, retryAfter: "2" })).toBe(false);
    expect(isUpdateOutage({ status: 503, gotResponse: true })).toBe(true);
    expect(isUpdateOutage({ status: 502, gotResponse: true, retryAfter: "2" })).toBe(true);
  });

  // Mutation: return the raw Retry-After from `roomCheckRetryAfter`, and a
  // send during a deploy becomes an error card in place of a held send.
  it("only the room-check marker makes a 503 a refusal: Caddy and db_busy stay an app update", () => {
    const answer = (headers: Record<string, string>) => new Response(BUSY, { status: 503, headers });
    for (const headers of [CADDY, DB_BUSY, {}]) {
      const ra = roomCheckRetryAfter(answer(headers).headers);
      expect(ra).toBeNull();
      // The send is held, as on base: an app update.
      expect(isUpdateOutage({ status: 503, gotResponse: true, retryAfter: ra })).toBe(true);
      // No row, so the poll stays alive.
      expect(refusalShowsRow(503, ra)).toBe(false);
      expect(autoRetryWait(503, ra, `k-${JSON.stringify(headers)}`)).toBeNull();
    }
    const ra = roomCheckRetryAfter(answer(ROOM_CHECK).headers);
    expect(ra).toBe("2");
    expect(isUpdateOutage({ status: 503, gotResponse: true, retryAfter: ra })).toBe(false);
    expect(refusalShowsRow(503, ra)).toBe(true);
    // A marker with no wait gives no wait, so the 503 is no refusal.
    expect(roomCheckRetryAfter(answer({ "X-Refusal": "room_check" }).headers)).toBeNull();
  });

  it("reads a Retry-After, and holds it between 1 s and 30 s", () => {
    expect(retryAfterMs("2")).toBe(2000);
    expect(retryAfterMs("0")).toBe(1000);
    expect(retryAfterMs("3600")).toBe(30_000);
    expect(retryAfterMs(null)).toBeNull();
    expect(retryAfterMs("soon")).toBeNull();
    expect(autoRetryWait(503, null, "k")).toBeNull();
    expect(autoRetryWait(403, "2", "k")).toBeNull();
    expect(autoRetryWait(500, "2", "k")).toBeNull();
  });
});

describe("a refused load or save of the thread", () => {
  it("shows one row, and the same refusal again changes nothing", () => {
    const tid = "sync-1";
    setSessionState(tid, (prev) => ({ ...prev, messages: [] }));
    showSyncRefusal(tid, { status: 403, text: NOT_IN_ROOM });
    const first = getSessionState(tid).messages;
    expect(first.map((m) => m.id)).toEqual([CHAT_SYNC_REFUSAL_ID]);
    expect(refusalWordsFor(refusalViewOf(first[0])!)).toBe(CHAT_REFUSAL_WORDS.forbidden);
    showSyncRefusal(tid, { status: 403, text: NOT_IN_ROOM });
    expect(getSessionState(tid).messages).toBe(first);
    clearSyncRefusal(tid);
    expect(getSessionState(tid).messages).toEqual([]);
  });

  it("shows no row for a viewer: the chat is open to them", () => {
    const tid = "sync-2";
    setSessionState(tid, (prev) => ({ ...prev, messages: [] }));
    expect(showSyncRefusal(tid, { status: 403, text: VIEWER })).toBeNull();
    expect(getSessionState(tid).messages).toEqual([]);
  });

  it("a 503 row names its one automatic retry, and only once", () => {
    const tid = "sync-3";
    setSessionState(tid, (prev) => ({ ...prev, messages: [] }));
    const a = showSyncRefusal(tid, { status: 503, text: BUSY, retryAfter: "2" }, { autoRetry: true });
    expect(a?.retryAt).toBeGreaterThan(Date.now());
    const b = showSyncRefusal(tid, { status: 503, text: BUSY, retryAfter: "2" }, { autoRetry: true });
    expect(b?.retryAt).toBeUndefined();
    // The poll stops behind a row with no retry (`useAgentChat`).
    expect(refusalViewOf(getSessionState(tid).messages[0])?.retryAt).toBeUndefined();
  });
});

describe("the 403 save loop (the seven saves in one second)", () => {
  function stubFetch(status: number, body = NOT_IN_ROOM) {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init: RequestInit) => {
        calls.push(String(init.body));
        return new Response(body, { status });
      }),
    );
    return calls;
  }

  // Mutation: drop `line.blocked`, and each new body of a live run sends
  // one more POST that meets the same 403.
  it("sends ONE save after a 403, however often the thread changes", async () => {
    const calls = stubFetch(403);
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      for (let i = 0; i < 12; i += 1) await queueSave("loop-1", `[${i}]`, [0, 0, 0], 0);
      expect(calls).toHaveLength(1);
      expect(heard).toEqual([403]);
      expect(isSaveBlocked("loop-1")).toBe(true);
    } finally {
      stop();
    }
  });

  // Review P2 (2026-12-10): a save blocked while the member was on another
  // chat emits to nobody. Mutation: drop `line.blockedBy`, and the chat that
  // mounts later has no row to show, so the line stops in silence.
  it("keeps the refusal that blocked the line, for a chat that mounts later", async () => {
    stubFetch(403);
    await queueSave("late-1", "[1]", [0, 0, 0], 0);
    expect(saveBlockedBy("late-1")).toMatchObject({ sessionId: "late-1", status: 403 });
    unblockSave("late-1");
    expect(saveBlockedBy("late-1")).toBeNull();
  });

  it("sends again after the member presses Retry", async () => {
    const calls = stubFetch(403);
    await queueSave("loop-2", "[1]", [0, 0, 0], 0);
    await queueSave("loop-2", "[2]", [0, 0, 0], 0);
    expect(calls).toHaveLength(1);
    unblockSave("loop-2");
    stubFetch(200);
    await queueSave("loop-2", "[1]", [0, 0, 0], 0);
    expect(isSaveBlocked("loop-2")).toBe(false);
  });

  // Mutation: block the line on every 403 again, and the save after the
  // role change never leaves (no row, so no Retry opens the line).
  it("a role 403 shows no row and does not stop the line", async () => {
    const calls = stubFetch(403, VIEWER);
    await queueSave("role-1", "[1]", [0, 0, 0], 0);
    expect(calls).toHaveLength(1);
    expect(isSaveBlocked("role-1")).toBe(false);
    // An owner makes the viewer a member. The next body saves.
    const after = stubFetch(200);
    await queueSave("role-1", "[2]", [0, 0, 0], 0);
    expect(after).toEqual(["[2]"]);
    expect(syncRefusalHidesRow(403, VIEWER)).toBe(true);
    expect(syncRefusalHidesRow(403, NOT_IN_ROOM)).toBe(false);
  });

  it("a 403 that shows a row stops the line until Retry, then sends ONE save", async () => {
    const calls = stubFetch(403);
    for (let i = 0; i < 6; i += 1) await queueSave("row-1", `[${i}]`, [0, 0, 0], 0);
    expect(calls).toHaveLength(1);
    expect(isSaveBlocked("row-1")).toBe(true);
    unblockSave("row-1");
    const after = stubFetch(200);
    for (let i = 6; i < 12; i += 1) await queueSave("row-1", `[${i}]`, [0, 0, 0], 0);
    expect(after).toHaveLength(6);
    expect(isSaveBlocked("row-1")).toBe(false);
  });

  // Task 6075. Mutation: drop the 410 from the save line, and the tab stays silent.
  it("stops at the 410 of a deleted chat, and tells the chat once", async () => {
    const calls = stubFetch(410, "{}");
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      for (let i = 0; i < 4; i += 1) await queueSave("gone-1", `[${i}]`, [0, 0, 0], 0);
    } finally {
      stop();
    }
    expect(calls).toHaveLength(1);
    expect(heard).toEqual([410]);
    // The poll and the load of the thread show the same row.
    expect(refusalShowsRow(410, null)).toBe(true);
    const tid = "gone-1";
    setSessionState(tid, (prev) => ({ ...prev, messages: [] }));
    showSyncRefusal(tid, { status: 410, text: "" });
    expect(refusalWordsFor(refusalViewOf(getSessionState(tid).messages[0])!)).toBe(CHAT_REFUSAL_WORDS.deleted);
  });

  it("tells the chat about a 5xx after every retry, and never loops", async () => {
    const calls = stubFetch(500, "boom");
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      await queueSave("loop-3", "[1]", [0, 0, 0], 60_000);
      expect(calls).toHaveLength(4);
      expect(heard).toEqual([500]);
    } finally {
      stop();
    }
  });
});

describe("a refused save of the room check (503 with Retry-After)", () => {
  function stubSeq(answers: Array<{ status: number; headers?: Record<string, string> }>) {
    const calls: string[] = [];
    let i = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init: RequestInit) => {
        calls.push(String(init.body));
        const a = answers[Math.min(i, answers.length - 1)];
        i += 1;
        return new Response(BUSY, { status: a.status, headers: a.headers ?? {} });
      }),
    );
    return calls;
  }

  // Mutation: drop the `attempt > 1` stop, and the save goes four times.
  it("goes again ONCE after the wait, then stops the line and tells the chat", async () => {
    vi.useFakeTimers();
    const calls = stubSeq([{ status: 503, headers: ROOM_CHECK }]);
    const heard: SaveRefusal[] = [];
    const stop = onSaveRefused((r) => heard.push(r));
    try {
      const done = queueSave("busy-1", "[1]", [0, 0, 0], 0);
      await vi.advanceTimersByTimeAsync(1_999);
      expect(calls).toHaveLength(1);
      await vi.advanceTimersByTimeAsync(1);
      await done;
      expect(calls).toHaveLength(2);
      expect(isSaveBlocked("busy-1")).toBe(true);
      // A live run changes the thread: nothing more leaves.
      for (let i = 2; i < 8; i += 1) await queueSave("busy-1", `[${i}]`, [0, 0, 0], 0);
      expect(calls).toHaveLength(2);
      expect(heard.map((r) => [r.status, r.retryAfter])).toEqual([[503, "2"]]);
    } finally {
      stop();
    }
  });

  it("shows no row for an app update (502, 504, a bare 503)", async () => {
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      for (const status of [502, 504, 503]) {
        stubSeq([{ status }]);
        await queueSave(`upd-${status}`, "[1]", [0, 0, 0], 0);
      }
      expect(heard).toEqual([]);
    } finally {
      stop();
    }
    expect(refusalShowsRow(503, null)).toBe(false);
    expect(refusalShowsRow(503, "2")).toBe(true);
    expect(refusalShowsRow(403, null)).toBe(true);
    expect(refusalShowsRow(500, null)).toBe(true);
    expect(refusalShowsRow(429, null)).toBe(false);
  });

  // Mutation: read the raw Retry-After in `postMessagesAnswer`, and the
  // deploy page stops the line with a row.
  it("a Caddy 503 (Retry-After 10) and a db_busy 503 (Retry-After 3) are an app update", async () => {
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      for (const [name, headers] of [["caddy", CADDY], ["dbbusy", DB_BUSY]] as const) {
        const calls = stubSeq([{ status: 503, headers }]);
        await queueSave(`upd-${name}`, "[1]", [0, 0, 0], 0);
        // Every retry ran, as for a bare 503: no stop after one.
        expect(calls).toHaveLength(4);
        expect(isSaveBlocked(`upd-${name}`)).toBe(false);
      }
      expect(heard).toEqual([]);
    } finally {
      stop();
    }
  });

  it("clears the row when a later save works", async () => {
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      stubSeq([{ status: 500 }]);
      await queueSave("heal-1", "[1]", [], 0);
      stubSeq([{ status: 200 }]);
      await queueSave("heal-1", "[2]", [], 0);
      expect(heard).toEqual([500, 200]);
    } finally {
      stop();
    }
  });
});

describe("a refused history load (GET answers 503 with Retry-After: 2)", () => {
  class MemoryStorage {
    private map = new Map<string, string>();
    getItem(k: string) { return this.map.get(k) ?? null; }
    setItem(k: string, v: string) { this.map.set(k, String(v)); }
    removeItem(k: string) { this.map.delete(k); }
    clear() { this.map.clear(); }
  }
  const CACHED = [
    { id: "u1", role: "user", content: "hello", timestamp: 1 },
    { id: "a1", role: "assistant", content: "hi there", timestamp: 2 },
  ];

  beforeEach(() => {
    const storage = new MemoryStorage();
    vi.stubGlobal("window", { localStorage: storage });
    vi.stubGlobal("localStorage", storage);
    bindChatScope("member@example.com|org-1");
  });
  afterEach(() => bindChatScope(null));

  function answerGet(status: number, headers: Record<string, string> = {}) {
    const fetchFn = vi.fn(async () => new Response(BUSY, { status, headers }));
    vi.stubGlobal("fetch", fetchFn);
    return fetchFn;
  }

  // Mutation: return `[]` on a refused load, and the local copy is lost.
  it("keeps the local transcript, and tells the chat once", async () => {
    localStorage.setItem(chatKey("msgs", "load-1") as string, JSON.stringify(CACHED));
    const fetchFn = answerGet(503, ROOM_CHECK);
    const heard: SaveRefusal[] = [];
    const stop = onSaveRefused((r) => heard.push(r));
    try {
      const got = await fetchMessagesFromDb("load-1");
      expect(got.map((m) => m.id)).toEqual(["u1", "a1"]);
      expect(getMessages("load-1").map((m) => m.id)).toEqual(["u1", "a1"]);
      // The load itself asks once: nothing polls behind the row.
      expect(fetchFn).toHaveBeenCalledTimes(1);
      expect(heard).toHaveLength(1);
      expect(heard[0]).toMatchObject({ sessionId: "load-1", status: 503, retryAfter: "2", load: true });
    } finally {
      stop();
    }
  });

  // Mutation: drop `autoRetry` for a load, and the row names no retry.
  it("shows the 503 row with Retry, and its one automatic retry", () => {
    const tid = "load-2";
    setSessionState(tid, (prev) => ({ ...prev, messages: [] }));
    const v = showSyncRefusal(tid, { status: 503, text: BUSY, retryAfter: "2" }, { autoRetry: true })!;
    expect(refusalWordsFor(v)).toBe(CHAT_REFUSAL_WORDS.unavailable);
    expect(v.retryAt).toBeGreaterThan(Date.now());
    const html = renderToStaticMarkup(createElement(ErrorCardView, { error: v, onRetry: () => {} }));
    expect(textOf(html)).toMatch(/\bRetry\b/);
  });

  it("tells the chat nothing for a paginated load, or for an app update", async () => {
    const heard: number[] = [];
    const stop = onSaveRefused((r) => heard.push(r.status));
    try {
      answerGet(503, ROOM_CHECK);
      expect(await fetchMessagesFromDb("load-3", { limit: 10 })).toEqual([]);
      answerGet(503);
      await fetchMessagesFromDb("load-3");
      answerGet(502);
      await fetchMessagesFromDb("load-3");
      // Caddy's deploy page and `db_busy` name a wait, and stay an app update.
      answerGet(503, CADDY);
      await fetchMessagesFromDb("load-3");
      answerGet(503, DB_BUSY);
      await fetchMessagesFromDb("load-3");
      expect(heard).toEqual([]);
    } finally {
      stop();
    }
  });
});

describe("the poll and the history load read one rule", () => {
  // A fence on the hook's source, as `chatEdit.test.ts` does: the 30 s poll
  // stops behind a row, and waits only for the one automatic retry.
  it("stops the poll behind a refusal row", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const src = readFileSync(join(__dirname, "..", "hooks", "useAgentChat.ts"), "utf8");
    expect(src).toContain("const refusedPoll = !res.ok && refusalShowsRow(res.status, pollRetryAfter);");
    expect(src).toMatch(/if \(refusalRow && !refusal\?\.retryAt\) return;/);
    expect(src).toContain("else showSyncRefusal(threadId, r, { autoRetry: !!r.load });");
  });

  // Each read of a chat answer goes through `roomCheckRetryAfter`. A raw read
  // of Retry-After lets Caddy's deploy page pass as a room refusal.
  it("reads no raw Retry-After in the chat hook or the save line", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    for (const file of [join(__dirname, "..", "hooks", "useAgentChat.ts"), join(__dirname, "sessions.ts")]) {
      const src = readFileSync(file, "utf8");
      expect(src, file).not.toMatch(/get\??\.?\(\s*["']retry-after["']/i);
      expect(src, file).toContain("roomCheckRetryAfter(res.headers)");
    }
  });
});
