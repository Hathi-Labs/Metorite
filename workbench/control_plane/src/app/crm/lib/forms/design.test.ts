// The look of a form, as the editor holds it (WF-1a and UX-6, tasks 5891 and 5016).
import { describe, expect, it } from "vitest";

import { blankModel, isDirty, modelOf, toInput, validate } from "./editorState";
import { OWNERS, PIPELINES, seedForms, TARGETS } from "./__fixtures__/formsStub";
import { cleanDesign, COLOR_RULE, colorIssue, hasBackground, hasCorners, hasLayouts, layoutOf, layoutPatch, LAYOUTS, lookOf, LOOKS, looksFor } from "./design";
import type { Form, FormDesign, FormsLists } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, owners: OWNERS, targets: TARGETS };
const hex = (n: number) => `#${String(n).repeat(6)}`;

describe("the clean design", () => {
  it("sends only the keys that change the page", () => {
    expect(cleanDesign(undefined)).toEqual({});
    expect(cleanDesign({ headline: "  ", look: "clean", columns: 1, background: "auto", logo: false, color: "" })).toEqual({});
    const full: FormDesign = {
      headline: " Get  a quote ", intro: "x", button: "Ask", look: "bold", columns: 2, corners: "round",
      color: ` ${hex(1)} `, background: "clear", logo: true,
    };
    expect(cleanDesign(full)).toEqual({ ...full, headline: "Get a quote", color: hex(1) });
    // One order, so the order of the edits never makes a form dirty.
    expect(JSON.stringify(cleanDesign({ logo: true, look: "soft" }))).toBe(JSON.stringify(cleanDesign({ look: "soft", logo: true })));
  });
  it("has one choice of layout, and keeps the picture of another look (WF-3e)", () => {
    for (const l of LAYOUTS) expect(layoutOf(cleanDesign(layoutPatch(l.id)))).toBe(l.id);
    expect(cleanDesign({ columns: 2, ...layoutPatch("steps") })).toEqual({ layout: "steps" });
    expect(cleanDesign({ layout: "line", ...layoutPatch("two") })).toEqual({ columns: 2 });
    expect(cleanDesign({ layout: "whole" })).toEqual({});
    expect(cleanDesign({ look: "bold", picture: " x ", picture_alt: " A  b " })).toEqual({ look: "bold", picture: "x", picture_alt: "A b" });
    expect(cleanDesign({ picture_alt: "A" })).toEqual({});
    expect(looksFor({}, false).map((l) => l.id)).not.toContain("picture");
    expect(looksFor({ look: "picture" }, false).map((l) => l.id)).toContain("picture");
    expect([hasLayouts({}, false), hasLayouts({}, true), hasLayouts({ layout: "line" }, false)]).toEqual([false, true, true]);
  });
  it("checks the colour as the server does", () => {
    for (const ok of [hex(1), "", null, undefined]) expect(colorIssue({ color: ok })).toBeNull();
    for (const bad of ["red", "#fff", `${hex(1)};`, "url(x)"]) expect(colorIssue({ color: bad })).toBe(COLOR_RULE);
  });
  it("knows which choice does something", () => {
    expect(lookOf({})).toBe("clean");
    expect(LOOKS.filter((l) => !hasCorners({ look: l.id })).map((l) => l.id)).toEqual(["quiet"]);
    expect(LOOKS.filter((l) => !hasBackground({ look: l.id })).map((l) => l.id)).toEqual(["night"]);
  });
});

describe("the design in the editor", () => {
  it("opens an old form with no design, and it is not dirty", () => {
    const old = { ...seedForms()[0] } as Partial<Form>;
    delete old.design;
    const m = modelOf(old as Form);
    expect(m.design).toEqual({});
    expect(isDirty(m, modelOf(old as Form))).toBe(false);
    expect(isDirty({ ...m, design: { look: "clean", headline: " " } }, m)).toBe(false);
    expect(isDirty({ ...m, design: { look: "bold" } }, m)).toBe(true);
    expect(toInput(m).design).toEqual({});
    expect(blankModel(lists).design).toEqual({});
  });
  it("refuses a colour that is not one, in the Look section", () => {
    const m = { ...blankModel(lists), name: "A", design: { color: "red" } };
    expect(validate(m, lists)).toEqual([{ section: "look", message: COLOR_RULE }]);
    expect(validate({ ...m, design: { color: hex(1) } }, lists)).toEqual([]);
  });
});
