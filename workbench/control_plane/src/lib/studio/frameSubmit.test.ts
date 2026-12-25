/**
 * Task 6604 fence, the decisions of the form submit of a screen frame. The browser proof, with the
 * real sandbox, is `e2e/studio-screen-form.spec.ts`. Mutations are named in the cases.
 */
import { describe, expect, it } from "vitest";

import { type ControlLike, type FormLike, createClickGate, isSubmitControl, submitOfClick, submitOfEnter } from "@/lib/studio/frameSubmit";

const form = (over: Partial<FormLike> & { buttons?: boolean } = {}): FormLike => ({
  noValidate: over.noValidate ?? false,
  querySelector: () => (over.buttons ? {} : null),
  elements: over.elements,
});
/** A button with a type ATTRIBUTE (`attr`), or with none (null). The `type` property of a button with none reads "submit". */
const button = (over: Partial<ControlLike> & { attr?: string | null } = {}): ControlLike => {
  const attr = over.attr === undefined ? "submit" : over.attr;
  return { tagName: "BUTTON", type: attr ?? "submit", form: form(), getAttribute: (n) => (n === "type" ? attr : null), ...over };
};
const input = (over: Partial<ControlLike> = {}): ControlLike => ({ tagName: "INPUT", type: "text", form: form(), ...over });
const enter = { key: "Enter", defaultPrevented: false };

describe("which control submits its form", () => {
  it("a button with type=\"submit\" submits, a button of type button or reset does not", () => {
    expect(isSubmitControl(button())).toBe(true);
    expect(isSubmitControl(button({ attr: " SUBMIT " }))).toBe(true);
    expect(isSubmitControl(button({ attr: "button" }))).toBe(false);
    expect(isSubmitControl(button({ attr: "reset" }))).toBe(false);
  });
  it("a button with NO type attribute does not (review of PR 4860: kit parts draw such buttons in a form)", () => {
    // Mutation: read the type property -> a Tabs segment or a calendar arrow in a form submits it.
    expect(isSubmitControl(button({ attr: null }))).toBe(false);
    expect(submitOfClick(button({ attr: null }), false)).toBeNull();
  });
  it("an input of type submit or image submits, a text input does not", () => {
    expect(isSubmitControl(input({ type: "submit" }))).toBe(true);
    expect(isSubmitControl(input({ type: "image" }))).toBe(true);
    expect(isSubmitControl(input())).toBe(false);
    expect(isSubmitControl({ tagName: "A" })).toBe(false);
    expect(isSubmitControl(null)).toBe(false);
  });
});

describe("a click", () => {
  it("on a submit button of a form sends the submit, after the field check", () => {
    const plan = submitOfClick(button(), false);
    expect(plan?.validate).toBe(true);
  });
  it("leaves alone a click that the screen cancelled itself (mutation: ignore defaultPrevented -> a second save)", () => {
    expect(submitOfClick(button(), true)).toBeNull();
  });
  it("leaves alone a disabled button, a button outside a form, and a plain button", () => {
    expect(submitOfClick(button({ disabled: true }), false)).toBeNull();
    expect(submitOfClick(button({ form: null }), false)).toBeNull();
    expect(submitOfClick(button({ attr: "button" }), false)).toBeNull();
  });
  it("skips the field check for novalidate on the form or formnovalidate on the button", () => {
    expect(submitOfClick(button({ form: form({ noValidate: true }) }), false)?.validate).toBe(false);
    expect(submitOfClick(button({ hasAttribute: (n) => n === "formnovalidate" }), false)?.validate).toBe(false);
  });
});

