import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { bodyOf } from "../../components/forms/TestDialog";
import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "./__fixtures__/formsStub";
import { whatChanges } from "./drafts";
import { isDirty, modelOf, moveField, patchField, removeField, requiredIssues, setType, toInput, typesFor, validate, TYPES, type FormModel } from "./editorState";
import { formsErrorMessage } from "./formsErrors";
import { kitOn } from "./formsFlag";
import { followRules, hiddenKeys, isKit, KIT_TYPES, ruleOn, ruleProblem, ruleWords, SCALE, SOURCE_TYPES, sourcesFor } from "./kit";
import { moduleDraftOf } from "./moduleFromForm";
import { previewField } from "./previewModel";
import { answerRows } from "./resultsModel";
import type { FormField, FormsLists } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const f = (key: string, type: FormField["type"], over: Partial<FormField> = {}): FormField => ({ key, label: key, type, required: false, maps_to: null, ...over });
const QUESTIONS: FormField[] = [
  f("need", "select", { options: ["A demo", "Help"] }),
  f("which", "multiselect", { options: ["Tasks", "Mail"], show_if: { key: "need", is: "A demo" } }),
  f("size", "number", { show_if: { key: "which", is: "Tasks" } }),
  f("stars", "rating"),
];
const base = () => modelOf(seedForms()[0]);
const form = (extra: FormField[] = QUESTIONS): FormModel => ({ ...base(), fields: [...base().fields, ...extra] });
const problems = (m: FormModel) => validate(m, lists).map((i) => i.message);
const server = readFileSync(new URL("../../../../../../../apps/services/gateway/gateway/routes/crm/form_kit.py", import.meta.url), "utf-8");

describe("the kit and the server", () => {
  it("has the types, the sources and the numbers of form_kit.py", () => {
    expect(server).toContain(`CHOOSE_MANY = "${KIT_TYPES[0]}"`);
    expect(server).toContain(`RATING = "${KIT_TYPES[1]}"`);
    expect(server).toContain(`SOURCES: tuple[str, ...] = ("${SOURCE_TYPES[0]}", CHOOSE_MANY)`);
    expect(server).toContain(`SCALE: tuple[int, ...] = (${SCALE.join(", ")})`);
  });
  it("is off unless the server says so, and a question keeps a type that it has", () => {
    expect([kitOn({ form_kit: true } as never), kitOn({ forms: true } as never), kitOn(null)]).toEqual([true, false, false]);
    expect(typesFor(false, "text")).toEqual(TYPES.filter((t) => !isKit(t)));
    expect(typesFor(false, "rating")).toContain("rating");
    expect(typesFor(true, "text")).toEqual(TYPES);
  });
  it("says the reason of a refusal in the words of the server", () => {
    expect(readFileSync(new URL("./formsErrors.ts", import.meta.url), "utf-8")).toMatch(/NAMES_THE_CHOICE = .*"show_if_invalid"/);
    expect(formsErrorMessage(new Error("x"))).toBeTruthy();
  });
});

describe("hiddenKeys", () => {
  it.each([
    [{}, ["which", "size"]],
    [{ need: "Help", which: ["Tasks"] }, ["which", "size"]],
    [{ need: "A demo" }, ["size"]],
    [{ need: "A demo", which: ["Mail"] }, ["size"]],
    [{ need: "A demo", which: ["Mail", "Tasks"] }, []],
  ])("%j hides %j", (answers, hidden) => {
    expect([...hiddenKeys(QUESTIONS, answers)]).toEqual(hidden);
  });
  it("hides nothing by a rule that cannot work", () => {
    expect(hiddenKeys([f("a", "text", { show_if: { key: "gone", is: "x" } })], {}).size).toBe(0);
    expect(hiddenKeys([...QUESTIONS].reverse(), { need: "Help" }).size).toBe(0);
  });
  it("sends no answer of a hidden question in a test", () => {
    const values = { need: "Help", which: ["Tasks"], size: "9", stars: "4" };
    expect(bodyOf(QUESTIONS, values, false).fields).toEqual({ need: "Help", stars: "4" });
    expect(bodyOf(QUESTIONS, { ...values, need: "A demo" }, false).fields).toEqual({ ...values, need: "A demo" });
    expect(bodyOf(QUESTIONS, { which: [] }, false).fields).toEqual({});
  });
});

