// A new module from a web form (CRM-M10 WF-2d, task 5897): the rules and the calls.
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_STAGES, FIELD_TYPE_WORDS, MODULE_STAYS, moduleBody, moduleProblem } from "../ownModules";
import { createFormsStub, LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS, type StubOptions } from "./__fixtures__/formsStub";
import { blankModel, modelOf, placesOf, targetSentence, validate, type FormModel } from "./editorState";
import { getFormsApi } from "./formsApi";
import {
  BOX_NOTE,
  DROPDOWN_NOTE,
  fieldNotes,
  formInUse,
  formModuleIn,
  makeModuleOf,
  moduleDraftOf,
  moduleIssues,
  moduleMoveWords,
  nameQuestion,
  PERSON_NOTE,
  proposedFields,
  proposedName,
  withTarget,
  type ProposedField,
  type Question,
} from "./moduleFromForm";
import { whoOf } from "./resultsModel";
import type { Form, FormField, FormFieldType, FormIn, FormsLists } from "./types";

const root = "../../../../../../../";
const read = (path: string) => readFileSync(new URL(`${root}${path}`, import.meta.url), "utf-8");
const CASES = JSON.parse(read("tests/fixtures/form_module_plan.json")) as {
  plans: { case: string; questions: Question[]; name: string | null; fields: ProposedField[] }[];
  names: [string, string][];
};

const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const q = (key: string, label: string, type: FormFieldType, required = false): FormField => ({ key, label, type, required, maps_to: null });
const SIGN_UP: FormField[] = [q("f1", "Name", "text", true), q("f2", "Email", "email", true), q("f3", "Session", "select")];
const model = (over: Partial<FormModel> = {}): FormModel => ({ ...blankModel(lists), name: "Event sign-up", fields: SIGN_UP.map((f) => ({ ...f, options: f.type === "select" ? ["A"] : undefined })), ...over });
const live = () => seedForms().find((f) => f.status === "live")!;

describe("the proposal, as the server makes it", () => {
  it.each(CASES.plans.map((c) => [c.case, c] as const))("%s", (_name, c) => {
    expect(nameQuestion(c.questions)).toBe(c.name);
    expect(proposedFields(c.questions)).toEqual(c.fields);
  });
  it.each(CASES.names)("names the module of the form %j", (form, name) => {
    expect(proposedName(form)).toBe(name);
  });
  it("says what stays with the same words as the card of the chat", () => {
    expect(read("apps/agents/agent-crm/agents.py")).toContain(`MODULE_STAYS = "${MODULE_STAYS}"`);
  });
});

describe("what the dialog opens with", () => {
  it("is the name of the form, the first stages of the CRM, and one field for each question", () => {
    const draft = moduleDraftOf(model());
    expect(draft).toMatchObject({ name: "Event sign-up", stages: [...DEFAULT_STAGES] });
    expect(draft.fields.map((f) => [f.question, f.label, FIELD_TYPE_WORDS[f.type], f.note])).toEqual([
      ["f2", "Email", "Email", undefined],
      ["f3", "Session", "Text", DROPDOWN_NOTE],
    ]);
    expect(new Set(draft.fields.map((f) => f.key)).size).toBe(2);
    expect(moduleProblem(draft)).toBeNull();
  });
  it("says so when a form has more questions than a module has room for", () => {
    const many = model({ fields: Array.from({ length: 60 }, (_, n) => q(`f${n}`, `Question ${n}`, "text")) });
    expect(moduleProblem(moduleDraftOf(many))).toEqual({ where: "fields", message: "A module takes at most 54 fields of your own." });
  });
  it("says only what this form has", () => {
    expect(fieldNotes(model())).toEqual(['"Name" gives each record its name.', PERSON_NOTE, BOX_NOTE]);
    expect(fieldNotes(model({ show_marketing_box: false }))).not.toContain(BOX_NOTE);
    expect(fieldNotes(model({ fields: [q("a", "Colour", "text")] }))).toEqual([]);
  });
  it("sends each question that stays, with its new name, and never a type", () => {
    const draft = moduleDraftOf(model());
    const [email] = draft.fields;
    const body = moduleBody({ ...draft, name: " Guests ", fields: [{ ...email, label: "Mail " }] });
    expect(formModuleIn(body, 4, null)).toEqual({
      version: 4, name: "Guests", stages: [...DEFAULT_STAGES], fields: [{ question: "f2", label: "Mail" }],
    });
    expect(formModuleIn(body, 4, { daily_cap: 7 }).changes).toEqual({ daily_cap: 7 });
  });
});

