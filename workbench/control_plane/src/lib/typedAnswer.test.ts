import { describe, expect, it } from "vitest";
import { blockingAnswer, userInputAnswer } from "./elicitationAnswer";
import { cardPicksOf, isBareStop, questionResolvedFold, typedAnswers, typedAnswerTarget } from "./typedAnswer";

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
