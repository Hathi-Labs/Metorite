import { describe, expect, it } from "vitest";

import {
  addField,
  blankModel,
  closesAtOf,
  closesDay,
  commonField,
  dealPlace,
  openStages,
  isDirty,
  isHttpsUrl,
  isSamePick,
  mappableFor,
  modelOf,
  moveField,
  newField,
  nextFieldKey,
  optionsOfText,
  pastCloseIssue,
  requiredIssues,
  patchField,
  PRIVACY_STEP,
  removeField,
  setMapping,
  setTarget,
  setType,
  STEP_OF,
  stepToShow,
  targetSentence,
  toInput,
  validate,
  type FormModel,
} from "./editorState";
import { normaliseOrigin } from "./origins";
import { OWNERS, PIPELINES, seedForms, TARGETS } from "./__fixtures__/formsStub";
import type { FormField, FormsLists } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS };
const msgs = (m: FormModel) => validate(m, lists).map((i) => i.message);
const lead = (field_key: string) => ({ target_id: "lead", field_key });
const dealTo = (field_key: string) => ({ target_id: "deal", field_key });

function valid(): FormModel {
  return { ...blankModel(lists), name: "Contact us" };
}

function deal(): FormModel {
  let m = setTarget(valid(), "deal", lists);
  m = patchField(m, "f1", { maps_to: dealTo("contact.last_name") });
  m = patchField(m, "f2", { maps_to: dealTo("contact.email") });
  return m;
}

describe("a new form", () => {
  it("is a Lead with a name and an email, with the spec defaults", () => {
    const m = blankModel(lists);
    expect(m.target).toBe("lead");
    expect(m.fields.map((f) => [f.key, f.label, f.type])).toEqual([["f1", "Name", "text"], ["f2", "Email", "email"]]);
    expect(m.fields[0].maps_to).toEqual(lead("last_name"));
    expect(m.owner_rule).toEqual({ kind: "member", email: OWNERS[0].email });
    expect(m).toMatchObject({
      show_marketing_box: true,
      daily_cap: 500,
      campaign_id: null,
      closes_at: null,
      privacy_contact: null,
      source_tags: [],
      allowed_origins: [],
    });
  });
  it("passes every rule once it has a name", () => {
    expect(msgs(valid())).toEqual([]);
  });
});