describe("what a form fixes first", () => {
  it("forgets the rules of the old place, and keeps the ones of the form", () => {
    // A lead form with no name and no email is not one that the editor saves. A module takes it.
    const poll = model({ fields: [q("a", "Colour", "text")] });
    expect(validate(poll, lists).map((i) => i.message).join()).toContain("A Lead needs a name");
    expect(moduleIssues(poll, lists, false)).toEqual([]);
    expect(moduleIssues(model({ fields: [] }), lists, true).map((i) => i.message)).toEqual(["Add at least one field."]);
    expect(moduleIssues(model({ fields: [q("a", " ", "text")] }), lists, true)).toHaveLength(1);
  });
  it("lets a form that nobody saved take the name of the module", () => {
    expect(moduleIssues(model({ name: " " }), lists, true)).toEqual([]);
    expect(moduleIssues(model({ name: " " }), lists, false).map((i) => i.section)).toEqual(["name"]);
  });
});

describe("a form in use", () => {
  it("is a live or paused form, or a draft with answers", () => {
    expect(formInUse(null)).toBe(false);
    expect(formInUse({ status: "draft", submissions_total: 0 })).toBe(false);
    expect(formInUse({ status: "draft", submissions_total: 2 })).toBe(true);
    expect(formInUse({ status: "paused", submissions_total: 0 })).toBe(true);
    expect(formInUse({ status: "closed", submissions_total: 9 })).toBe(false);
  });
  it("says where new answers go in the words of each other move", () => {
    expect(moduleMoveWords(modelOf(live()), lists, "Guests", 3)).toBe("New answers go to Guests. The 3 answers you have stay where they are.");
    expect(moduleMoveWords(modelOf(live()), lists, "", 0)).toContain("New answers go to the new module.");
  });
});

// ── The calls, on the contract stub ─────────────────────────────────────────

function setup(options: StubOptions = {}) {
  const stub = createFormsStub(options);
  vi.stubGlobal("fetch", stub.fetch);
  return { stub, api: getFormsApi() };
}
afterEach(() => vi.unstubAllGlobals());
const writes = (stub: ReturnType<typeof createFormsStub>) => stub.calls.filter((c) => c.method !== "GET").map((c) => `${c.method} ${c.path.replace("/api/crm", "")}`);

