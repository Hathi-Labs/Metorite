import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { blockingAnswer, userInputAnswer } from "./elicitationAnswer";
import { cardPicksOf, isBareStop, questionResolvedFold, typedAnswers, typedAnswerTarget } from "./typedAnswer";
import { ANSWER_PLACEHOLDER, ANSWER_SEND_LABEL, answeringCaption } from "./typedAnswer";

const ask = { requestId: "r1", allowFreeform: true };
const q = (over: Record<string, unknown> = {}) => ({ header: "Email", question: "What is Venna's email?", ...over });

describe("typedAnswerTarget", () => {
  it("answers a waiting ask_user prompt that takes text", () => {
    expect(typedAnswerTarget({ userInput: ask, elicitation: null })).toBe("userInput");
  });

  it("steers when the prompt only takes picks", () => {
    expect(typedAnswerTarget({ userInput: { ...ask, allowFreeform: false }, elicitation: null })).toBeNull();
  });

  it("steers once the question is answered or declined", () => {
    expect(typedAnswerTarget({ userInput: { ...ask, answered: "x" }, elicitation: null })).toBeNull();
    expect(typedAnswerTarget({ userInput: { ...ask, declined: true }, elicitation: null })).toBeNull();
  });

  it("answers a parked card of one question", () => {
    expect(typedAnswerTarget({ userInput: null, elicitation: { requestId: "e1", questions: [q()] } })).toBe("elicitation");
  });

  it("steers for a card of several questions, a CRM card, or one that parks no run", () => {
    expect(typedAnswerTarget({ userInput: null, elicitation: { requestId: "e1", questions: [q(), q({ header: "B" })] } })).toBeNull();
    expect(typedAnswerTarget({ userInput: null, elicitation: { requestId: "e1", questions: [q({ crm_question: "purpose:stage", allowFreeformInput: false })] } })).toBeNull();
    expect(typedAnswerTarget({ userInput: null, elicitation: { questions: [q()] } })).toBeNull();
  });

  // ASK-1 (owner report 2026-12-10): changed on purpose. A card of one
  // question with options and no box used to keep the steer, and the words
  // sat behind the card. Now typed words answer it.
  it("answers a card of one question that only offered picks", () => {
    const picks = q({ allowFreeformInput: false, options: [{ label: "Home" }, { label: "Office" }] });
    expect(typedAnswerTarget({ userInput: null, elicitation: { requestId: "e1", questions: [picks] } })).toBe("elicitation");
  });

  it("steers when two questions wait, because the text names neither", () => {
    expect(typedAnswerTarget({ userInput: ask, elicitation: { requestId: "e1", questions: [q()] } })).toBeNull();
  });
});

describe("typedAnswers beside what is on the card (review of PR 4282, P1-3)", () => {
  const several = [{ header: "Topics", question: "Which?", multiSelect: true, options: [{ label: "Prices" }, { label: "Dates" }] }];
  const onePick = [{ header: "Room", question: "Which?", options: [{ label: "Blue" }] }];

  it("the ticks of a question with several choices go with the words", () => {
    const got = typedAnswers("elicitation", "and hours", several, { Topics: { selected: ["Prices"] } });
    expect(got).toEqual({ Topics: { selected: ["Prices"], freeform: "and hours" } });
    expect(blockingAnswer(several, got).answer).toBe("[Topics]\nSelected: Prices\nAnswer: and hours");
  });

  it("the words of the card's own line go too", () => {
    expect(typedAnswers("elicitation", "by Friday", onePick, { Room: { selected: [], freeform: "the big hall" } }))
      .toEqual({ Room: { freeform: "the big hall\nby Friday" } });
  });

  it("a pick of a question with one choice gives way to the words", () => {
    expect(typedAnswers("elicitation", "the big hall", onePick, { Room: { selected: ["Blue"] } }))
      .toEqual({ Room: { freeform: "the big hall" } });
  });
});

describe("typedAnswers", () => {
  it("makes the same wire answer as the card's own typed text", () => {
    expect(userInputAnswer(typedAnswers("userInput", " Veena is the name "))).toEqual({
      answer: "Veena is the name",
      wasFreeform: true,
    });
    const questions = [q()];
    expect(blockingAnswer(questions, typedAnswers("elicitation", "veena@fracktal.in", questions))).toEqual({
      answer: "veena@fracktal.in",
      wasFreeform: true,
    });
  });
});

describe("cardPicksOf (ASK-1)", () => {
  const two = [q({ header: "Address" }), q({ header: "Time" })];

  it("sends the picks made so far, and only those", () => {
    expect(cardPicksOf("a".repeat(32), two, { Address: { selected: ["Office"] }, Time: { selected: [] } })).toEqual({
      request_id: "a".repeat(32),
      answer: "[Address]\nSelected: Office",
    });
  });

  it("sends nothing with no picks or no request id", () => {
    expect(cardPicksOf("a".repeat(32), two, { Address: { selected: [] } })).toBeNull();
    expect(cardPicksOf(undefined, two, { Address: { selected: ["Office"] } })).toBeNull();
    expect(cardPicksOf("a".repeat(32), two, undefined)).toBeNull();
  });
});

