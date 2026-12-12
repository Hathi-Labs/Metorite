import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { modelOf, patchField, removeField, type FormModel } from "../../lib/forms/editorState";
import { routingIssues, rulesSentence, startRules } from "../../lib/forms/routing";
import type { Form, FormStatus, FormsLists } from "../../lib/forms/types";
import FormEditor from "./FormEditor";
import { PLACE_LOCKED } from "./LeadPipelinePicker";
import RoutingRules, { ADD_DROPDOWN, NO_DROPDOWN, OWNER_OF_FORM } from "./RoutingRules";

const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const noop = () => {};
const of = (status: FormStatus) => seedForms().find((f) => f.status === status)!;
const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const split = (): FormModel => startRules(modelOf(of("draft")), lists);

const draw = (model: FormModel, over: object = {}) => {
  const given = { lists, locked: false, ...over };
  return html(
    createElement(
      RoutingRules,
      { model, issues: routingIssues(model, given.lists), onStart: noop, onChange: noop, onAddQuestion: noop, ...given },
      "OWN-PLACE",
    ),
  );
};

const editor = { lists, tab: "edit" as const, onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onReload: vi.fn(), onRotate: vi.fn(), onBack: noop };
const edit = (form: Form, over: object = {}) => html(createElement(FormEditor, { ...editor, ...over, form }));

describe("RoutingRules", () => {
  it("shows one place first, with the pickers of the form", () => {
    const out = draw(modelOf(of("draft")));
    expect(out).toContain("One place");
    expect(out).toContain("Depends on an answer");
    expect(out).toContain("OWN-PLACE");
    expect(out).not.toContain("Use the answer to");
    expect(out).not.toContain("Anything else");
  });
  it("shows one row for each choice, with its pipeline, stage and owner, and Anything else", () => {
    const out = draw(split());
    for (const w of ["Use the answer to", "Team size", "&quot;1 to 10&quot;", "&quot;11 to 50&quot;", ">Pipeline<", ">Stage<", ">Owner<", "Sales pipeline", "New enquiry", OWNER_OF_FORM, "Anything else", "OWN-PLACE"]) {
      expect(out).toContain(w);
    }
    expect(out.match(/data-forms-rule="/g)).toHaveLength(2);
    expect(out.indexOf("data-forms-rule-else")).toBeGreaterThan(out.lastIndexOf('data-forms-rule="'));
    expect(out).toContain('Pipeline for &quot;1 to 10&quot;');
  });
  it("shows no stage for a Lead", () => {
    const lead: FormModel = { ...modelOf(of("live")), fields: [...of("live").fields, { key: "f9", label: "Need", type: "select", required: false, options: ["A"], maps_to: null }] };
    const out = draw(startRules(lead, lists));
    expect(out).toContain("Web leads");
    expect(out).not.toContain(">Stage<");
  });
  it("draws a choice with no rule as Anything else", () => {
    const m = split();
    const out = draw({ ...m, routing: { ...m.routing!, rules: m.routing!.rules.slice(0, 1) } });
    expect(out.match(/>Anything else</g)).toHaveLength(2);
    expect(out.match(/>Owner</g)).toHaveLength(1);
  });
  it("says at once which rule has no choice, with one button", () => {
    const out = draw(patchField(split(), "f4", { options: ["1 to 10"] }));
    expect(out).toContain("has no choice &quot;11 to 50&quot; any more.");
    expect(out).toContain("Remove this rule");
    expect(out.match(/role="alert"/g)).toHaveLength(1);
  });
  it("says that the question is gone", () => {
    const out = draw(removeField(split(), "f4"));
    expect(out).toContain("The question that picks the pipeline is gone.");
    expect(out).toContain("Pick a question");
  });
  it("says how to make another pipeline when the company has one", () => {
    const one = { ...lists, pipelines: [PIPELINES[0]] };
    for (const m of [modelOf(of("draft")), split()]) {
      const out = draw(m, { lists: one });
      expect(out).toContain("Your company has one deal pipeline.");
      expect(out).toContain('href="/crm?tab=settings&amp;section=stages"');
    }
    expect(draw(split())).not.toContain("Your company has one");
    expect(draw(modelOf(of("live")), { lists: { ...lists, leadPipelines: [LEAD_PIPELINES[0]] } })).toContain("section=lead-statuses");
  });
  it("is off for a closed form", () => {
    const out = draw(split(), { locked: true });
    expect(out.match(/<button[^>]*disabled=""/g)?.length).toBeGreaterThan(5);
  });
  it("has the words and the button for a form with no dropdown question", () => {
    expect(NO_DROPDOWN).toContain("has none yet");
    expect(ADD_DROPDOWN).toBe("Add a dropdown question");
  });
  it("wraps on a phone, and uses no raw colour", () => {
    const out = draw(split());
    expect(out).toContain("@md:grid-cols-2");
    expect(out).not.toMatch(/(?:bg|text|border)-(?:red|green|blue|amber|gray|slate|zinc)-\d/);
  });
});

describe("where a form sends its answers, in the editor (WF-2a)", () => {
  const locked = (out: string) => out.includes(PLACE_LOCKED);
  it("lets a live, a paused and an answered form move, and not a closed one", () => {
    for (const status of ["live", "paused", "draft"] as const) expect(locked(edit({ ...of(status), submissions_total: 4 })), status).toBe(false);
    expect(locked(edit(of("closed")))).toBe(true);
  });
  it("shows the rules and the sentence under them", () => {
    const form = { ...of("draft"), routing: split().routing };
    const out = edit(form);
    expect(out).toContain("Use the answer to");
    expect(out).toContain(rulesSentence(split(), lists).replaceAll('"', "&quot;"));
    expect(out).not.toContain("opens a Deal in Sales pipeline, New enquiry.");
  });
  it("shows the pickers of the form inside Anything else", () => {
    const out = edit({ ...of("draft"), routing: split().routing });
    const at = out.indexOf("data-forms-rule-else");
    expect(at).toBeGreaterThan(0);
    expect(out.slice(at, at + 4000)).toContain(">Pipeline<");
  });
});

describe("the rules of the answers on the four steps (WF-3a, task 6089)", () => {
  it("show on Answers with the flag on, beside the place, and not on Design", () => {
    const draft = of("draft");
    const on = (tab: "edit" | "answers") => html(createElement(FormEditor, { ...editor, form: draft, studio: true, tab }));
    expect(on("answers")).toContain("Depends on an answer");
    expect(on("edit")).not.toContain("Depends on an answer");
    expect(edit(draft)).toContain("Depends on an answer");
  });
});
