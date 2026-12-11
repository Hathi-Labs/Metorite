import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LEAD_PIPELINES, OWNERS, PIPELINES, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import type { FormField, FormsLists } from "../../lib/forms/types";
import FieldRow, { GONE_RULE } from "./FieldRow";
import { QuestionList } from "./PartSettings";

const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const noop = () => {};
const need: FormField = { key: "f1", label: "What do you need?", type: "select", required: false, options: ["A demo", "Help"], maps_to: null };
const draw = (field: Partial<FormField>, over: object = {}) =>
  renderToStaticMarkup(
    createElement(FieldRow, {
      field: { key: "f2", label: "Which parts?", type: "text", required: false, maps_to: null, ...field },
      index: 1, count: 2, target: "lead", lists, issues: [], onPatch: noop, onType: noop, onMap: noop, onMove: noop, onRemove: noop, ...over,
    }),
  );
const on = { kit: true, sources: [need] };

describe("a question of the kit", () => {
  it("draws nothing new while the flag is off", () => {
    expect(draw({})).toBe(draw({}, { sources: [need] }));
    expect(draw({})).not.toContain("Show this question");
  });
  it("offers the rule, and then the answer", () => {
    const always = draw({}, on);
    expect(always).toContain("Show this question");
    expect(always).toContain(">Always<");
    expect(always).not.toContain("When the answer is");
    const rule = draw({ show_if: { key: "f1", is: "Help" } }, on);
    expect(rule).toContain("Only for an answer to &quot;What do you need?&quot;");
    expect(rule).toContain("When the answer is");
    expect(rule).toContain(">Help<");
  });
  it("offers no rule when nothing comes before, and keeps a broken one in reach", () => {
    expect(draw({}, { kit: true, sources: [] })).not.toContain("Show this question");
    const broken = draw({ show_if: { key: "gone", is: "x" } });
    expect(broken).toContain("Show this question");
    expect(broken).toContain(GONE_RULE);
  });
  it("asks for the choices of choose many, and for no example text", () => {
    const many = draw({ type: "multiselect", options: ["A"] }, on);
    expect(many).toContain("Options (one on each line)");
    expect(many).not.toContain("Placeholder");
    expect(draw({ type: "rating" }, on)).not.toMatch(/Options \(|Placeholder/);
  });
  it("says in the list when a question shows", () => {
    const out = renderToStaticMarkup(createElement(QuestionList, {
      fields: [need, { ...need, key: "f2", label: "B", type: "rating", show_if: { key: "f1", is: "Help" } }],
      issuesOf: () => [], onPick: noop, onMove: noop, onRemove: noop,
    }));
    expect(out).toContain("Only if &quot;What do you need?&quot; is &quot;Help&quot;");
    expect(out.match(/Only if/g)).toHaveLength(1);
    expect(out).toContain("Rating (1 to 5)");
  });
  it("takes the flag from the mode to each question", () => {
    const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf-8");
    expect(read("../../page.tsx")).toContain("kit={formsKit}");
    expect(read("./FormsSection.tsx")).toContain("kit={kit}");
    const editor = read("./FormEditor.tsx");
    expect(editor).toContain("kit={kit}");
    expect(editor).toContain("followRules(m, followChoices(m, next))");
  });
});
