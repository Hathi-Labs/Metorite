/**
 * The redraw of a run's cards after a remount (review of #1171, P1).
 *
 * The defect: the member answered a question, the run went on, and the
 * member closed the pane and came back before the run ended. The log drew
 * the question again as WAITING, and a second answer reached the agent as a
 * steer. A card may redraw as waiting only when nothing says it is settled.
 */

import { describe, expect, it } from "vitest";

import {
  approvalsMoved,
  clearCardLog,
  getCardLog,
  noteCardAnswered,
  noteCardEvent,
  noteRunMoved,
} from "@/lib/chatStore";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  CARD_ANSWERED, QUESTION_MOVED, knownCardIds, missingWaitingCards, planCardRedraw, questionsToSettle,
  statusWaitsWithNoCard, type CardLogEntry,
} from "./cardReplay";
import { cardsToRestore, cardsToSettle, type PendingAsk } from "./pendingAsks";

const ask = (id: string): CardLogEntry => ({ name: "user_input_requested", value: { request_id: id, question: "Which?" } });
const quest = (id: string): CardLogEntry => ({ name: "elicitation_requested", value: { request_id: id, questions: [] } });
const confirm = (id: string): CardLogEntry => ({ name: "confirmation_requested", value: { request_id: id, title: "Do it?" } });

describe("planCardRedraw", () => {
  it("a question with no answer and no later event waits", () => {
    expect(planCardRedraw([ask("q1")])).toEqual([
      { kind: "user_input", requestId: "q1", value: ask("q1").value, waiting: true },
    ]);
  });

  it("a question answered here draws as answered, with the answer", () => {
    const [c] = planCardRedraw([ask("q1"), { name: CARD_ANSWERED, value: { request_id: "q1", answer: "Apollo" } }]);
    expect(c.waiting).toBe(false);
    expect(c.answer).toBe("Apollo");
  });

  it("a question the run moved past is settled, even with no answer here", () => {
    const [c] = planCardRedraw([{ ...quest("q2"), moved: true }]);
    expect(c.waiting).toBe(false);
    expect(c.answer).toBeUndefined();
  });

  it("a confirmation settles on its resolution or on an answer here, and the move of the run does not settle it", () => {
    expect(planCardRedraw([confirm("c1")])[0].waiting).toBe(true);
    expect(planCardRedraw([{ ...confirm("c1"), moved: true }])[0].waiting).toBe(true);
    expect(planCardRedraw([confirm("c1"), { name: "confirmation_resolved", value: { request_id: "c1" } }])[0].waiting).toBe(false);
    const [c] = planCardRedraw([confirm("c1"), { name: CARD_ANSWERED, value: { request_id: "c1", answer: "APPROVE" } }]);
    expect(c).toMatchObject({ waiting: false, answer: "APPROVE" });
  });

  it("a decline draws as declined, and each card once", () => {
    const plan = planCardRedraw([
      ask("q1"), ask("q1"), { name: CARD_ANSWERED, value: { request_id: "q1", answer: "", declined: true } }, confirm("c1"),
    ]);
    expect(plan.map((c) => c.requestId)).toEqual(["q1", "c1"]);
    expect(plan[0]).toMatchObject({ waiting: false, declined: true });
  });
});

describe("the log marks a question as moved by a real event only", () => {
  it("model output moves it, a heartbeat or a progress line does not", () => {
    const t = "t-moved";
    clearCardLog(t);
    noteCardEvent(t, "user_input_requested", { request_id: "q1" });
    noteRunMoved(t, "progress");
    noteRunMoved(t, "tool_args");
    expect(getCardLog(t)[0].moved).toBeFalsy();
    noteRunMoved(t, "delta");
    expect(getCardLog(t)[0].moved).toBe(true);
    // An answer goes into the log too.
    noteCardAnswered(t, "q1", "Apollo");
    expect(planCardRedraw(getCardLog(t))[0]).toMatchObject({ waiting: false, answer: "Apollo" });
    clearCardLog(t);
  });
});

describe("parallel tools never settle a waiting question (review of #1171)", () => {
  // The tools of one model turn run concurrently. Agent A asks and waits;
  // agent B, and a sibling top-level tool, go on streaming meanwhile.
  const SIBLING_EVENTS = [
    "sub_agent_delta", "sub_agent_tool_start", "sub_agent_tool_end", "sub_agent_error",
    "tool_start", "tool_args", "tool_partial", "tool_end", "progress", "todos", "state", "state_delta",
    "custom",
  ];

  it("a question that waits while siblings stream still redraws as waiting", () => {
    const t = "t-parallel";
    clearCardLog(t);
    noteCardEvent(t, "user_input_requested", { request_id: "q1" });
    noteCardEvent(t, "elicitation_requested", { request_id: "q2", questions: [] });
    for (const type of SIBLING_EVENTS) noteRunMoved(t, type);
    const plan = planCardRedraw(getCardLog(t));
    expect(plan.map((c) => [c.requestId, c.waiting])).toEqual([["q1", true], ["q2", true]]);
    clearCardLog(t);
  });

  it("only model output, which comes after the gather, moves it", () => {
    for (const type of ["delta", "reasoning", "message_start", "done"]) {
      const t = `t-out-${type}`;
      noteCardEvent(t, "user_input_requested", { request_id: "q1" });
      noteRunMoved(t, type);
      expect(planCardRedraw(getCardLog(t))[0].waiting, type).toBe(false);
      clearCardLog(t);
    }
  });
});

