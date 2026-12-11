// The "New module" dialog of a web form (CRM-M10 WF-2d, task 5897). The runner has no DOM, so each part is a
// string render or a pure rule. The calls are in `lib/forms/moduleFromForm.test.ts`.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { modelOf } from "../../lib/forms/editorState";
import { BOX_NOTE, DROPDOWN_NOTE, EDITS_NOTE, FROM_FORM_HINT, PERSON_NOTE, type NewModuleAsk } from "../../lib/forms/moduleFromForm";
import type { Form, FormStatus, FormsLists, FormTargetDef } from "../../lib/forms/types";
import { MODULE_STAYS, NO_TAKING_AWAY } from "../../lib/ownModules";
import FieldRow, { ALSO_PERSON } from "./FieldRow";
import FormEditor from "./FormEditor";
import { FormModuleForm, MOVE_NOTE } from "./FormModuleDialog";
import PlacePicker, { MODULES_GROUP, NEW_MODULE, NEW_MODULE_LABEL, PLACE_LABEL, placeOptions } from "./PlacePicker";

const noop = () => {};
const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const of = (status: FormStatus): Form => seedForms().find((f) => f.status === status)!;
const ask = (form: Form | null, over: Partial<NewModuleAsk> = {}): NewModuleAsk => ({ form, model: modelOf(form ?? of("draft")), dirty: false, ...over });
const dialog = (a: NewModuleAsk) =>
  renderToStaticMarkup(createElement(FormModuleForm, { ask: a, lists, saving: false, onClose: noop, onMake: async () => null }))
    .replaceAll("&quot;", '"');
const editor = { tab: "edit" as const, onTab: noop, onSave: vi.fn(), onStatus: vi.fn(), onReload: vi.fn(), onRotate: vi.fn(), onBack: noop };
const edit = (form: Form, onNewModule?: () => void, l = lists) => renderToStaticMarkup(createElement(FormEditor, { ...editor, form, lists: l, onNewModule }));

describe("the list of places", () => {
  it("ends with New module for a member who may make one, and for no one else", () => {
    expect(placeOptions(TARGETS, "lead", true).at(-1)).toEqual({ value: NEW_MODULE, label: NEW_MODULE_LABEL, icon: "Plus", group: MODULES_GROUP });
    expect(placeOptions(TARGETS, "lead").some((o) => o.value === NEW_MODULE)).toBe(false);
    const gone = placeOptions(TARGETS, "m_0123456789ab", true).map((o) => o.value);
    expect(gone.slice(-2), "after the module that is gone").toEqual(["m_0123456789ab", NEW_MODULE]);
  });
  it("is a list for the first module of a company, and the two buttons of before for anyone else", () => {
    expect(edit(of("draft"), noop)).toContain(PLACE_LABEL);
    expect(edit(of("draft"))).not.toContain(PLACE_LABEL);
  });
  it("makes no module of a closed form", () => {
    expect(edit(of("closed"), noop)).not.toContain(PLACE_LABEL);
  });
  it("opens the dialog, and never saves New module as a place", () => {
    const onPick = vi.fn();
    const onNew = vi.fn();
    // The picker gives its one handler to the list, so the handler is the thing to test.
    const tree = PlacePicker({ id: "p", target: "lead", targets: TARGETS, locked: false, onPick, onNew });
    const found: ((v: string) => void)[] = [];
    const walk = (node: unknown): void => {
      if (Array.isArray(node)) return node.forEach(walk);
      const props = (node as { props?: Record<string, unknown> } | null)?.props;
      if (!props) return;
      if (typeof props.onChange === "function") found.push(props.onChange as (v: string) => void);
      walk(props.children);
    };
    walk(tree);
    expect(found).toHaveLength(1);
    found[0](NEW_MODULE);
    expect([onNew.mock.calls.length, onPick.mock.calls.length]).toEqual([1, 0]);
    found[0]("deal");
    expect(onPick).toHaveBeenCalledWith("deal");
  });
});