describe("validation", () => {
  it("needs a name of 80 letters at most", () => {
    expect(msgs(blankModel(lists))).toContain("Give the form a name.");
    expect(msgs({ ...valid(), name: "x".repeat(81) })).toContain("The name has 80 letters at most.");
    expect(msgs({ ...valid(), name: "x".repeat(80) })).toEqual([]);
  });
  it("needs at least one field", () => {
    const m = { ...valid(), fields: [] };
    expect(msgs(m)).toContain("Add at least one field.");
  });
  it("needs a label on each field", () => {
    expect(msgs(patchField(valid(), "f1", { label: "  " }))).toContain("Every field needs a label.");
  });
  it("says which mapping a Lead lacks", () => {
    const m = { ...valid(), fields: valid().fields.map((f) => ({ ...f, maps_to: null })) };
    expect(msgs(m)).toContain("A Lead needs a name, an email or a phone. Map one field to the Lead's name, email or phone.");
  });
  it("accepts a Lead with only a phone mapped", () => {
    const phone = commonField("phone", "lead", []);
    const m = { ...valid(), fields: [phone] };
    expect(msgs(m)).toEqual([]);
  });
  it("needs the contact name or email on a Deal", () => {
    const m = patchField(patchField(deal(), "f1", { maps_to: null }), "f2", { maps_to: null });
    expect(msgs(m)).toContain("A Deal needs the contact's name or email. Map one field to the Contact's name or email.");
    expect(msgs(deal())).toEqual([]);
  });
  it("refuses a Deal with no pipeline or no stage", () => {
    const noPipe = { ...deal(), deal_pipeline_id: null };
    expect(msgs(noPipe)).toContain("Pick the pipeline for the new deals.");
    const noStage = { ...deal(), deal_stage_id: "zzz" };
    expect(msgs(noStage)).toContain("Pick the stage where new deals start.");
  });
  it("refuses two fields on the same CRM field", () => {
    const m = patchField(valid(), "f2", { maps_to: lead("last_name") });
    expect(msgs(m).some((t) => t.includes("fill the same CRM field"))).toBe(true);
  });
  it("needs a required form field for a CRM field the CRM requires", () => {
    const m = patchField(deal(), deal().fields[0].key, { label: "Name", required: false, type: "text", maps_to: dealTo("contact.first_name") });
    expect(msgs(m)).toContain('The CRM needs Contact first name. Make "Name" required.');
  });
  it("refuses a kind that does not fit the mapping", () => {
    const m = patchField(valid(), "f2", { type: "number" });
    expect(msgs(m).some((t) => t.includes("cannot fill"))).toBe(true);
  });
  it("refuses a mapping that the target cannot write", () => {
    const m = patchField(valid(), "f2", { maps_to: dealTo("deal.name") });
    expect(msgs(m).some((t) => t.includes("this form cannot fill"))).toBe(true);
  });
  it("needs an option on a choice list", () => {
    const m = addField(valid(), { ...newField(valid().fields), label: "Size", type: "select", options: [] });
    expect(msgs(m)).toContain('"Size" needs at least one option.');
  });
  it("needs an owner, and two or more for a round robin", () => {
    expect(msgs({ ...valid(), owner_rule: { kind: "member", email: "" } })).toContain("Pick the member who owns new submissions.");
    expect(msgs({ ...valid(), owner_rule: { kind: "round_robin", emails: ["asha@example.com"] } })).toContain(
      "Taking turns needs at least two members. Pick two or more.",
    );
    expect(msgs({ ...valid(), owner_rule: { kind: "round_robin", emails: OWNERS.slice(0, 2).map((o) => o.email) } })).toEqual([]);
  });
  it("checks each allowed origin and source tag", () => {
    expect(msgs({ ...valid(), allowed_origins: ["example.com"] })).toContain('"example.com" is not an https website address.');
    expect(msgs({ ...valid(), allowed_origins: ["https://www.example.com"] })).toEqual([]);
    expect(msgs({ ...valid(), source_tags: ["a b"] }).length).toBe(1);
    expect(msgs({ ...valid(), source_tags: ["poster_1"] })).toEqual([]);
    expect(msgs({ ...valid(), privacy_contact: "nope" })).toEqual(["The privacy contact is an email address."]);
  });
  it("makes an https origin from a typed host, and refuses http and a wildcard", () => {
    expect(normaliseOrigin(" WWW.Shop.example ")).toBe("https://www.shop.example");
    expect(normaliseOrigin("https://shop.example/contact?a=1")).toBe("https://shop.example");
    expect(normaliseOrigin("shop.example:8443")).toBe("https://shop.example:8443");
    for (const bad of ["", "com", "http://shop.example", "*.shop.example", "bad domain", "https://a@b.example"]) {
      expect(normaliseOrigin(bad), bad).toBeNull();
    }
  });
  it("checks the thank-you message and the web page", () => {
    expect(msgs({ ...valid(), thank_you: { kind: "message", text: " " } })).toContain("Write the message that the visitor sees.");
    expect(msgs({ ...valid(), thank_you: { kind: "message", text: "x".repeat(301) } })).toContain("The message has 300 letters at most.");
    expect(msgs({ ...valid(), thank_you: { kind: "redirect", url: "http://example.com" } }).length).toBe(1);
    expect(msgs({ ...valid(), thank_you: { kind: "redirect", url: "https://example.com/a b" } }).length).toBe(1);
    expect(msgs({ ...valid(), thank_you: { kind: "redirect", url: "https://example.com/thanks" } })).toEqual([]);
  });
  it("takes a daily cap from 1 to 10000, or none", () => {
    for (const bad of [0, -1, 10001, 1.5]) expect(msgs({ ...valid(), daily_cap: bad }).length).toBe(1);
    for (const good of [null, 1, 10000]) expect(msgs({ ...valid(), daily_cap: good })).toEqual([]);
  });
  it("reads an https address strictly", () => {
    expect(isHttpsUrl("https://a.co")).toBe(true);
    expect(isHttpsUrl("javascript:alert(1)")).toBe(false);
    expect(isHttpsUrl("https://" + "a".repeat(500) + ".com")).toBe(false);
    expect(isHttpsUrl("")).toBe(false);
  });
});