describe("the server's pending asks are the last word", () => {
  const listed = (id: string): PendingAsk => ({
    requestId: id, kind: "questions", event: "user_input_requested", payload: { request_id: id }, askedAt: null, answerBy: "run",
  });
  it("a redrawn waiting card that the real list does not hold settles", () => {
    expect(cardsToSettle([listed("q1")], new Set(["q1", "q2"]))).toEqual(["q2"]);
    expect(cardsToSettle([], new Set(["q1"]))).toEqual(["q1"]);
  });
  it("no list (the server did not answer) settles nothing", () => {
    expect(cardsToSettle(null, new Set(["q1"]))).toEqual([]);
  });
});

// ── Task 5535 item 7: the status waits, and no card shows ─────────────────

describe("a waiting status with no card draws the card (task 5535 item 7)", () => {
  const q = (id: string): CardLogEntry => ({
    name: "elicitation_requested",
    value: { request_id: id, questions: [{ header: "Who?", question: "Who gets it?" }] },
  });
  const live = (id: string): PendingAsk => ({
    requestId: id, kind: "user_input", event: "user_input_requested",
    payload: { request_id: id, question: "Forward to whom?" }, askedAt: null, answerBy: "run",
  });

  it("knows when the status and the chat disagree", () => {
    expect(statusWaitsWithNoCard("waiting_for_you", false)).toBe(true);
    expect(statusWaitsWithNoCard("parked", false)).toBe(true);
    expect(statusWaitsWithNoCard("waiting_for_you", true)).toBe(false);
    expect(statusWaitsWithNoCard("working", false)).toBe(false);
  });

  it("draws the waiting card of the log that the chat does not show", () => {
    const log = [q("r1")];
    const out = missingWaitingCards(log, knownCardIds(log, []));
    expect(out).toEqual([{ name: "elicitation_requested", value: log[0].value, requestId: "r1" }]);
  });

  it("never draws again a card that shows, or that the member answered here", () => {
    const answered: CardLogEntry = { name: CARD_ANSWERED, value: { request_id: "r2", answer: "Kiran" } };
    const log = [q("r1"), q("r2"), answered];
    expect(missingWaitingCards(log, knownCardIds(log, ["r1"]))).toEqual([]);
  });

  it("with no card event at all, the server's live ask draws the card", () => {
    // The live stream missed the event, so the log is empty.
    expect(missingWaitingCards([], knownCardIds([], []))).toEqual([]);
    // A live ask is drawn only on this path; the reload path keeps new_run only.
    expect(cardsToRestore([live("r3")], new Set())).toEqual([]);
    expect(cardsToRestore([live("r3")], new Set(), true))
      .toEqual([{ name: "user_input_requested", value: { request_id: "r3", question: "Forward to whom?" } }]);
    expect(cardsToRestore([live("r3")], new Set(["r3"]), true)).toEqual([]);
  });

  it("AgentChat draws them when the status waits and no card waits", () => {
    const chat = readFileSync(fileURLToPath(new URL("../components/AgentChat.tsx", import.meta.url)), "utf8");
    expect(chat).toContain("const noCardShows = statusWaitsWithNoCard(run.phase, cardWaits);");
    expect(chat).toContain("for (const c of missingWaitingCards(log, known)) {");
    expect(chat).toContain("cardsToRestore(asks ?? [], known, true)");
  });
});

describe("planCardRedraw: question_resolved (ASK-1)", () => {
  const resolved = (id: string, answer: string): CardLogEntry => ({
    name: "question_resolved", value: { request_id: id, answer },
  });

  it("a question that the server closed never redraws as waiting", () => {
    for (const answer of ["ANSWERED", "DECLINED", "CLOSED_BY_MESSAGE"]) {
      expect(planCardRedraw([quest("q1"), resolved("q1", answer)])[0].waiting).toBe(false);
      expect(planCardRedraw([ask("q2"), resolved("q2", answer)])[0].waiting).toBe(false);
    }
  });

  it("a timeout leaves the question as it was, and an approval card ignores the event", () => {
    expect(planCardRedraw([quest("q1"), resolved("q1", "TIMEOUT")])[0].waiting).toBe(true);
    expect(planCardRedraw([confirm("c1"), resolved("c1", "CLOSED_BY_MESSAGE")])[0].waiting).toBe(true);
  });
});

