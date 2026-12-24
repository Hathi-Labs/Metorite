import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { commonField, GONE_PLACE, groupedMappable, modelOf, setTarget, targetSentence, toInput, validate, type FormModel } from "../../lib/forms/editorState";
import { targetText } from "../../lib/forms/listModel";
import { recordLink, testWords, whoOf } from "../../lib/forms/resultsModel";
import { moveWords, retarget, startRules } from "../../lib/forms/routing";
import type { Form, FormStatus, FormsLists, FormTargetDef, FormTestResult } from "../../lib/forms/types";
import { parseModuleRecord, parseView } from "../../lib/urlState";
import FormEditor from "./FormEditor";
import { PLACE_LOCKED } from "./LeadPipelinePicker";
import PlacePicker, { CRM_GROUP, MODULES_GROUP, PLACE_LABEL, placeOptions } from "./PlacePicker";

// A module that the company made is a place for the answers of a form (WF-2c, task 5896).

const ID = "m_0123456789ab";
const field = (field_key: string, label: string, types: FormTargetDef["fields"][number]["types"]) => ({ field_key, label, types, required: false });
const MODULE: FormTargetDef = {
  target_id: ID,
  label: "Event sign-up",
  fields: [
    field("module.name", "Name", ["text", "select"]),
    field("module.stage", "Stage", ["select"]),
    field("module.company_size", "Company size", ["number"]),
    field("contact.first_name", "First name", ["text", "select"]),
    field("contact.last_name", "Last name", ["text", "select"]),
    field("contact.email", "Email", ["email"]),
    field("contact.phone", "Phone", ["phone"]),
  ],
};
const dark: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const lists: FormsLists = { ...dark, targets: [...TARGETS, MODULE] };
const of = (status: FormStatus) => seedForms().find((f) => f.status === status)!;
const noop = () => {};
const editor = { tab: "edit" as const, onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onReload: vi.fn(), onRotate: vi.fn(), onBack: noop };
const edit = (form: Form, l: FormsLists) => renderToStaticMarkup(createElement(FormEditor, { ...editor, form, lists: l }));
const pick = (target: string, targets: FormTargetDef[], locked = false) =>
  renderToStaticMarkup(createElement(PlacePicker, { id: "place", target, targets, locked, onPick: noop }));
const toModule = (form: Form): FormModel => {
  const m = setTarget(modelOf(form), ID, lists);
  return retarget(m, lists);
};
const inModule = (form: Form): Form => ({ ...form, ...toInput(toModule(form)), target: ID }) as Form;

describe("the picker", () => {
  it("is the two buttons of before while the company has no module", () => {
    const out = edit(of("live"), dark);
    expect(out).toContain('role="tab"');
    expect(out).not.toContain(PLACE_LABEL);
    expect(pick("lead", TARGETS)).toContain("Lead");
    expect(pick("lead", TARGETS)).not.toContain(MODULES_GROUP);
  });
  it("is one list with Lead, Deal and each module when the company has one", () => {
    expect(placeOptions(lists.targets, "lead").map((o) => [o.value, o.label, o.group])).toEqual([
      ["lead", "Lead", CRM_GROUP],
      ["deal", "Deal", CRM_GROUP],
      [ID, "Event sign-up", MODULES_GROUP],
    ]);
    const out = edit(of("live"), lists);
    expect(out).toContain(PLACE_LABEL);
    expect(out).toContain("w-full @md:w-72");
  });
  it("says so when the module of the form is gone, and still offers the others", () => {
    expect(placeOptions(TARGETS, ID).at(-1)).toMatchObject({ value: ID, label: GONE_PLACE });
    const out = edit(inModule(of("draft")), dark);
    expect(out).toContain(GONE_PLACE);
    expect(validate(toModule(of("draft")), dark)).toContainEqual({
      section: "target", message: "The module that this form sends answers to is gone. Pick another place.",
    });
  });
  it("is off for a closed form", () => {
    expect(pick(ID, lists.targets, true)).toContain(PLACE_LOCKED);
  });
});