describe("editing", () => {
  const three = () => addField(valid(), { ...newField(valid().fields), key: "f3", label: "Phone" });
  const keys = (m: FormModel) => m.fields.map((f) => f.key);
  it("moves a field up and down, and stays put at the edges", () => {
    const m = three();
    expect(keys(moveField(m, "f3", -1))).toEqual(["f1", "f3", "f2"]);
    expect(keys(moveField(m, "f1", 1))).toEqual(["f2", "f1", "f3"]);
    expect(moveField(m, "f1", -1)).toBe(m);
    expect(moveField(m, "f3", 1)).toBe(m);
    expect(moveField(m, "nope", 1)).toBe(m);
  });
  it("adds a field with the next free key, and removes one", () => {
    expect(nextFieldKey([])).toBe("f1");
    expect(nextFieldKey([{ key: "x" } as FormField, { key: "f9" } as FormField])).toBe("f10");
    expect(keys(removeField(valid(), "f1"))).toEqual(["f2"]);
  });
  it("keeps a mapping when the new type fits and clears it when not", () => {
    expect(setType(valid(), "f1", "select", lists).fields[0].maps_to).toEqual(lead("last_name"));
    expect(setType(valid(), "f2", "text", lists).fields[1].maps_to).toBeNull();
    expect(setType(valid(), "f2", "checkbox", lists).fields[1].maps_to).toBeNull();
  });
  it("gives a choice list a first option, and drops options when the type leaves", () => {
    const sel = setType(valid(), "f1", "select", lists);
    expect(sel.fields[0].options).toEqual(["Option 1"]);
    expect(setType(sel, "f1", "text", lists).fields[0].options).toBeUndefined();
  });
  it("lists the CRM fields that fit a type, for the target", () => {
    expect(mappableFor(lists, "date", "lead")).toEqual([]);
    expect(mappableFor(lists, "number", "deal").map((f) => f.field_key)).toEqual(["deal.amount"]);
    expect(mappableFor(lists, "text", "lead").map((f) => f.field_key)).toContain("last_name");
  });
  it("clears the mappings of the old target, and preselects the first stage", () => {
    const m = setTarget(valid(), "deal", lists);
    expect(m.fields.every((f) => f.maps_to === null)).toBe(true);
    expect(m).toMatchObject({ target: "deal", deal_pipeline_id: "pl-sales", deal_stage_id: "st-new" });
    expect(setTarget(deal(), "lead", lists)).toMatchObject({ deal_pipeline_id: null, deal_stage_id: null });
    expect(dealPlace(lists, "pl-ent")).toEqual({ deal_pipeline_id: "pl-ent", deal_stage_id: "en-intro" });
  });
  it("offers only open stages, so a won or lost stage is never picked (S7)", () => {
    const sales = lists.pipelines.find((p) => p.id === "pl-sales");
    expect(openStages(sales).map((s) => s.id)).toEqual(["st-new", "st-qual"]);
    expect(openStages(undefined)).toEqual([]);
    const wonFirst = { ...sales!, stages: sales!.stages.map((s) => (s.id === "st-won" ? { ...s, position: -1 } : s)) };
    expect(dealPlace({ pipelines: [wonFirst] }, "pl-sales").deal_stage_id).toBe("st-new");
  });
  it("maps a field", () => {
    expect(setMapping(valid(), "f1", lead("organization_name")).fields[0].maps_to).toEqual(lead("organization_name"));
  });
  it("splits options by line", () => {
    expect(optionsOfText(" a \n\n b\r\nc ")).toEqual(["a", "b", "c"]);
  });
  it("says what happens to a submission", () => {
    expect(targetSentence(valid(), lists)).toBe("Each submission becomes a Lead.");
    expect(targetSentence(deal(), lists)).toBe(
      "Each submission finds or makes the contact and the company, then opens a Deal in Sales pipeline, New enquiry.",
    );
  });
});

