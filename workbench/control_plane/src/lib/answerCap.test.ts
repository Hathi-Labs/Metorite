/**
 * An answer that used its credits keeps its work (RUN-CEIL-1, task 4718).
 *
 * A customer lost four long reports. The notice spoke of a build and a draft,
 * the reply left the chat, and no button said what to do next. These tests
 * hold the browser's half. Each names the mutation it was run against. The
 * server's half is `tests/unit/test_answer_cap.py`.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ErrorCardView } from "@/components/ChatErrorCard";
import { retryPlan } from "@/lib/chatRetry";
import { getSessionState, setSessionState, type ChatMessage } from "@/lib/chatStore";
import { settleFailedTurn, settleReplayedCap } from "@/lib/chatTurnFailure";
import { RUN_ERROR_WORDS, isInfoOnlyNotice, runErrorView } from "@/lib/runErrors";

const RAW = "Error code: 403 - {'detail': {'reason': 'run_ceiling_exceeded', 'ceiling_credits': '500'}}";
const LINE = "I stopped here because this answer reached its limit. So far I finished 12 steps, in Zoho Books.";

/** A thread with one answer in flight, as the live stream leaves it. */
function thread(id: string): void {
  const reply: ChatMessage = {
    id: "a1", role: "assistant", content: LINE, timestamp: 2, streaming: true, isThinkingActive: true,
    segments: [{ id: "s1", text: LINE }],
    toolEvents: [{ id: "c1", name: "list_invoices", args: {}, result: "INV-1", status: "done" }],
  } as unknown as ChatMessage;
  setSessionState(id, (prev) => ({
    ...prev,
    messages: [{ id: "u1", role: "user", content: "Write the report.", timestamp: 1 }, reply],
  }));
}

const fail = (id: string, code: string) =>
  settleFailedTurn({
    threadId: id, userMsgId: "u1", assistantId: "a1", content: "Write the report.",
    rawErr: RAW, status: null, code, ref: "3f9c2a1b",
  });

/** What the next send gives the model as history (`useAgentChat`). */
const historyOf = (id: string) =>
  getSessionState(id).messages
    .filter((m) => m.role !== "system")
    .map((m) => ({ role: m.role, content: m.content }));

describe("the notice", () => {
  const card = renderToStaticMarkup(
    createElement(ErrorCardView, { error: runErrorView({ raw: RAW, code: "answer_cap" }), onRetry: () => {} }),
  );

  // Mutation: drop `action`, and the button reads Retry.
  it("says what happened and what to do, with a Continue button", () => {
    expect(card).toContain("This answer reached its limit");
    expect(card).toContain("so it stopped. Press Continue to carry on, or ask for a smaller part.");
    // A shared chat keeps none of it, and the reply's own last line says so.
    expect(card).not.toContain("saved");
    expect(card).toContain(">Continue<");
    expect(card).not.toContain(">Retry<");
    expect(isInfoOnlyNotice(RUN_ERROR_WORDS.answer_cap)).toBe(false);
  });

  // Mutation: drop `tone`, and the fold shows the raw 403.
  it("shows no number of credits, and no raw error", () => {
    const text = card.replace(/<[^>]*>/g, " ");
    expect(text).not.toMatch(/\d|run_ceiling|Show full error/);
  });

  it("leaves the words of a build and of a plain refusal as they were", () => {
    expect(RUN_ERROR_WORDS.credit_cap.body).toContain("Your draft is saved.");
    expect(RUN_ERROR_WORDS.credit_cap.retry).toBe(false);
    expect(RUN_ERROR_WORDS.permission.title).toBe("Not allowed");
  });

  it("a browser that does not know the code draws the unknown words, with Retry", () => {
    const old = runErrorView({ raw: RAW, code: "a_code_of_tomorrow" });
    expect(old.code).toBe("unknown");
    expect(RUN_ERROR_WORDS[old.code].retry).toBe(true);
  });
});

