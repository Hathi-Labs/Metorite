/**
 * The chat draws a parked card again, from the server (WS-51 S2,
 * `chat_run_continuity.md` §4 S2).
 *
 * A run that parks, or dies, ends, and its end clears every blocking card in
 * the open chat. The question is a row on the server. These tests hold the
 * rule that turns those rows back into the chat's own card events, and the
 * chat's wiring of it, read as source (the runner is `environment: "node"`).
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it, vi } from "vitest";

import { cardsToRestore, cardsToSettle, fetchPendingAsksOrNull as fetchPendingAsks, fetchSettledAsks, type PendingAsk } from "./pendingAsks";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

const ask = (over: Partial<PendingAsk> = {}): PendingAsk => ({
  requestId: "a".repeat(32),
  kind: "confirmation",
  event: "confirmation_requested",
  payload: { request_id: "a".repeat(32), title: "Send the invoice?" },
  askedAt: "2026-10-10T00:00:00+00:00",
  answerBy: "new_run",
  ...over,
});

describe("which cards come back", () => {
  it("a parked card comes back as its own event", () => {
    expect(cardsToRestore([ask()])).toEqual([
      { name: "confirmation_requested", value: { request_id: "a".repeat(32), title: "Send the invoice?" } },
    ]);
  });

  // Mutation: drop the `answerBy` check, and this fails.
  it("a card a live run still waits on is left to that run's stream", () => {
    expect(cardsToRestore([ask({ answerBy: "run" })])).toEqual([]);
  });

  // Mutation: drop the request-id check, and this fails.
  it("a row can only draw its own card", () => {
    expect(cardsToRestore([ask({ payload: { request_id: "b".repeat(32) } })])).toEqual([]);
  });

  it("only the cards the chat draws itself, and not one already on screen", () => {
    expect(cardsToRestore([ask({ event: "generative_ui" })])).toEqual([]);
    expect(cardsToRestore([ask()], new Set(["a".repeat(32)]))).toEqual([]);
  });
});

describe("the read", () => {
  it("asks the route for the thread, and drops a malformed row", async () => {
    const fetchFn = vi.fn(async () =>
      new Response(JSON.stringify([ask(), { requestId: "" }, null]), { status: 200 }),
    );
    const got = await fetchPendingAsks("t 1", fetchFn as unknown as typeof fetch);
    expect(fetchFn).toHaveBeenCalledWith("/api/chat/pending-asks?threadId=t%201", { cache: "no-store" });
    expect(got).toHaveLength(1);
  });

  const SHOWN = new Set(["a".repeat(32), "b".repeat(32)]);
  const settled = async (fetchFn: unknown) =>
    cardsToSettle(await fetchPendingAsks("t", fetchFn as typeof fetch), SHOWN);

  // Mutation: fold a failure into `[]` again, and the failure cases fail.
  it("a 200 list settles the shown card it leaves out", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify([ask({ requestId: "a".repeat(32) })]), { status: 200 }));
    expect(await settled(f)).toEqual(["b".repeat(32)]);
  });

  it("a 200 [] settles every shown card: no card waits", async () => {
    const f = vi.fn(async () => new Response("[]", { status: 200 }));
    expect(await settled(f)).toEqual(["a".repeat(32), "b".repeat(32)]);
  });

  it.each([500, 503, 403])("a %i keeps every shown card", async (status) => {
    const f = vi.fn(async () => new Response("no", { status }));
    expect(await fetchPendingAsks("t", f as unknown as typeof fetch)).toBeNull();
    expect(await settled(f)).toEqual([]);
  });

  it("a timeout keeps every shown card", async () => {
    const f = vi.fn(async () => { throw new DOMException("timed out", "TimeoutError"); });
    expect(await settled(f)).toEqual([]);
  });

  it("a thrown fetch keeps every shown card", async () => {
    const f = vi.fn(async () => { throw new Error("offline"); });
    expect(await settled(f)).toEqual([]);
  });

  it("a body that is no list keeps every shown card", async () => {
    const f = vi.fn(async () => new Response('{"error":"x"}', { status: 200 }));
    expect(await settled(f)).toEqual([]);
  });
});

// Review of PR 4282, P1-2: "not on the list" read as "answered", so a live
// approval card could go while the server still waited on it.
describe("the proof that a card waits no more (ASK-1b)", () => {
  const A = "a".repeat(32);
  const B = "b".repeat(32);
  const settled = (body: unknown, status = 200) =>
    fetchSettledAsks("t 1", [A, B], vi.fn(async () =>
      new Response(typeof body === "string" ? body : JSON.stringify(body), { status })) as unknown as typeof fetch);

  it("asks about the ids, and takes only the ones that the server proves", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify([
      ask({ requestId: "c".repeat(32) }), { requestId: A, state: "settled" },
    ]), { status: 200 }));
    expect(await fetchSettledAsks("t 1", [A, B], f as unknown as typeof fetch)).toEqual([A]);
    expect(f).toHaveBeenCalledWith(`/api/chat/pending-asks?threadId=t%201&ids=${A}%2C${B}`, { cache: "no-store" });
  });

  // Mutation: settle an id that no list names, and this fails.
  it("an id that no list names proves nothing: the insert of its row failed, or comes late", async () => {
    expect(await settled([])).toEqual([]);
    expect(await settled([ask({ requestId: B })])).toEqual([]);
    expect(await settled([{ requestId: A, state: "open" }, { requestId: B }])).toEqual([]);
  });

  it("a proof about a card that the chat does not show settles nothing", async () => {
    expect(await settled([{ requestId: "d".repeat(32), state: "settled" }])).toEqual([]);
  });

  it.each([500, 503, 403, 404])("a %i settles nothing", async (status) => {
    expect(await settled([{ requestId: A, state: "settled" }], status)).toEqual([]);
  });

  it("a thrown fetch, and a body that is no list, settle nothing", async () => {
    const thrown = vi.fn(async () => { throw new Error("offline"); });
    expect(await fetchSettledAsks("t", [A], thrown as unknown as typeof fetch)).toEqual([]);
    expect(await settled('{"error":"x"}')).toEqual([]);
  });

  it("no id sends no request", async () => {
    const f = vi.fn();
    expect(await fetchSettledAsks("t", [], f as unknown as typeof fetch)).toEqual([]);
    expect(f).not.toHaveBeenCalled();
  });

  // The old read never takes a proof row for a card that waits.
  it("a proof row is no card that waits", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify([{ requestId: A, state: "settled" }]), { status: 200 }));
    expect(await fetchPendingAsks("t", f as unknown as typeof fetch)).toEqual([]);
  });
});

describe("the chat's wiring", () => {
  const chat = read("../components/AgentChat.tsx");

  // Mutation: replay the cards through a second handler, and this fails.
  it("replays a returned card through the SAME handler as a streamed one", () => {
    expect(chat).toContain("useAgentEvents(hitlSubscriber);");
    expect(chat).toMatch(
      /for \(const card of cardsToRestore\(asks \?\? \[\]\)\) \{\s*hitlRef\.current\.onCustomEvent\?\.\(\{ name: card\.name, value: card\.value, threadId: forSession \}\);/,
    );
  });

  // Mutation: drop the `threadNeedsInput` guard, and this fails. With the
  // flag off the server never says needs_input, so the chat sends nothing.
  it("asks only while the poller says the thread waits, and again when a run ends", () => {
    expect(chat).toContain("if (!sessionId || !threadNeedsInput) return;");
    expect(chat).toContain("}, [sessionId, threadNeedsInput, pendingAskTick]);");
    expect(chat).toContain("setPendingAskTick((n) => n + 1);");
    expect(chat).toContain("const threadNeedsInput = useThreadNeedsInput(sessionId);");
  });

  it("names the account that drew the card on every answer", () => {
    expect(chat).toContain("as: drawnFor");
    expect(chat).toContain('code: "answer_in_other_account"');
  });
});