describe("saving", () => {
  it("is dirty after an edit and clean after the edit goes back", () => {
    const base = valid();
    expect(isDirty(base, base)).toBe(false);
    const edited = patchField(base, "f1", { label: "Full name" });
    expect(isDirty(edited, base)).toBe(true);
    expect(isDirty(patchField(edited, "f1", { label: "Name" }), base)).toBe(false);
  });
  it("ignores white space and an empty placeholder when it compares", () => {
    const base = valid();
    expect(isDirty({ ...base, name: base.name + "  " }, base)).toBe(false);
    expect(isDirty(patchField(base, "f1", { placeholder: "  " }), base)).toBe(false);
  });
  it("sends trimmed text, options on a choice list only and the default cap", () => {
    let m = valid();
    m = addField(m, { key: "f3", label: " Size ", type: "select", required: false, maps_to: null, options: [" S ", "", "M"], placeholder: "x" });
    const d = toInput({ ...m, name: "  Contact us  ", daily_cap: null, privacy_contact: " " });
    expect(d.name).toBe("Contact us");
    expect(d.daily_cap).toBe(500);
    expect(d.privacy_contact).toBeNull();
    expect(d.fields[2].label).toBe("Size");
    expect(d.fields[2].options).toEqual(["S", "M"]);
    expect(d.fields[0].options).toBeUndefined();
    expect(d.fields[0].placeholder).toBeUndefined();
  });
  it("takes only the editable keys of a server form", () => {
    // A server with landing pages on gives the key `landing` (WF-4). With them off it gives none.
    const form = { ...seedForms()[0], landing: null };
    const model = modelOf(form);
    expect(Object.keys(model).sort()).toEqual(Object.keys(valid()).sort());
    expect(Object.keys(modelOf(seedForms()[0]))).not.toContain("landing");
    expect(validate(model, lists)).toEqual([]);
  });
});

describe("the second place of an answer (also)", () => {
  const MODULE = "m_0000000000aa";
  const place: FormsLists = {
    ...lists,
    targets: [...TARGETS, {
      target_id: MODULE,
      label: "Guests",
      fields: [
        { field_key: "module.email", label: "Email", types: ["email", "text"], required: false },
        { field_key: "contact.email", label: "Email", types: ["email"], required: false },
      ],
    }],
  };
  const mapped = (type: "email" | "text"): FormModel => ({
    ...valid(),
    target: MODULE,
    fields: [{
      key: "f1", label: "Email", type, required: false,
      maps_to: { target_id: MODULE, field_key: "module.email", also: "contact.email" },
    }],
  });

  it("shows an issue when the type of the field does not fit the person", () => {
    expect(validate(mapped("email"), place).map((i) => i.message)).toEqual([]);
    expect(validate(mapped("text"), place).map((i) => i.message)).toContain(
      '"Email" is a short text field. It cannot also fill the person\'s email.',
    );
  });

  it("a repeat pick of the same CRM field changes nothing, so also stays", () => {
    const current = { target_id: MODULE, field_key: "module.email", also: "contact.email" };
    expect(isSamePick(current, "module.email")).toBe(true);
    expect(isSamePick(current, "")).toBe(false);
    expect(isSamePick(null, "")).toBe(true);
    expect(isSamePick(current, "module.other")).toBe(false);
  });
});

