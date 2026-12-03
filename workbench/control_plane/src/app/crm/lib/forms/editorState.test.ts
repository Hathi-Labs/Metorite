import { describe, expect, it } from "vitest";

import {
  addDomain,
  addField,
  blankModel,
  commonField,
  dealTarget,
  isDirty,
  isHttpsUrl,
  mappableFor,
  modelOf,
  moveField,
  newField,
  nextFieldId,
  optionsOfText,
  patchField,
  removeField,
  setKind,
  setMapping,
  setTarget,
  targetSentence,
  toDraft,
  validate,
  type FormModel,
} from "./editorState";
import { normaliseDomain } from "./embedBridge";
import { MAPPABLE, OWNERS, PIPELINES } from "./formsMock";
import type { FormField, FormsLists } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, mappable: MAPPABLE };
const msgs = (m: FormModel) => validate(m, lists).map((i) => i.message);

function valid(): FormModel {
  return { ...blankModel(lists), name: "Contact us" };
}

function deal(): FormModel {
  let m = setTarget(valid(), dealTarget(lists));
  m = patchField(m, "f1", { maps_to: { entity: "contact", field: "last_name", custom: false } });
  m = patchField(m, "f2", { maps_to: { entity: "contact", field: "email", custom: false } });
  return m;
}

