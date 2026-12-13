/**
 * The pure side of the two setup cards (SET-1b, task 6264). The card render
 * is held by `components/genui/crmSetupCards.render.test.ts`.
 */
import { describe, expect, it } from "vitest";

import { askOutcome, sentFormValues } from "@/lib/askOutcome";
import {
  closingOf, factsFrom, pathAnswer, pathCount, pipelinesFrom, setupOutcome, understoodAnswer, winOf,
} from "@/lib/crmSetupCards";

const PIPES = [
  { name: "Sales", kind: "deal", stages: [
    "Enquiry", { name: "Proposal", win_chance: 40 }, { name: "Won (won)" }, { name: "Lost (lost)", win_chance: 30 },
  ] },
  { name: "AMC renewals", stages: [{ name: "Due", win_chance: "70" }] },
];

describe("the facts", () => {
  it("reads strings and objects, and drops an empty line", () => {
    expect(factsFrom(["Sells pumps", { text: " To farms ", source: "from your message" }, "", { text: "" }]))
      .toEqual([{ text: "Sells pumps", source: "" }, { text: "To farms", source: "from your message" }]);
    expect(factsFrom("nope")).toEqual([]);
  });
  it("answers with the edited lines in the form-card shape", () => {
    const a = understoodAnswer([{ text: "A", source: "x" }, { text: "", source: "" }]);
    expect(a).toBe('That\'s right — {"facts":["A"]}');
    expect(sentFormValues(a)).toEqual({ facts: ["A"] });
  });
});

describe("the path", () => {
  it("reads stages, win chances and the won and lost rule", () => {
    const [sales, amc] = pipelinesFrom(PIPES);
    expect(sales.stages.map((s) => [s.name, s.type, s.win])).toEqual([
      ["Enquiry", null, null], ["Proposal", null, 40], ["Won", "won", 100], ["Lost", "lost", 0],
    ]);
    expect(amc.stages[0].win).toBe(70);
    expect(pathCount([sales, amc])).toBe("2 pipelines · 5 stages");
  });
  it("takes the (won) and (lost) suffix off a name, also in an object", () => {
    const [p] = pipelinesFrom([{ name: "S", stages: [{ name: "Contract signed (won)" }, "Dead (lost)"] }]);
    expect(p.stages.map((s) => [s.name, s.type])).toEqual([["Contract signed", "won"], ["Dead", "lost"]]);
  });
  it("sends no type for a stage that has none, so the CRM reuses a stage it has", () => {
    const a = pathAnswer(pipelinesFrom([{ name: "S", stages: ["Proposal", { name: "Won" }] }]));
    expect(a).not.toContain("type");
  });
  it("reads a plain closing name as closing, for the card only", () => {
    const [p] = pipelinesFrom([{ name: "S", stages: [{ name: "Proposal", win_chance: 40 }, "Closed Won", { name: "Lost", win_chance: 30 }] }]);
    expect(p.stages.map((s) => [s.name, closingOf(s), s.win])).toEqual([
      ["Proposal", null, 40], ["Closed Won", "won", 100], ["Lost", "lost", 0],
    ]);
    expect(sentFormValues(pathAnswer([p]))).toEqual({ pipelines: [{ name: "S", kind: "deal", stages: [
      { name: "Proposal", win_chance: 40 }, { name: "Closed Won", win_chance: 100 }, { name: "Lost", win_chance: 0 },
    ] }] });
  });
  it("clamps a win chance", () => {
    expect([winOf(150), winOf(-4), winOf("x"), winOf(null)]).toEqual([100, 0, null, null]);
  });
  it("answers in the shape crm_apply_setup takes, and drops an empty stage or pipeline", () => {
    const plan = pipelinesFrom(PIPES);
    plan[0].stages.push({ name: "  ", type: null, win: null });
    plan.push({ name: "Empty", kind: "deal", stages: [] });
    const got = sentFormValues(pathAnswer(plan)) as { pipelines: { name: string; stages: unknown[] }[] };
    expect(got.pipelines.map((p) => p.name)).toEqual(["Sales", "AMC renewals"]);
    expect(got.pipelines[0].stages).toEqual([
      { name: "Enquiry" },
      { name: "Proposal", win_chance: 40 },
      { name: "Won", type: "won", win_chance: 100 },
      { name: "Lost", type: "lost", win_chance: 0 },
    ]);
  });
  it("leaves the win chance off a lead pipeline", () => {
    const a = pathAnswer([{ name: "Leads", kind: "lead", stages: [{ name: "New", type: null, win: 20 }] }]);
    expect(a).not.toContain("win_chance");
  });
});

describe("the folded line", () => {
  it("says what the member sent", () => {
    expect(askOutcome({ view: { type: "template", props: { name: "crmSetupPath", data: {} } } },
      pathAnswer(pipelinesFrom(PIPES)))).toBe("Plan sent · 2 pipelines · 5 stages");
    expect(setupOutcome("crmSetupUnderstood", understoodAnswer([{ text: "A", source: "" }])))
      .toBe("Confirmed · 1 line");
    expect(setupOutcome("crmSetupPath", "Apply")).toBe("Plan sent");
    expect(setupOutcome("crmSetupPath", "Answered in the chat")).toBe("Answered in the chat");
  });
});