describe("Enter", () => {
  it("in a one-line field of a form with no submit button sends the submit", () => {
    expect(submitOfEnter(enter, input())).not.toBeNull();
    expect(submitOfEnter(enter, input({ type: "email" }))).not.toBeNull();
  });
  it("does nothing in a form with two or more one-line fields and no button, as the browser (review of PR 4860)", () => {
    // Mutation: drop the field count -> Enter in the name field sends the form with an empty email.
    const two = form({ elements: [input(), input({ type: "email" }), { tagName: "TEXTAREA" }] });
    expect(submitOfEnter(enter, input({ form: two }))).toBeNull();
    const one = form({ elements: [input(), { tagName: "TEXTAREA" }, input({ type: "checkbox" })] });
    expect(submitOfEnter(enter, input({ form: one }))).not.toBeNull();
  });
  it("leaves a form with a submit button to the browser, which clicks the button (mutation: drop the check -> two submits)", () => {
    expect(submitOfEnter(enter, input({ form: form({ buttons: true }) }))).toBeNull();
  });
  it("leaves a button outside the form to the browser, on and off (task 6677; mutation: read querySelector only)", () => {
    const field: ControlLike = { tagName: "INPUT", type: "text" };
    for (const outside of [button(), button({ disabled: true }), button({ attr: null })]) {
      expect(submitOfEnter(enter, input({ form: form({ elements: [field, outside] }) }))).toBeNull();
    }
    // A button that submits nothing does not count.
    const other = form({ elements: [field, button({ attr: "button" }), button({ attr: "reset" })] });
    expect(submitOfEnter(enter, input({ form: other }))).not.toBeNull();
  });
  it("does nothing in a textarea, a checkbox, a composed key, a modified key, or after the screen cancelled it", () => {
    expect(submitOfEnter(enter, { tagName: "TEXTAREA", form: form() })).toBeNull();
    expect(submitOfEnter(enter, input({ type: "checkbox" }))).toBeNull();
    expect(submitOfEnter({ ...enter, isComposing: true }, input())).toBeNull();
    expect(submitOfEnter({ ...enter, keyCode: 229 }, input())).toBeNull();
    expect(submitOfEnter({ ...enter, shiftKey: true }, input())).toBeNull();
    expect(submitOfEnter({ ...enter, defaultPrevented: true }, input())).toBeNull();
    expect(submitOfEnter({ key: "a", defaultPrevented: false }, input())).toBeNull();
    expect(submitOfEnter(enter, input({ form: null }))).toBeNull();
  });
});

describe("task 6671: a control submits only when it was a submit button at the start of the click", () => {
  // Round 5: "Edit quote" (type="button") turned into the Save button (type="submit") while React handled the
  // click, so the shim saved the quote. Mutation: let pressed() answer for a control that start() did not arm -> red.
  it("a button that turns into a submit button during the click does not submit", () => {
    const gate = createClickGate();
    let attr = "button";
    const swapped = button({ attr: null, getAttribute: (n) => (n === "type" ? attr : null) });
    gate.start(swapped);
    attr = "submit"; // the screen's own click listener re-rendered the button as Save
    expect(isSubmitControl(swapped)).toBe(true);
    expect(gate.pressed(swapped)).toBe(false);
  });
  it("a submit button submits once per click, and a second bubble of the same click does not", () => {
    const gate = createClickGate();
    const save = button();
    gate.start(save);
    expect(gate.pressed(save)).toBe(true);
    expect(gate.pressed(save)).toBe(false);
  });
  it("a click that never bubbled leaves no stale arm for the next click (review of PR 4895)", () => {
    // Click 1 on Save is stopped by the screen, so pressed() never runs; Save turns into Edit; click 2 on Edit turns
    // it into Save again. Mutation: drop the delete in start() -> click 2 submits.
    const gate = createClickGate();
    let attr = "submit";
    const el = button({ attr: null, getAttribute: (n) => (n === "type" ? attr : null) });
    gate.start(el);
    attr = "button";
    gate.start(el);
    attr = "submit";
    expect(gate.pressed(el)).toBe(false);
  });
  it("nothing is armed for a click on no control", () => {
    const gate = createClickGate();
    gate.start(null);
    expect(gate.pressed(null)).toBe(false);
  });
});