describe("the four steps (WF-3a, task 6089)", () => {
  const issue = (section: keyof typeof STEP_OF) => ({ section, message: "x" });
  it("puts each section of the editor on one step: Design, Answers or Publish", () => {
    expect(STEP_OF.look).toBe("edit");
    expect(STEP_OF.fields).toBe("edit");
    expect(STEP_OF.target).toBe("answers");
    expect(STEP_OF.owner).toBe("answers");
    expect(STEP_OF.thanks).toBe("answers");
    expect(STEP_OF.mail).toBe("answers");
    expect(STEP_OF.consent).toBe("answers");
    expect(STEP_OF.origins).toBe("embed");
    expect(STEP_OF.tags).toBe("embed");
    expect(STEP_OF.closes).toBe("embed");
    expect(PRIVACY_STEP).toBe("answers");
  });
  it("stays on the step that holds a problem, else opens the step of the first problem", () => {
    expect(stepToShow([issue("owner"), issue("look")], "edit")).toBe("edit");
    expect(stepToShow([issue("owner"), issue("tags")], "edit")).toBe("answers");
    expect(stepToShow([issue("tags")], "answers")).toBe("embed");
    expect(stepToShow([], "answers")).toBe("answers");
  });
  it("takes the last day of the form as a date, and saves the end of that day", () => {
    expect(closesAtOf("2026-12-31")).toBe("2026-12-31T23:59:00Z");
    expect(closesAtOf("")).toBeNull();
    expect(closesAtOf("soon")).toBeNull();
    expect(closesDay("2026-12-31T23:59:00+00:00")).toBe("2026-12-31");
    expect(closesDay(null)).toBe("");
    expect(closesDay("soon")).toBe("");
  });
  it("refuses a closes-on value that is no day, on the Publish step", () => {
    const m = { ...blankModel({ owners: OWNERS }), name: "F" };
    expect(validate({ ...m, closes_at: "soon" }, lists).filter((i) => i.section === "closes")).toHaveLength(1);
    expect(validate({ ...m, closes_at: "2026-12-31T23:59:00Z" }, lists).filter((i) => i.section === "closes")).toHaveLength(0);
  });
});

describe("what a publish needs and a save does not (review of PR 4393)", () => {
  const m = { ...blankModel({ owners: OWNERS }), name: "F" };
  it("refuses a past day that the member picked, and lets an old saved day save", () => {
    const now = new Date("2026-12-11T10:00:00Z");
    expect(pastCloseIssue({ closes_at: "2026-11-01T23:59:00Z" }, { closes_at: null }, now)?.section).toBe("closes");
    expect(pastCloseIssue({ closes_at: "2026-11-01T23:59:00Z" }, { closes_at: "2026-11-01T23:59:00Z" }, now)).toBeNull();
    expect(pastCloseIssue({ closes_at: "2026-12-11T23:59:00Z" }, { closes_at: null }, now)).toBeNull();
    expect(pastCloseIssue({ closes_at: null }, { closes_at: null }, now)).toBeNull();
  });
  it("names a required CRM field that no required question fills", () => {
    const need = (extra: object) => ({ targets: [{ target_id: "lead", label: "Lead", fields: [{ field_key: "custom.budget", label: "Budget", types: ["number"] as never, required: true }, ...(extra as never[])] }] });
    expect(requiredIssues(m, need([]) as never).map((i) => i.section)).toEqual(["fields"]);
    const filled = { ...m, fields: [{ key: "f1", label: "Budget", type: "number" as const, required: true, maps_to: { target_id: "lead", field_key: "custom.budget" } }] };
    expect(requiredIssues(filled, need([]) as never)).toEqual([]);
    expect(requiredIssues({ ...filled, fields: [{ ...filled.fields[0], required: false }] }, need([]) as never)).toHaveLength(1);
  });
});