describe("a question that the run moved past (ASK-1b, owner report 2026-12-10)", () => {
  it("the log gives each moved question once, and only on model output", () => {
    const t = "t-moved-ids";
    clearCardLog(t);
    noteCardEvent(t, "elicitation_requested", { request_id: "ce0af8", questions: [] });
    noteCardEvent(t, "confirmation_requested", { request_id: "c6cb5e", title: "Send?" });
    expect(noteRunMoved(t, "progress")).toEqual([]);
    expect(noteRunMoved(t, "delta")).toEqual(["ce0af8"]);
    // A second turn of output moves nothing new: the card settles once.
    expect(noteRunMoved(t, "delta")).toEqual([]);
    expect(noteRunMoved(t, "message_start")).toEqual([]);
    clearCardLog(t);
  });

  it("settles each moved question that the server's real list does not hold", () => {
    const live = (id: string) => ({ requestId: id });
    // A card answered before ASK-1: its row reads answered, so it is off the list.
    expect(questionsToSettle(["ce0af8"], [])).toEqual(["ce0af8"]);
    // A parked card is on the list: it stays open.
    expect(questionsToSettle(["ce0af8"], [live("ce0af8")])).toEqual([]);
    expect(questionsToSettle(["a", "b"], [live("b")])).toEqual(["a"]);
    // A failed read settles nothing.
    expect(questionsToSettle(["ce0af8"], null)).toEqual([]);
  });

  it("the stream loops send the signal, and AgentChat folds through the one fold", () => {
    const hook = readFileSync(fileURLToPath(new URL("../hooks/useAgentChat.ts", import.meta.url)), "utf8");
    expect(hook.match(/name: QUESTION_MOVED, value: \{ request_ids: moved \}/g)?.length).toBe(2);
    const chat = readFileSync(fileURLToPath(new URL("../components/AgentChat.tsx", import.meta.url)), "utf8");
    expect(chat).toContain("name === QUESTION_MOVED");
    expect(chat).toContain("questionsToSettle(moved, asks)");
    // One fold for both events, and it keeps the card's place (task 5535).
    expect(chat.match(/foldQuestion\(/g)?.length).toBe(2);
    expect(chat).toContain("const foldQuestion = (");
    expect(chat).toContain("place: ReturnType<typeof answeredPlace> = answeredPlace()");
    expect(QUESTION_MOVED).toBe("question_moved");
  });
});

describe("an approval card that was answered never comes back as waiting (ASK-1b, card c6cb5e)", () => {
  const hook = () => readFileSync(fileURLToPath(new URL("../hooks/useAgentChat.ts", import.meta.url)), "utf8");
  const chat = () => readFileSync(fileURLToPath(new URL("../components/AgentChat.tsx", import.meta.url)), "utf8");

  it("a replay gives each approval it wrote past once, and the card still reads as waiting", () => {
    const t = "t-approval-moved";
    clearCardLog(t);
    noteCardEvent(t, "confirmation_requested", { request_id: "c6cb5e", title: "Build it?" });
    expect(approvalsMoved(t, "tool_start")).toEqual([]);
    expect(approvalsMoved(t, "delta")).toEqual(["c6cb5e"]);
    expect(approvalsMoved(t, "delta")).toEqual([]);
    // The stream proves nothing: only the server's list closes the card.
    expect(planCardRedraw(getCardLog(t))[0].waiting).toBe(true);
    clearCardLog(t);
  });

  it("an approval that the stream closed, or that this tab answered, is not asked about", () => {
    const t = "t-approval-closed";
    clearCardLog(t);
    noteCardEvent(t, "confirmation_requested", { request_id: "c1", title: "Build it?" });
    noteCardEvent(t, "confirmation_resolved", { request_id: "c1", answer: "APPROVE" });
    noteCardEvent(t, "confirmation_requested", { request_id: "c2", title: "Build it?" });
    noteCardAnswered(t, "c2", "APPROVE");
    expect(approvalsMoved(t, "delta")).toEqual([]);
    clearCardLog(t);
  });

  it("only the replay loop sends the signal, so a live card is never asked about for it", () => {
    expect(hook().match(/approvalsMoved\(threadId/g)?.length).toBe(1);
    expect(hook().match(/name: APPROVAL_MOVED/g)?.length).toBe(1);
  });

  it("the one way out asks the server's list, and it sends no answer (typed words never approve)", () => {
    const src = chat();
    const body = src.slice(src.indexOf("const settleCards = "), src.indexOf("// Subscribe to agent events"));
    expect(body).toContain("fetchPendingAsksOrNull(threadId)");
    expect(body).toContain("questionsToSettle(ids, asks)");
    expect(body).toContain('dispatchConfirmation({ type: "resolved", requestId: id })');
    expect(body).not.toMatch(/postRespondInput|submitText|answerConfirmation|APPROVE/);
    // A room can show the card of another member, so nothing settles there.
    expect(src).toContain("if (!shownCards || !listKeptRef.current || isRoom) return;");
    expect(src).toContain('if (name === APPROVAL_MOVED && value && typeof value === "object" && threadId && !isRoom) {');
  });
});