describe("a form that feeds a module", () => {
  it("hides the pipelines and Depends on an answer, and says where the answers go", () => {
    const out = edit(inModule(of("draft")), lists);
    expect(out).not.toContain("Depends on an answer");
    expect(out).not.toContain(">Pipeline<");
    expect(out).not.toContain(">Lead pipeline<");
    expect(out).toContain("Each submission becomes a record in Event sign-up.");
    expect(edit(of("draft"), lists)).toContain("Depends on an answer");
  });
  it("drops the rules and the pipelines, and maps each question that it can", () => {
    const list = { key: "f9", label: "Product", type: "select" as const, required: false, options: ["A", "B"], maps_to: null };
    const lead = startRules({ ...modelOf(of("live")), fields: [...of("live").fields, list] }, lists);
    expect(lead.routing).not.toBeNull();
    const size = { key: "q1", label: " company SIZE ", type: "number" as const, required: false, maps_to: null };
    const m = retarget(setTarget({ ...lead, fields: [...lead.fields, size, { ...size, key: "q2" }] }, ID, lists), lists);
    expect(m).toMatchObject({ target: ID, routing: null, lead_pipeline_id: null, deal_pipeline_id: null, deal_stage_id: null });
    expect(m.fields.find((f) => f.type === "email")?.maps_to).toEqual({ target_id: ID, field_key: "contact.email" });
    expect(m.fields[0].maps_to).toEqual({ target_id: ID, field_key: "contact.last_name" });
    expect(m.fields.find((f) => f.key === "q1")?.maps_to).toEqual({ target_id: ID, field_key: "module.company_size" });
    expect(m.fields.find((f) => f.key === "q2")?.maps_to, "one field of the module takes one answer").toBeNull();
    expect(validate(m, lists).filter((i) => i.section === "target" || i.section === "fields")).toEqual([]);
  });
  it("asks for an email or a phone when the form has none, and does not block the save", () => {
    const m = { ...toModule(of("draft")), fields: [] };
    expect(targetSentence(m, lists)).toContain("Ask for an email or a phone");
    expect(targetSentence(toModule(of("live")), lists)).toContain("It links to the contact of the person.");
  });
  it("names the module in each group and each message", () => {
    expect(groupedMappable(lists, "text", ID).map((g) => g.label)).toEqual(["Event sign-up", "Contact"]);
    expect(commonField("company", ID, []).maps_to).toBeNull();
    expect(commonField("email", ID, []).maps_to).toEqual({ target_id: ID, field_key: "contact.email" });
    expect(moveWords(toModule(of("draft")), lists, 3)).toBe("New answers go to Event sign-up. The 3 answers you have stay where they are.");
    expect(targetText({ target: ID }, lists.targets)).toBe("Event sign-up");
    expect(targetText({ target: ID }, TARGETS)).toBe(GONE_PLACE);
  });
  it("goes back to a Lead with the pipelines of a Lead", () => {
    const back = retarget(setTarget(toModule(of("draft")), "lead", lists), lists);
    expect(back.target).toBe("lead");
    expect(back.fields.every((f) => f.maps_to === null)).toBe(true);
  });
});

describe("the Results tab", () => {
  it("links to the record of the module, as the page reads it", () => {
    const link = recordLink({ kind: ID, id: "8b1f" })!;
    expect(link).toEqual({ href: `/crm?tab=module&module=${ID}&mrec=${ID}:8b1f`, label: "Open record" });
    const view = parseView(new URL(link.href, "https://app.test").searchParams);
    expect(view).toMatchObject({ tab: "module", module: ID, moduleRecord: { module: ID, id: "8b1f" } });
    expect(parseModuleRecord(`${ID}:8b1f`)).toEqual({ module: ID, id: "8b1f" });
    expect(recordLink({ kind: "other", id: "1" })).toBeNull();
  });
  it("reads the name of the record when the form names no person", () => {
    const fields = [{ key: "a", label: "Event", type: "text" as const, required: false, maps_to: { target_id: ID, field_key: "module.name" } }];
    expect(whoOf(fields, { a: "Expo" })).toBe("Expo");
  });
});

describe("Send a test", () => {
  const result = (over: Partial<FormTestResult>): FormTestResult => ({
    outcome: "created", record_kind: ID, record: { values: { name: "Asha Rao" }, owner_email: null },
    place: { pipeline: "Event sign-up", stage: "New", choice: null, other: false, gone: false },
    task_to: null, consent: [], mail: null, mail_on: false, door: "open", ...over,
  });
  const form = { target: ID, deal_pipeline_id: null, deal_stage_id: null, lead_pipeline_id: null };
  const words = (over: Partial<FormTestResult>, l: FormsLists = lists) => testWords(result(over), form, l)[0];

  it("says what the answer makes in the module", () => {
    expect(words({})).toBe("It would make a record in Event sign-up, at New, for Asha Rao.");
    expect(words({ outcome: "linked" })).toBe("It would make a record in Event sign-up, at New, for Asha Rao. The person is already in your CRM.");
    expect(words({ outcome: "needs_fix" })).toContain("It would make a record in Event sign-up, at New, for Asha Rao, with only part of the answers.");
  });
  it("says what happens when the module is gone", () => {
    const lost = { outcome: "needs_fix", record_kind: "contact", record: null, place: null };
    const gone = words(lost, dark);
    expect(gone).toContain("is gone, so it would make no record");
    expect(gone).toContain("The person would be a contact.");
    expect(words({ ...lost, record_kind: null }, dark)).not.toContain("contact");
    // The module is there, so the CRM has no room (P2-2 of the WF-2c review).
    expect(words(lost)).toContain("The CRM has no room for one more record, so it would make no record.");
    expect(words(lost)).not.toContain("gone");
  });
});

describe("the place of the answers on the four steps (WF-3a, task 6089)", () => {
  it("is on Answers with the flag on, and on Edit with the flag off", () => {
    const draft = of("draft");
    const on = (tab: "edit" | "answers") => renderToStaticMarkup(createElement(FormEditor, { ...editor, form: draft, lists, studio: true, tab }));
    expect(on("answers")).toContain("Where do submissions go?");
    expect(on("edit")).not.toContain("Where do submissions go?");
    expect(edit(draft, lists)).toContain("Where do submissions go?");
  });
});