describe("Make module", () => {
  it("saves a form that nobody saved, and makes the module, in one click", async () => {
    const { stub, api } = setup();
    const saved: Form[] = [];
    const ask = { form: null, model: model({ name: " " }), dirty: true };
    const made = await makeModuleOf(api, ask, moduleBody({ ...moduleDraftOf(ask.model), name: "Event sign-up" }), (f) => saved.push(f));
    expect(writes(stub)).toEqual(["POST /forms", "POST /forms/form-new-1/module"]);
    expect(saved.map((f) => [f.id, f.status, f.name])).toEqual([["form-new-1", "draft", "Event sign-up"]]);
    expect(made.form.target).toBe(made.target.target_id);
    const sent = stub.calls.at(-1)!.body as Record<string, unknown>;
    expect(sent).toMatchObject({ version: 1, fields: [{ question: "f2", label: "Email" }, { question: "f3", label: "Session" }] });
    expect(sent).not.toHaveProperty("changes");
  });
  it("the first draft keeps each mapping and the routing, so a refusal and Cancel lose nothing", async () => {
    const { stub, api } = setup();
    const maps = { target_id: "lead", field_key: "email" };
    const routing = { field_key: "f3", rules: [{ choice: "Printer", pipeline_id: "p1", stage_id: null, owner_rule: null }] };
    const mine = model({
      fields: [
        q("f1", "Email of your manager", "email"),
        { ...q("f2", "Your email", "email"), maps_to: maps },
        q("f3", "Product", "select"),
      ],
      routing,
    });
    const ask = { form: null, model: mine, dirty: true };
    await makeModuleOf(api, ask, moduleBody(moduleDraftOf(mine)), () => undefined);
    const sent = stub.calls.find((c) => c.method === "POST" && c.path.endsWith("/forms"))!.body as FormIn;
    // The server plans the person of each answer from these, so "Your email" wins over the first question.
    expect(sent.fields.map((f) => f.maps_to)).toEqual([null, maps, null]);
    expect(sent.routing).toEqual(routing);
  });
  it("sends the edits of a saved form in the one call, and nothing for a form with none", async () => {
    const { stub, api } = setup();
    const form = await api.get("form-draft");
    const edited = { ...modelOf(form), name: "Renamed" };
    const body = moduleBody(moduleDraftOf(edited));
    const made = await makeModuleOf(api, { form, model: edited, dirty: true }, body, () => undefined);
    expect(writes(stub)).toEqual(["POST /forms/form-draft/module"]);
    expect((stub.calls.at(-1)!.body as { changes?: { name: string } }).changes?.name).toBe("Renamed");
    expect([made.form.name, made.form.version]).toEqual(["Renamed", 2]);
    const again = moduleBody({ ...moduleDraftOf(edited), name: "Second" });
    await makeModuleOf(api, { form: made.form, model: modelOf(made.form), dirty: false }, again, () => undefined);
    expect(stub.calls.at(-1)!.body).not.toHaveProperty("changes");
  });
  it("keeps the saved draft when the module is refused, so a second try makes no second form", async () => {
    const { stub, api } = setup({ modules: [{ target_id: "m_0000000000aa", label: "Event sign-up", fields: [] }] });
    let ask = { form: null as Form | null, model: model(), dirty: true };
    const body = moduleBody(moduleDraftOf(ask.model));
    const onSaved = (form: Form) => { ask = { form, model: ask.model, dirty: false }; };
    await expect(makeModuleOf(api, ask, body, onSaved)).rejects.toMatchObject({
      status: 409, code: "module_name_taken", field: "name", message: "Your CRM has a list with this name. Pick another name.",
    });
    await makeModuleOf(api, ask, { ...body, name: "Guests" }, onSaved);
    expect(writes(stub)).toEqual(["POST /forms", "POST /forms/form-new-1/module", "POST /forms/form-new-1/module"]);
  });
  it("keeps the name of a form with no name of its own with the module, also on a second try", async () => {
    const { stub, api } = setup({ modules: [{ target_id: "m_0000000000aa", label: "Event sign-up", fields: [] }] });
    let ask = { form: null as Form | null, model: model({ name: "" }), dirty: true };
    const body = { ...moduleBody(moduleDraftOf(ask.model)), name: "Event sign-up" };
    const onSaved = (form: Form) => { ask = { form, model: ask.model, dirty: false }; };
    await expect(makeModuleOf(api, ask, body, onSaved)).rejects.toMatchObject({ code: "module_name_taken" });
    const made = await makeModuleOf(api, ask, { ...body, name: "Guests" }, onSaved);
    expect([made.form.name, made.target.label]).toEqual(["Guests", "Guests"]);
    expect((stub.calls.at(-1)!.body as { changes?: unknown }).changes).toEqual({ name: "Guests" });
  });
  it("refuses an old version with its code", async () => {
    const { api } = setup();
    const form = await api.get("form-draft");
    await api.update(form.id, { ...modelOf(form), daily_cap: 9 }, form.version);
    await expect(makeModuleOf(api, { form, model: modelOf(form), dirty: false }, moduleBody(moduleDraftOf(form)), () => undefined)).rejects.toMatchObject({ code: "version_conflict" });
  });
  it("gives the editor a form with no issue, in the lists with the new module", async () => {
    const { api } = setup();
    const made = await makeModuleOf(api, { form: null, model: model(), dirty: true }, moduleBody(moduleDraftOf(model())), () => undefined);
    const after = withTarget(lists, made.target);
    expect(validate(modelOf(made.form), after)).toEqual([]);
    expect(targetSentence(modelOf(made.form), after)).toBe("Each submission becomes a record in Event sign-up. It links to the contact of the person.");
    expect(withTarget(after, made.target).targets).toHaveLength(after.targets.length);
    expect(withTarget(lists, { target_id: "lead", label: "Lead", fields: [] })).toBe(lists);
  });
});

describe("an answer with two places", () => {
  const to = (field_key: string, also?: string) => ({ target_id: "m_0123456789ab", field_key, ...(also ? { also } : {}) });
  const target = { target_id: "m_0123456789ab", label: "Guests", fields: [
    { field_key: "module.email", label: "Email", types: ["email" as const], required: false },
    { field_key: "contact.email", label: "Email", types: ["email" as const], required: false },
  ] };
  it("counts both when two questions fill one field", () => {
    const fields = [{ ...q("a", "Email", "email"), maps_to: to("module.email", "contact.email") }, { ...q("b", "Mail", "email"), maps_to: to("contact.email") }];
    const said = validate(model({ target: target.target_id, fields }), { ...lists, targets: [target] });
    expect(said.map((i) => i.message).join()).toContain("fill the same CRM field");
    expect(placesOf(null)).toEqual([]);
  });
  it("names the person in Results", () => {
    const fields = [{ ...q("a", "First", "text"), maps_to: to("module.first", "contact.first_name") }, { ...q("b", "Last", "text"), maps_to: to("module.last", "contact.last_name") }];
    expect(whoOf(fields, { a: "Asha", b: "Rao" })).toBe("Asha Rao");
  });
});