describe("a new form", () => {
  it("is a Lead with a name and an email, and the first owner", () => {
    const m = blankModel(lists);
    expect(m.target).toEqual({ kind: "lead" });
    expect(m.fields.map((f) => f.label)).toEqual(["Name", "Email"]);
    expect(m.owner_rule).toEqual({ kind: "member", email: OWNERS[0].email });
    expect(m.thank_you).toEqual({ kind: "message", text: "Thank you. We will be in touch." });
    expect(m.show_marketing_box).toBe(false);
    expect(m.status).toBe("draft");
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
    const phone = commonField("phone", { kind: "lead" }, []);
    const m = { ...valid(), fields: [phone] };
    expect(msgs(m)).toEqual([]);
  });
  it("needs the contact name or email on a Deal", () => {
    const m = patchField(patchField(deal(), "f1", { maps_to: null }), "f2", { maps_to: null });
    expect(msgs(m)).toContain("A Deal needs the contact's name or email. Map one field to the Contact's name or email.");
    expect(msgs(deal())).toEqual([]);
  });
  it("refuses a Deal with no pipeline or no stage", () => {
    const noPipe = { ...deal(), target: { kind: "deal" as const, pipeline_id: "", stage_id: "" } };
    expect(msgs(noPipe)).toContain("Pick the pipeline for the new deals.");
    const noStage = { ...deal(), target: { kind: "deal" as const, pipeline_id: "pl-sales", stage_id: "zzz" } };
    expect(msgs(noStage)).toContain("Pick the stage where new deals start.");
  });
  it("refuses two fields on the same CRM field", () => {
    const m = patchField(valid(), "f2", { maps_to: { entity: "lead", field: "last_name", custom: false } });
    expect(msgs(m).some((t) => t.includes("fill the same CRM field"))).toBe(true);
  });
  it("needs a required form field for a CRM field the CRM requires", () => {
    const m = patchField(valid(), "f1", { required: false });
    expect(msgs(m)).toContain('The CRM needs Lead last name. Make "Name" required.');
  });
  it("refuses a kind that does not fit the mapping", () => {
    const m = patchField(valid(), "f2", { kind: "number" });
    expect(msgs(m).some((t) => t.includes("cannot fill"))).toBe(true);
  });
  it("refuses a mapping that the target cannot write", () => {
    const m = patchField(valid(), "f2", { maps_to: { entity: "deal", field: "name", custom: false } });
    expect(msgs(m).some((t) => t.includes("cannot fill a Deal field"))).toBe(true);
  });
  it("needs an option on a choice list", () => {
    const m = addField(valid(), { ...newField(valid().fields), label: "Size", kind: "select", options: [] });
    expect(msgs(m)).toContain('"Size" needs at least one option.');
  });
  it("needs an owner, and two or more for a round robin", () => {
    expect(msgs({ ...valid(), owner_rule: { kind: "member", email: "" } })).toContain("Pick the member who owns new submissions.");
    expect(msgs({ ...valid(), owner_rule: { kind: "round_robin", emails: ["asha@example.com"] } })).toContain(
      "Taking turns needs at least two members. Pick two or more.",
    );
    expect(msgs({ ...valid(), owner_rule: { kind: "round_robin", emails: OWNERS.slice(0, 2).map((o) => o.email) } })).toEqual([]);
  });
  it("checks each allowed website", () => {
    expect(msgs({ ...valid(), allowed_domains: ["not a domain"] })).toContain('"not a domain" is not a website name.');
    expect(msgs({ ...valid(), allowed_domains: ["example.com", "*.example.org"] })).toEqual([]);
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
  const three = () => addField(valid(), { ...newField(valid().fields), id: "f3", label: "Phone" });
  it("moves a field up and down, and stays put at the edges", () => {
    const m = three();
    expect(moveField(m, "f3", -1).fields.map((f) => f.id)).toEqual(["f1", "f3", "f2"]);
    expect(moveField(m, "f1", 1).fields.map((f) => f.id)).toEqual(["f2", "f1", "f3"]);
    expect(moveField(m, "f1", -1)).toBe(m);
    expect(moveField(m, "f3", 1)).toBe(m);
    expect(moveField(m, "nope", 1)).toBe(m);
  });
  it("adds a field with the next free id", () => {
    expect(nextFieldId([])).toBe("f1");
    expect(nextFieldId(valid().fields)).toBe("f3");
    expect(nextFieldId([{ id: "x" } as FormField, { id: "f9" } as FormField])).toBe("f10");
  });
  it("removes a field", () => {
    expect(removeField(valid(), "f1").fields.map((f) => f.id)).toEqual(["f2"]);
  });
  it("keeps a mapping when the new kind fits and clears it when not", () => {
    const keep = setKind(valid(), "f2", "text", lists);
    expect(keep.fields[1].maps_to).toEqual({ entity: "lead", field: "email", custom: false });
    const clear = setKind(valid(), "f2", "checkbox", lists);
    expect(clear.fields[1].maps_to).toBeNull();
  });
  it("gives a choice list a first option, and drops options when the kind leaves", () => {
    const sel = setKind(valid(), "f1", "select", lists);
    expect(sel.fields[0].options).toEqual(["Option 1"]);
    expect(setKind(sel, "f1", "text", lists).fields[0].options).toBeUndefined();
  });
  it("lists the CRM fields that fit a kind, for the target", () => {
    const text = mappableFor(lists, "text", { kind: "lead" }).map((m) => m.target.field);
    expect(text).toContain("last_name");
    expect(text).not.toContain("email".concat("_x"));
    const date = mappableFor(lists, "date", { kind: "lead" });
    expect(date).toEqual([]);
    const dealDate = mappableFor(lists, "date", dealTarget(lists)).map((m) => `${m.target.entity}.${m.target.field}`);
    expect(dealDate).toEqual(["deal.close_date"]);
    const entities = new Set(mappableFor(lists, "text", { kind: "lead" }).map((m) => m.target.entity));
    expect([...entities]).toEqual(["lead"]);
  });
  it("clears a mapping that the new target cannot write", () => {
    const m = setTarget(valid(), dealTarget(lists));
    expect(m.fields.every((f) => f.maps_to === null)).toBe(true);
    expect(setTarget(deal(), { kind: "lead" }).fields.every((f) => f.maps_to === null)).toBe(true);
  });
  it("maps a field", () => {
    const t = { entity: "lead" as const, field: "company", custom: false };
    expect(setMapping(valid(), "f1", t).fields[0].maps_to).toEqual(t);
  });
  it("preselects the first stage of a pipeline", () => {
    expect(dealTarget(lists)).toEqual({ kind: "deal", pipeline_id: "pl-sales", stage_id: "st-new" });
    expect(dealTarget(lists, "pl-ent")).toEqual({ kind: "deal", pipeline_id: "pl-ent", stage_id: "en-intro" });
  });
  it("splits options by line", () => {
    expect(optionsOfText(" a \n\n b\r\nc ")).toEqual(["a", "b", "c"]);
  });
  it("adds a website after it is cleaned and checked", () => {
    const ok = addDomain(valid(), " HTTPS://Example.com/page ", normaliseDomain);
    expect(ok.model.allowed_domains).toEqual(["example.com"]);
    expect(ok.error).toBeNull();
    const bad = addDomain(valid(), "no way", normaliseDomain);
    expect(bad.model.allowed_domains).toEqual([]);
    expect(bad.error).toContain("is not a website name");
    expect(addDomain(ok.model, "example.com", normaliseDomain).model.allowed_domains).toEqual(["example.com"]);
  });
  it("says what happens to a submission", () => {
    expect(targetSentence({ target: { kind: "lead" } }, lists)).toBe("Each submission becomes a Lead.");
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
  it("makes a draft with trimmed text and options on a choice list only", () => {
    let m = valid();
    m = addField(m, { id: "f3", label: " Size ", kind: "select", required: false, maps_to: null, options: [" S ", "", "M"], placeholder: "x" });
    const d = toDraft({ ...m, name: "  Contact us  " });
    expect(d.name).toBe("Contact us");
    const f = d.fields[2];
    expect(f.label).toBe("Size");
    expect(f.options).toEqual(["S", "M"]);
    expect(d.fields[0].options).toBeUndefined();
    expect(d.fields[0].placeholder).toBeUndefined();
  });
  it("round trips a form through the model", () => {
    const m = valid();
    const form = { ...m, id: "x", token: "t".repeat(12), submissions_total: 0, updated_at: "2026-01-01T00:00:00Z" };
    expect(modelOf(form)).toEqual(m);
  });
});
