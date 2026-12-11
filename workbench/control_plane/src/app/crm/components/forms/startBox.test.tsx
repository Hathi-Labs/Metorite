import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { rowActions } from "../../lib/forms/listModel";
import { TEMPLATES } from "../../lib/forms/templates";
import type { FormSummary } from "../../lib/forms/types";
import FormsList, { FORMS_EMPTY } from "./FormsList";
import StartBox, { START_HINT, START_OR, START_TITLE } from "./StartBox";

// WF-3a (task 6089): the start box shows only with the flag, and the list is as before without it.

const noop = () => {};
const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const rows: FormSummary[] = seedForms().map((f) => ({
  id: f.id, name: f.name, target: f.target, status: f.status, submissions_7d: 1, updated_at: f.updated_at,
}));
const list = { targets: TARGETS, loading: false, error: null, onRetry: noop, onNew: noop, onAction: noop };
const start = { onSentence: noop, onTemplate: noop, busy: null };

describe("StartBox", () => {
  const out = html(createElement(StartBox, { onSentence: noop, onTemplate: noop, onBlank: noop }));
  it("asks one question, takes a sentence and names the six templates and a blank form", () => {
    expect(out).toContain(START_TITLE);
    expect(out).toContain("Make it");
    expect(out).toContain(START_OR);
    for (const t of TEMPLATES) expect(out).toContain(t.name);
    expect(out).toContain("Blank");
    expect(out).toContain(START_HINT);
  });
  it("is a labelled region, and its box has a label for the keyboard", () => {
    expect(out).toMatch(/<section[^>]*aria-labelledby=/);
    expect(out).toMatch(/<label[^>]*for="[^"]+-words"/);
    expect(out).toContain('aria-label="Start from a template"');
  });
  it("has no colour of its own and no raw control", () => {
    expect(out).not.toMatch(/#[0-9a-f]{3,6}\b|bg-(sky|blue|red|green)-/i);
    expect(out).not.toContain("<sel" + "ect");
  });
  it("waits on the template that a save makes, and stops the others", () => {
    const busy = html(createElement(StartBox, { onSentence: noop, onTemplate: noop, onBlank: noop, busy: "quote" }));
    const of = (name: string) => new RegExp(`<button[^>]*>(?:(?!</button>).)*${name}</button>`).exec(busy)?.[0] ?? "";
    expect(of("Contact us")).toContain("disabled");
    expect(of("Blank")).toContain("disabled");
  });
});

describe("FormsList with and without the start box", () => {
  it("is as before with no flag: no box, no Duplicate, the empty state and Create form", () => {
    const full = html(createElement(FormsList, { ...list, forms: rows }));
    expect(full).not.toContain("data-forms-start");
    expect(rowActions("live").map((a) => a.id)).not.toContain("duplicate");
    const empty = html(createElement(FormsList, { ...list, forms: [] }));
    expect(empty).toContain("Create form");
    expect(empty).not.toContain(START_TITLE);
  });
  it("with the flag shows the box over the rows, and over an empty list it replaces the button", () => {
    expect(html(createElement(FormsList, { ...list, forms: rows, start }))).toContain(START_TITLE);
    const empty = html(createElement(FormsList, { ...list, forms: [], start }));
    expect(empty).toContain(START_TITLE);
    expect(empty).toContain(FORMS_EMPTY);
    expect(empty).not.toContain("Create form");
    expect(empty).toContain("New form");
  });
  it("offers Duplicate to each state of a form, second in its menu", () => {
    for (const status of ["draft", "live", "paused", "closed"] as const) {
      const ids = rowActions(status, true).map((a) => a.id);
      expect(ids[1]).toBe("duplicate");
      expect(rowActions(status, true).filter((a) => a.id !== "duplicate")).toEqual(rowActions(status));
    }
  });
});

describe("StartBox without the chat, and the count (review of PR 4393)", () => {
  const draw = (over: object) => html(createElement(StartBox, { onSentence: noop, onTemplate: noop, onBlank: noop, ...over }));
  it("hides the sentence and Make it when the shell has no chat, and keeps the templates", () => {
    const out = draw({ sentence: false });
    expect(out).not.toContain("Make it");
    expect(out).not.toContain(START_TITLE);
    for (const t of TEMPLATES) expect(out).toContain(t.name);
  });
  it("says the Mira line over a list too", () => {
    expect(draw({ compact: true })).toContain(START_HINT);
  });
});