describe("the editor", () => {
  it("offers only an earlier question with choices", () => {
    expect(sourcesFor(QUESTIONS, "size").map((x) => x.key)).toEqual(["need", "which"]);
    expect(sourcesFor(QUESTIONS, "need")).toEqual([]);
    expect(sourcesFor(QUESTIONS, "gone")).toEqual([]);
    expect(ruleOn(QUESTIONS[0])).toEqual({ key: "need", is: "A demo" });
    expect(ruleOn(undefined)).toBeNull();
  });
  it("has no problem with a good form, and saves its rules and choices", () => {
    expect(problems(form())).toEqual([]);
    const out = toInput(form()).fields;
    expect(out.find((x) => x.key === "which")).toEqual({ key: "which", label: "which", type: "multiselect", required: false, maps_to: null, options: ["Tasks", "Mail"], show_if: { key: "need", is: "A demo" } });
    expect(out.find((x) => x.key === "need")).not.toHaveProperty("show_if");
  });
  it("reads the rule of the server in any order of its keys", () => {
    const other = patchField(form(), "size", { show_if: { is: "Tasks", key: "which" } as FormField["show_if"] });
    expect(isDirty(other, form())).toBe(false);
    expect(isDirty(patchField(form(), "size", { show_if: null }), form())).toBe(true);
  });
  it.each<[string, (m: FormModel) => FormModel, string]>([
    ["goes", (m) => removeField(m, "need"), "waits for a question that is gone"],
    ["moves down", (m) => moveField(m, "need", 1), "comes after it"],
    ["has no choices now", (m) => setType(m, "need", "text", lists), "has no choices now"],
    ["offers it no more", (m) => patchField(m, "need", { options: ["Help", "Other"] }), 'the answer "A demo"'],
  ])("holds the save when the other question %s", (_, change, words) => {
    const said = problems(change(form()));
    expect(said).toHaveLength(1);
    expect(said[0]).toContain(words);
  });
  it("never hides the question that picks the pipeline", () => {
    const m = { ...form(), routing: { field_key: "which", rules: [] } };
    expect(ruleProblem(m, m.fields.findIndex((x) => x.key === "which"))).toContain("must always show");
  });
  it("takes a rule along when a word of a choice changes", () => {
    const before = form();
    const typed = patchField(before, "need", { options: ["A demos", "Help"] });
    expect(followRules(before, typed).fields.find((x) => x.key === "which")?.show_if).toEqual({ key: "need", is: "A demos" });
    const gone = patchField(before, "need", { options: ["Help"] });
    expect(followRules(before, gone)).toBe(gone);
  });
  it("counts no question that can hide as the one that the CRM needs", () => {
    const own = structuredClone(TARGETS);
    own[0].fields[0].required = true;
    const key = own[0].fields[0].field_key;
    const need = (show_if: FormField["show_if"]) =>
      requiredIssues({ target: "lead", fields: [f("a", "text", { required: true, maps_to: { target_id: "lead", field_key: key }, show_if })] }, { targets: own });
    expect([need(null).length, need({ key: "x", is: "y" }).length]).toEqual([0, 1]);
  });
  it("keeps the choices between a dropdown list and choose many, and no example text", () => {
    const m = setType(patchField(form(), "need", { placeholder: "x" }), "need", "multiselect", lists);
    const now = m.fields.find((x) => x.key === "need")!;
    expect([now.options, now.placeholder]).toEqual([["A demo", "Help"], undefined]);
    expect(setType(m, "need", "rating", lists).fields.find((x) => x.key === "need")!.options).toBeUndefined();
  });
  it("says the rule in words", () => {
    expect(ruleWords(QUESTIONS[2], QUESTIONS)).toBe('Only if "which" is "Tasks"');
    expect(ruleWords(QUESTIONS[0], QUESTIONS)).toBeNull();
    const was = form();
    const now = patchField(was, "size", { show_if: null });
    expect(JSON.stringify(whatChanges(was, now, lists))).toContain("it always shows");
    expect(JSON.stringify(whatChanges(now, was, lists))).toContain("shows only for the answer");
  });
});

describe("the other readers of a question", () => {
  it("shows the choices of an answer as text in Results", () => {
    expect(answerRows(QUESTIONS, { which: ["Tasks", "Mail"], stars: 4 }).map((r) => r.value)).toEqual(["Tasks, Mail", "4"]);
  });
  it("draws the local preview of each type", () => {
    expect(previewField(QUESTIONS[1])).toMatchObject({ input: "many", options: ["Tasks", "Mail"] });
    expect(previewField(QUESTIONS[3])).toMatchObject({ input: "select", options: ["1", "2", "3", "4", "5"] });
  });
  it("gives a module a field for each", () => {
    const fields = moduleDraftOf({ name: "x", fields: QUESTIONS }).fields;
    expect(fields.map((x) => x.type)).toEqual(["text", "longText", "number", "number"]);
    expect(fields[1].note).toContain("Choose many");
  });
});