describe("the reply stays, and Continue goes on from it", () => {
  // Mutation: take the reply away as for every other failure, and this fails.
  it("keeps the reply and its steps in the chat, above the notice", () => {
    thread("cap-keep");
    expect(fail("cap-keep", "answer_cap")).toBe("error");
    const [, reply, card] = getSessionState("cap-keep").messages;
    expect(reply.id).toBe("a1");
    expect(reply.content).toBe(LINE);
    expect(reply.toolEvents).toHaveLength(1);
    expect(reply.streaming).toBe(false);
    expect(reply.isThinkingActive).toBe(false);
    expect(card.content).toContain("\"answer_cap\"");
  });

  // Mutation: keep a reply that holds nothing, and this fails.
  it("takes away a reply that holds nothing", () => {
    thread("cap-empty");
    setSessionState("cap-empty", (prev) => ({
      ...prev,
      messages: prev.messages.map((m) => (m.id === "a1" ? { ...m, content: "", toolEvents: [] } : m)),
    }));
    fail("cap-empty", "answer_cap");
    expect(getSessionState("cap-empty").messages.map((m) => m.role)).toEqual(["user", "system"]);
  });

  it("every other failure still takes the reply away", () => {
    thread("cap-other");
    fail("cap-other", "credit_cap");
    expect(getSessionState("cap-other").messages.map((m) => m.role)).toEqual(["user", "system"]);
  });

  // Mutation: let the plan resend the question, and this fails.
  it("sends Continue, and drops the notice only", () => {
    thread("cap-go");
    fail("cap-go", "answer_cap");
    const messages = getSessionState("cap-go").messages;
    const card = messages[messages.length - 1];
    expect(retryPlan(messages, card.id)).toEqual({ resend: "Continue", drop: [card.id] });
  });

  it("gives the next run the question and the reply as history", () => {
    thread("cap-history");
    fail("cap-history", "answer_cap");
    expect(historyOf("cap-history")).toEqual([
      { role: "user", content: "Write the report." },
      { role: "assistant", content: LINE },
    ]);
  });

  it("a Retry of any other failed turn still sends the question again", () => {
    thread("cap-retry");
    fail("cap-retry", "timeout");
    const messages = getSessionState("cap-retry").messages;
    const card = messages[messages.length - 1];
    expect(retryPlan(messages, card.id)).toEqual({ resend: "Write the report.", drop: [card.id, "u1"] });
  });
});

describe("a joined run (a reload, or another device)", () => {
  const frame = { type: "error", code: "answer_cap", ref: "3f9c2a1b", content: RAW };

  // Mutation: return before the settle, and this fails.
  it("shows the same notice once, below the reply", () => {
    thread("cap-join");
    expect(settleReplayedCap("cap-join", "a1", frame)).toBe(true);
    expect(settleReplayedCap("cap-join", "a1", frame)).toBe(true);
    const messages = getSessionState("cap-join").messages;
    expect(messages.map((m) => m.role)).toEqual(["user", "assistant", "system"]);
    expect(messages[1].content).toBe(LINE);
    expect(retryPlan(messages, messages[2].id)?.resend).toBe("Continue");
  });

  it("leaves every other failure to the loop", () => {
    thread("cap-join-other");
    expect(settleReplayedCap("cap-join-other", "a1", { ...frame, code: "timeout" })).toBe(false);
    expect(getSessionState("cap-join-other").messages).toHaveLength(2);
  });

  // Mutation: settle before the commit, and the reply is the old one.
  it("the re-attach loop commits the replay, then settles", () => {
    const hook = readFileSync("src/hooks/useAgentChat.ts", "utf8").replace(/\r\n/g, "\n");
    const at = hook.indexOf('if (evt.code === "answer_cap"');
    const block = hook.slice(at, hook.indexOf("break;", at));
    expect(block.indexOf("commit();")).toBeGreaterThan(0);
    expect(block.indexOf("settleReplayedCap(threadId, lastId, evt)")).toBeGreaterThan(block.indexOf("commit();"));
  });
});
