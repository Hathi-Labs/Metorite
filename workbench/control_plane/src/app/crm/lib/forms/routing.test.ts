import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { createFormsStub, LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "./__fixtures__/formsStub";
import { isDirty, modelOf, patchField, removeField, setTarget, setType, toInput, validate, type FormModel } from "./editorState";
import { FORM_ERROR_WORDS } from "./formsErrors";
import {
  addSwitchQuestion,
  asksBeforeMove,
  followChoices,
  movesAnswers,
  moveWords,
  pipelinesFor,
  retarget,
  routingIssues,
  ruleRows,
  rulesOn,
  RULES_MAX,
  rulesSentence,
  setRule,
  startRules,
} from "./routing";
import { testWords } from "./resultsModel";
import type { Form, FormStatus, FormsLists, FormTestResult, Routing } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const of = (status: FormStatus) => seedForms().find((f) => f.status === status)!;
/** The seeded Deal form. `f4` is its dropdown: "1 to 10" and "11 to 50". */
const deal = (): FormModel => modelOf(of("draft"));
const split = (): FormModel => startRules(deal(), lists);
const rules = (m: FormModel) => (m.routing as Routing).rules;
const messages = (m: FormModel) => routingIssues(m, lists).map((i) => i.message);

describe("turning the rules on", () => {
  it("makes one rule for each choice of the first dropdown, in the place of the form", () => {
    const m = split();
    expect(m.routing).toEqual({
      field_key: "f4",
      rules: ["1 to 10", "11 to 50"].map((choice) => ({ choice, pipeline_id: "pl-sales", stage_id: "st-new", owner_rule: null })),
    });
    expect(messages(m)).toEqual([]);
    expect(validate(m, lists).map((i) => i.message)).toEqual(validate(deal(), lists).map((i) => i.message));
  });
  it("starts a Lead form with no pipeline in its first lead pipeline", () => {
    const m: FormModel = { ...modelOf(of("live")), fields: [...of("live").fields, { key: "f9", label: "Need", type: "select", required: false, options: ["A", "B"], maps_to: null }] };
    expect(rules(startRules(m, lists))[0]).toEqual({ choice: "A", pipeline_id: "lp-web", stage_id: null, owner_rule: null });
    expect(startRules(m, { ...lists, leadPipelines: [] }).routing).toBeNull();
  });
  it("adds a dropdown question when the form has none, and rules on it", () => {
    const m = addSwitchQuestion(removeField(deal(), "f4"), lists);
    const field = m.fields.at(-1)!;
    expect(field).toMatchObject({ type: "select", label: "What do you need?", required: true, options: ["Option 1", "Option 2"] });
    expect(m.routing?.field_key).toBe(field.key);
    expect(rules(m)).toHaveLength(2);
    expect(messages(m)).toEqual([]);
  });
  it("holds 20 rules at most", () => {
    const many = patchField(deal(), "f4", { options: Array.from({ length: 30 }, (_, i) => `C${i}`) });
    expect(rulesOn(many, "f4", lists)?.rules).toHaveLength(RULES_MAX);
  });
});

describe("a rule", () => {
  it("changes, goes away and comes back", () => {
    const one = setRule(split().routing!, "1 to 10", { pipeline_id: "pl-ent", stage_id: "en-intro" });
    expect(one.rules[0]).toMatchObject({ choice: "1 to 10", pipeline_id: "pl-ent", stage_id: "en-intro" });
    const none = setRule(one, "1 to 10", null);
    expect(none.rules.map((r) => r.choice)).toEqual(["11 to 50"]);
    const back = setRule(none, "1 to 10", { pipeline_id: "pl-ent", stage_id: "en-intro" });
    expect(back.rules.at(-1)).toEqual({ choice: "1 to 10", pipeline_id: "pl-ent", stage_id: "en-intro", owner_rule: null });
  });
  it("shows a row for each choice, with no rule for Anything else", () => {
    const m = { ...split(), routing: setRule(split().routing!, "11 to 50", null) };
    expect(ruleRows(m).map((r) => [r.choice, !!r.rule, r.gone])).toEqual([["1 to 10", true, false], ["11 to 50", false, false]]);
    expect(messages(m)).toEqual([]);
  });
  it("starts in a pipeline of the new kind after a change of Lead or Deal", () => {
    const m = { ...split(), routing: setRule(split().routing!, "1 to 10", { owner_rule: { kind: "member", email: OWNERS[1].email } }) };
    const lead = retarget(setTarget(m, "lead", lists), lists);
    expect(rules(lead)[0]).toEqual({ choice: "1 to 10", pipeline_id: "lp-web", stage_id: null, owner_rule: { kind: "member", email: OWNERS[1].email } });
    expect(retarget(setTarget(m, "lead", lists), { ...lists, leadPipelines: [] }).routing).toBeNull();
    const one = setTarget(deal(), "lead", lists);
    expect(retarget(one, lists)).toBe(one);
  });
});

describe("a change of the choices", () => {
  const edit = (m: FormModel, options: string[]) => followChoices(m, patchField(m, "f4", { options }));
  it("takes the rule along when one choice gets another name", () => {
    let m = split();
    for (const typed of ["1 to 1", "1 to 12", "1 to 12 people"]) m = edit(m, [typed, "11 to 50"]);
    expect(rules(m).map((r) => r.choice)).toEqual(["1 to 12 people", "11 to 50"]);
    expect(messages(m)).toEqual([]);
  });
  it("says in plain words which rule has no choice any more", () => {
    const m = edit(split(), ["1 to 10"]);
    expect(messages(m)).toEqual(['The question has no choice "11 to 50" any more. Remove this rule, or put the choice back.']);
    expect(ruleRows(m).at(-1)).toMatchObject({ choice: "11 to 50", gone: true });
    const fixed = { ...m, routing: setRule(m.routing!, "11 to 50", null) };
    expect(messages(fixed)).toEqual([]);
  });
  it("leaves a new choice with no rule, and keeps the rules when two choices swap", () => {
    const more = edit(split(), ["1 to 10", "11 to 50", "More"]);
    expect(ruleRows(more).at(-1)).toEqual({ choice: "More", rule: null, gone: false });
    const swapped = edit(split(), ["11 to 50", "1 to 10"]);
    expect(rules(swapped).map((r) => r.choice)).toEqual(["1 to 10", "11 to 50"]);
    expect(messages(swapped)).toEqual([]);
  });
  it("says that the question is gone, or is no dropdown", () => {
    expect(messages(removeField(split(), "f4"))).toEqual(["The question that picks the pipeline is gone. Pick another question, or choose One place."]);
    expect(messages(setType(split(), "f4", "text", lists))[0]).toContain('"Team size" is not a dropdown list any more.');
  });
});

describe("the issues of the rules", () => {
  const withRule = (patch: object) => ({ ...split(), routing: setRule(split().routing!, "1 to 10", patch) });
  it.each([
    [{ pipeline_id: "nope" }, 'The pipeline for "1 to 10" is gone. Pick another one.'],
    [{ pipeline_id: "lp-web" }, 'The pipeline for "1 to 10" is gone. Pick another one.'],
    [{ stage_id: null }, 'Pick the stage for "1 to 10".'],
    [{ stage_id: "en-intro" }, 'Pick the stage for "1 to 10".'],
    [{ stage_id: "st-won" }, 'Pick the stage for "1 to 10".'],
    [{ owner_rule: { kind: "member", email: "gone@example.com" } }, 'The owner for "1 to 10" is not a member any more. Pick another owner.'],
  ])("%o", (patch, message) => {
    const found = routingIssues(withRule(patch), lists);
    expect(found).toEqual([{ section: "routing", message, choice: "1 to 10" }]);
  });
  it("needs one rule, and has none for a form with one place", () => {
    expect(messages({ ...split(), routing: { field_key: "f4", rules: [] } })).toEqual(["Pick a pipeline for one choice or more, or choose One place."]);
    expect(messages(deal())).toEqual([]);
  });
  it("uses the pipelines of the target, in order", () => {
    expect(pipelinesFor("lead", lists).map((p) => p.id)).toEqual(["lp-web", "lp-fair"]);
    expect(pipelinesFor("deal", lists).map((p) => p.id)).toEqual(["pl-sales", "pl-ent"]);
    expect(pipelinesFor("lead", { pipelines: PIPELINES })).toEqual([]);
  });
});

describe("the save", () => {
  it("sends the rules, and null for one place", () => {
    expect(toInput(deal()).routing).toBeNull();
    const m = split();
    expect(toInput(m).routing).toEqual(m.routing);
    expect(isDirty(m, deal())).toBe(true);
    expect(modelOf({ ...of("draft"), routing: m.routing }).routing).toEqual(m.routing);
  });
  it("saves through the client, and reads the same rules back", async () => {
    const stub = createFormsStub();
    const form = of("draft");
    const reply = stub.handle("PATCH", `/api/crm/forms/${form.id}`, { ...toInput(split()), version: 1 });
    expect(reply.status).toBe(200);
    expect((JSON.parse(reply.body) as Form).routing).toEqual(split().routing);
  });
});

describe("the move of a form that is in use (WF-2a)", () => {
  const moved = (m: FormModel): FormModel => ({ ...m, deal_pipeline_id: "pl-ent", deal_stage_id: "en-intro" });
  const at = (status: FormStatus, total: number) => ({ status, submissions_total: total });
  it("is a change of the target, the pipeline, the stage or the rules", () => {
    const m = deal();
    expect(movesAnswers(m, m)).toBe(false);
    expect(movesAnswers({ ...m, name: "Other" }, m)).toBe(false);
    expect(movesAnswers({ ...m, deal_stage_id: "st-qual" }, m)).toBe(true);
    expect(movesAnswers(moved(m), m)).toBe(true);
    expect(movesAnswers({ ...m, target: "lead" }, m)).toBe(true);
    expect(movesAnswers({ ...m, lead_pipeline_id: "lp-web" }, m)).toBe(true);
    expect(movesAnswers(split(), m)).toBe(true);
    const { routing: _, ...old } = m;
    expect(movesAnswers(m, old as FormModel), "a form with no such key has one place").toBe(false);
  });
  it.each([
    ["live", 0, true], ["live", 128, true], ["paused", 57, true], ["draft", 3, true], ["draft", 0, false], ["closed", 342, false],
  ] as const)("asks first for a %s form with %i answers: %s", (status, total, want) => {
    expect(asksBeforeMove(at(status, total), moved(deal()), deal())).toBe(want);
    expect(asksBeforeMove(at(status, total), { ...deal(), name: "Other" }, deal())).toBe(false);
  });
  it("never asks for a new form", () => {
    expect(asksBeforeMove(null, moved(deal()), deal())).toBe(false);
  });
  it("says where new answers go, and that the old ones stay", () => {
    expect(moveWords(moved(deal()), lists, 128)).toBe("New answers go to Enterprise, at Intro call. The 128 answers you have stay where they are.");
    expect(moveWords(moved(deal()), lists, 1)).toBe("New answers go to Enterprise, at Intro call. The 1 answer you have stays where it is.");
    expect(moveWords(moved(deal()), lists, 0)).toBe("New answers go to Enterprise, at Intro call. This form has no answers yet.");
    const lead = modelOf(of("live"));
    expect(moveWords({ ...lead, lead_pipeline_id: "lp-fair" }, lists, 2)).toContain("New answers go to Trade fair. The 2");
    expect(moveWords(lead, lists, 2)).toContain("New answers go to your leads, with no pipeline. The 2");
  });
  it("names each rule", () => {
    const m = { ...split(), routing: setRule(split().routing!, "1 to 10", { pipeline_id: "pl-ent", stage_id: "en-intro" }) };
    expect(moveWords(m, lists, 2).split("\n")).toEqual([
      "New answers go to:",
      '"1 to 10": Enterprise, at Intro call',
      '"11 to 50": Sales pipeline, at New enquiry',
      "Anything else: Sales pipeline, at New enquiry",
      "",
      "The 2 answers you have stay where they are.",
    ]);
    expect(rulesSentence(m, lists)).toBe(
      'Each submission finds or makes the contact and the company, then opens a Deal. The answer to "Team size" picks the place. Any other answer goes to Sales pipeline, at New enquiry.',
    );
    const lead = retarget(setTarget(m, "lead", lists), lists);
    expect(rulesSentence({ ...lead, lead_pipeline_id: "lp-fair" }, lists)).toContain("Each submission becomes a Lead. The answer to");
  });
});

describe("the test dialog says where the answer lands", () => {
  const base: FormTestResult = { outcome: "created", record_kind: "deal", record: { values: { name: "Rohan" }, owner_email: null }, task_to: null, consent: [], mail: null, mail_on: false, door: "open" };
  const form = of("draft");
  const place = { pipeline: "Spares", stage: "New order", choice: "Spare parts", other: false, gone: false };
  it("uses the place of the answer, and not the place of the form", () => {
    const lines = testWords({ ...base, place }, form, lists);
    expect(lines[0]).toBe("It would make a deal in Spares, at New order, for Rohan.");
    expect(lines).toContain('The answer "Spare parts" picked this place.');
  });
  it("says Anything else, and a place that is gone", () => {
    expect(testWords({ ...base, place: { ...place, choice: null, other: true } }, form, lists)).toContain('No rule fits this answer, so it goes to "Anything else".');
    const gone = testWords({ ...base, outcome: "needs_fix", place: { ...place, choice: null, other: true, gone: true } }, form, lists).join(" ");
    expect(gone).toContain("is gone. Pick another one in the Edit tab.");
    expect(gone).not.toContain("only part of the answers");
  });
  it("leaves out a lead with no pipeline, and works with an older server", () => {
    const lead = { ...base, record_kind: "lead", record: { values: { lead_name: "Rohan" }, owner_email: null } };
    expect(testWords({ ...lead, place: { ...place, pipeline: null, choice: null } }, of("live"), lists)[0]).toBe("It would make a lead, for Rohan.");
    expect(testWords(base, form, lists)[0]).toBe("It would make a deal in Sales pipeline, at New enquiry, for Rohan.");
  });
});

describe("the rules and the server (`form_routing.py`)", () => {
  const source = readFileSync(new URL("../../../../../../../apps/services/gateway/gateway/routes/crm/form_routing.py", import.meta.url), "utf-8");
  it("has the same limit, the same keys, and words for each code", () => {
    expect(Number(/^RULES_MAX = (\d+)/m.exec(source)?.[1])).toBe(RULES_MAX);
    const keys = (name: string) => [...(new RegExp(`class ${name}\\(BaseModel\\)[\\s\\S]*?(?=\\n\\n\\n)`).exec(source)?.[0] ?? "").matchAll(/^ {4}([a-z_]+): /gm)].map((m) => m[1]);
    expect(keys("Routing")).toEqual(Object.keys(split().routing!));
    expect(keys("Rule")).toEqual(Object.keys(rules(split())[0]));
    const codes = [...source.matchAll(/_refused\(\s*"([a-z_]+)"/g)].map((m) => m[1]);
    expect(new Set(codes).size).toBeGreaterThan(4);
    expect(codes.filter((c) => !FORM_ERROR_WORDS[c])).toEqual([]);
  });
});
