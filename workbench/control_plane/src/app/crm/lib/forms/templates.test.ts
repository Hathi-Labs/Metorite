import { describe, expect, it, vi } from "vitest";

import { OWNERS, PIPELINES, seedForms, TARGETS } from "./__fixtures__/formsStub";
import { blankModel, NAME_MAX, toInput, validate } from "./editorState";
import { COPY_SUFFIX, copyInput, SENTENCE_MAX, SENTENCE_PREFIX, sendSentence, sentenceAsk, TEMPLATES, templateModel } from "./templates";
import type { FormsLists } from "./types";

// WF-3a (task 6089): six templates, a copy and a sentence. None of them calls a model.

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS };
const ME = "asha@example.com";

describe("the six templates", () => {
  it("are the six that the slice names, in order", () => {
    expect(TEMPLATES.map((t) => t.id)).toEqual(["contact", "quote", "event", "brochure", "service", "dealer"]);
  });
  it.each(TEMPLATES.map((t) => t.id))("%s saves with no problem and is ready to publish", (id) => {
    const model = templateModel(id, lists, ME);
    expect(validate(model, lists)).toEqual([]);
    expect(model.name.length).toBeGreaterThan(0);
    expect(model.name.length).toBeLessThanOrEqual(NAME_MAX);
    // Publish needs a privacy contact. The template carries the address of the member.
    expect(toInput(model).privacy_contact).toBe(ME);
    expect(model.target).toBe("lead");
    expect(model.owner_rule).toEqual({ kind: "member", email: OWNERS[0].email });
    const keys = model.fields.map((f) => f.key);
    expect(new Set(keys).size).toBe(keys.length);
  });
  it("hold at least one question that names a person, so a Lead has an identity", () => {
    for (const t of TEMPLATES) {
      const model = templateModel(t.id, lists, ME);
      expect(model.fields.some((f) => f.maps_to && ["last_name", "email", "phone"].includes(f.maps_to.field_key))).toBe(true);
    }
  });
  it("save to one CRM field each, so no two questions share a place", () => {
    for (const t of TEMPLATES) {
      const places = templateModel(t.id, lists, ME).fields.flatMap((f) => (f.maps_to ? [f.maps_to.field_key] : []));
      expect(new Set(places).size).toBe(places.length);
    }
  });
  it("are different forms, not one form with six names", () => {
    const shapes = TEMPLATES.map((t) => JSON.stringify(templateModel(t.id, lists, ME).fields.map((f) => [f.label, f.type, f.required])));
    expect(new Set(shapes).size).toBe(TEMPLATES.length);
  });
  it("need two changes at most: the name stays good, and the owner is the first member", () => {
    const blank = blankModel(lists);
    for (const t of TEMPLATES) {
      const model = templateModel(t.id, lists, ME);
      expect(model.owner_rule).toEqual(blank.owner_rule);
      expect(model.daily_cap).toBe(blank.daily_cap);
    }
  });
  it("leave the privacy contact empty when the member has no address", () => {
    expect(templateModel("contact", lists).privacy_contact).toBeNull();
  });
});

describe("a copy", () => {
  const live = seedForms().find((f) => f.status === "live")!;
  it("adds (copy), keeps the fields and drops the thank-you mail", () => {
    const withMail = { ...live, confirmation_mail: { enabled: true, mailbox_id: "mb", subject: "S", body: "B" } } as unknown as typeof live;
    const input = copyInput(withMail, ME);
    expect(input.name).toBe(`${live.name}${COPY_SUFFIX}`);
    expect(input.fields).toEqual(toInput({ ...blankModel(lists), ...input, daily_cap: input.daily_cap }).fields);
    expect("confirmation_mail" in input).toBe(false);
  });
  it("keeps the name inside the longest name", () => {
    const long = { ...live, name: "x".repeat(NAME_MAX) };
    expect(copyInput(long).name.length).toBeLessThanOrEqual(NAME_MAX);
    expect(copyInput(long).name.endsWith(COPY_SUFFIX)).toBe(true);
  });
  it("takes the address of the member only when the form has none", () => {
    expect(copyInput({ ...live, privacy_contact: null }, ME).privacy_contact).toBe(ME);
    expect(copyInput({ ...live, privacy_contact: "own@example.com" }, ME).privacy_contact).toBe("own@example.com");
  });
});

describe("the sentence", () => {
  it("is the words of the member after one fixed start, on one line", () => {
    expect(sentenceAsk("  A quote   form\nfor printers ")).toBe(`${SENTENCE_PREFIX}A quote form for printers`);
    expect(sentenceAsk("   ")).toBeNull();
    expect(sentenceAsk("x".repeat(SENTENCE_MAX + 50))!.length).toBe(SENTENCE_PREFIX.length + SENTENCE_MAX);
  });
  it("makes one call of openAssistant, in a fresh chat, with no typed mark", () => {
    const send = vi.fn();
    expect(sendSentence("A form for a brochure", send)).toBe(true);
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({ text: "Make a web form: A form for a brochure", fresh: true });
    expect(send.mock.calls[0][0]).not.toHaveProperty("typed");
  });
  it("makes no call for an empty sentence", () => {
    const send = vi.fn();
    expect(sendSentence("  ", send)).toBe(false);
    expect(send).not.toHaveBeenCalled();
  });
});

describe("the owner and the last day (review of PR 4393)", () => {
  const live = seedForms().find((f) => f.status === "live")!;
  it("gives the answers to the member when the member is in the list, else to the first owner", () => {
    expect(templateModel("quote", lists, "DEV@example.com").owner_rule).toEqual({ kind: "member", email: "dev@example.com" });
    expect(templateModel("quote", lists, "nobody@example.com").owner_rule).toEqual({ kind: "member", email: OWNERS[0].email });
    expect(templateModel("quote", lists, null).owner_rule).toEqual({ kind: "member", email: OWNERS[0].email });
    expect(templateModel("blank" as never, lists, "dev@example.com").owner_rule).toEqual({ kind: "member", email: "dev@example.com" });
  });
  it("gives a copy no last day, so an old day cannot shut the copy at once", () => {
    expect(copyInput({ ...live, closes_at: "2026-11-01T23:59:00+00:00" }, ME).closes_at).toBeNull();
  });
});

describe("the required marks of the templates (review of PR 4393)", () => {
  const marks = (id: (typeof TEMPLATES)[number]["id"]) => templateModel(id, lists, ME).fields.filter((f) => f.required).map((f) => f.label);
  it("marks the city of a dealer, and no other extra question", () => {
    const extras = TEMPLATES.flatMap((t) => t.extra.map((x) => [t.id, x.label]));
    expect(extras).toHaveLength(3);
    expect(extras.filter(([id, label]) => marks(id as never).includes(label))).toEqual([["dealer", "City or region"]]);
  });
  it("marks the phone of a service request and the company of a dealer", () => {
    expect(marks("service")).toContain("Phone");
    expect(marks("dealer")).toContain("Company");
    expect(marks("quote")).not.toContain("Phone");
    expect(marks("event")).not.toContain("Company");
  });
});