describe("the dialog", () => {
  it("proposes the name, the stages and one field for each question, in plain words", () => {
    const html = dialog(ask(of("draft")));
    expect(html).toContain('value="Demo request"');
    for (const stage of ["New", "In progress", "Done"]) expect(html).toContain(`>${stage}<`);
    for (const label of ["Contact name", "Company", "Deal name", "Team size"]) expect(html).toContain(`value="${label}"`);
    expect(html).toContain(FROM_FORM_HINT);
    expect(html).toContain(DROPDOWN_NOTE);
    expect(html).toContain('aria-label="Take out Team size"');
    expect(html).not.toContain("Add field");
    expect(html).not.toMatch(/Field \d type/);
  });
  it("has one button, and says what stays before the click", () => {
    const html = dialog(ask(of("draft")));
    expect(html).toContain("Make module");
    expect(html).toContain(MODULE_STAYS);
    expect(html).not.toContain("Create module");
    expect(html).not.toContain(NO_TAKING_AWAY);
    expect(MODULE_STAYS.startsWith("The module")).toBe(true);
  });
  it("says what the name, the email and the marketing box do", () => {
    const html = dialog(ask(of("live")));
    expect(html).toContain('"Your name" gives each record its name.');
    expect(html).toContain(PERSON_NOTE);
    expect(html).toContain(BOX_NOTE);
    expect(html, "the name question makes no field").not.toContain('value="Your name"');
  });
  it("says where new answers go when the form is in use, and nothing for a fresh draft", () => {
    const html = dialog(ask(of("live")));
    expect(html).toContain("New answers go to Website contact form. The 128 answers you have stay where they are.");
    expect(html).toContain(MOVE_NOTE);
    const draft = dialog(ask(of("draft")));
    expect(draft).not.toContain("New answers go to");
    expect(dialog(ask(null))).not.toContain("New answers go to");
  });
  it("says that the edits are saved too, only when there are some", () => {
    expect(dialog(ask(of("draft"), { dirty: true }))).toContain(EDITS_NOTE);
    expect(dialog(ask(of("draft")))).not.toContain(EDITS_NOTE);
    expect(dialog(ask(null, { dirty: true })), "a new form has nothing to save over").not.toContain(EDITS_NOTE);
  });
});

describe("a question that fills a module field and the person", () => {
  const guests: FormTargetDef = { target_id: "m_0123456789ab", label: "Guests", fields: [{ field_key: "module.email", label: "Email", types: ["email"], required: false }] };
  const row = (also?: string) =>
    renderToStaticMarkup(createElement(FieldRow, {
      field: { key: "a", label: "Email", type: "email", required: true, maps_to: { target_id: guests.target_id, field_key: "module.email", ...(also ? { also } : {}) } },
      index: 0, count: 1, target: guests.target_id, lists: { ...lists, targets: [guests] }, issues: [],
      onPatch: noop, onType: noop, onMap: noop, onMove: noop, onRemove: noop,
    }));
  it("says so under Saves to", () => {
    expect(row("contact.email")).toContain(ALSO_PERSON);
    expect(row()).not.toContain(ALSO_PERSON);
  });
});

describe("the wiring", () => {
  const src = (file: string) => readFileSync(new URL(file, import.meta.url), "utf-8");
  it("offers New module to the members of the CRM rail's own rule", () => {
    expect(src("../../page.tsx")).toContain("canMakeModule={canMakeModule}");
    expect(src("./FormsSection.tsx")).toContain("onNewModule={canMakeModule ? setMaking : undefined}");
  });
  it("keeps the version that the dialog saved to its own form", () => {
    // Without the id, the same number on another form would throw that form's edits away.
    expect(src("./FormsSection.tsx")).toContain("madeVersion={madeForm?.id === view.form ? madeForm.version : null}");
  });
  it("draws the dialog beside the editor, so a new form that gets its address keeps it open", () => {
    const section = src("./FormsSection.tsx");
    expect(section.indexOf("<FormModuleDialog")).toBeGreaterThan(section.indexOf("<FormEditor"));
    expect(src("./FormEditor.tsx")).not.toContain("<FormModuleDialog");
  });
  it("closes when another form opens, and keeps the draft that its own flow makes", () => {
    const section = src("./FormsSection.tsx");
    expect(section).toMatch(/setMaking\(\(was\) => \{[^}]*view\.form === \(was\.form \? was\.form\.id : NEW_FORM\) \? was : null/s);
    expect(section).toContain("}, [view.form]);");
  });
});