describe("questionResolvedFold (ASK-1)", () => {
  it("folds an answered, a declined and a closed card, and leaves a timeout open", () => {
    expect(questionResolvedFold("ANSWERED")).toBe("answered");
    expect(questionResolvedFold("DECLINED")).toBe("declined");
    expect(questionResolvedFold("CLOSED_BY_MESSAGE")).toBe("chat");
    expect(questionResolvedFold("TIMEOUT")).toBeNull();
    expect(questionResolvedFold("CANCELLED")).toBeNull();
  });
});

describe("isBareStop (ASK-1)", () => {
  it("reads a bare stop word, with its marks", () => {
    expect(isBareStop("stop")).toBe(true);
    expect(isBareStop("  Stop! ")).toBe(true);
    expect(isBareStop("never mind.")).toBe(true);
  });
  it("does not read a sentence that has the word in it", () => {
    expect(isBareStop("stop the deploy")).toBe(false);
    expect(isBareStop("Office")).toBe(false);
    expect(isBareStop("")).toBe(false);
  });
});

describe("answeringCaption (ASK-2, task 5888)", () => {
  const q = (over: Record<string, unknown> = {}) => ({ header: "Room", question: "Which room do I book?", ...over });
  const card = (questions: Record<string, unknown>[], over: Record<string, unknown> = {}) =>
    ({ requestId: "r1", questions: questions as never, ...over });

  it("names the one question while it waits, before any typing", () => {
    expect(answeringCaption({ userInput: null, elicitation: card([q()]) })).toBe("Answering: Which room do I book?");
    expect(answeringCaption({ userInput: null, elicitation: card([q(), q({ header: "Time" })]) })).toBe("Answering: 2 questions");
    expect(answeringCaption({ userInput: { requestId: "u", allowFreeform: true, question: "Who?" }, elicitation: null }))
      .toBe("Answering: Who?");
  });

  it("says nothing when the words do not answer a question", () => {
    expect(answeringCaption({ userInput: null, elicitation: null })).toBeNull();
    expect(answeringCaption({ userInput: null, elicitation: card([q()], { answered: "Blue" }) })).toBeNull();
    expect(answeringCaption({ userInput: null, elicitation: card([q()], { declined: true }) })).toBeNull();
    expect(answeringCaption({ userInput: null, elicitation: card([q({ crm_question: "x" })]) })).toBeNull();
    expect(answeringCaption({ userInput: { requestId: "u", allowFreeform: false, question: "Pick" }, elicitation: null })).toBeNull();
    expect(answeringCaption({
      userInput: { requestId: "u", allowFreeform: true, question: "Who?" }, elicitation: card([q()]),
    })).toBeNull();
    // A card with no request id parks no run.
    expect(answeringCaption({ userInput: null, elicitation: { questions: [q()] as never } })).toBeNull();
  });

  it("keeps the caption to one short line", () => {
    const long = "word ".repeat(40);
    const got = answeringCaption({ userInput: null, elicitation: card([q({ question: long })]) })!;
    expect(got.length).toBeLessThanOrEqual("Answering: ".length + 80);
    expect(got.endsWith("…")).toBe(true);
    expect(ANSWER_PLACEHOLDER).toBe("Type your answer, or pick one above");
    expect(ANSWER_SEND_LABEL).toBe("Answer");
  });

  it("AgentChat shows it in the caption row, the placeholder and the Send name", () => {
    const chat = readFileSync(fileURLToPath(new URL("../components/AgentChat.tsx", import.meta.url)), "utf8");
    expect(chat).toContain("const answering = answeringCaption({ userInput, elicitation });");
    expect(chat).toContain("? ANSWER_PLACEHOLDER");
    expect(chat).toContain(": answering ? ANSWER_SEND_LABEL : undefined");
    expect(chat).toContain("data-answer-caption");
    // Typing hands the row to the steer caption ("Answers the question above").
    expect(chat).toContain(": answering && !input.trim() ? (");
    expect(chat.match(/tapToAnswer\n/g)?.length).toBe(2);
    // Review of PR 4282, P1-4: a digit in the message box is text. It picked an
    // option at once, so a member who began to type "2 weeks" sent option 2.
    expect(chat).not.toMatch(/\[1-9\]|cardPickRef|Number\(e\.key\)/);
    // The words go with the ticks of the card (P1-3).
    expect(chat).toContain('typedAnswers("elicitation", text, elicitation?.questions, cardPicksNow())');
  });
});
