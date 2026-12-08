import { describe, expect, it } from "vitest";

import { previewModel, SUBMIT_WORD } from "./previewModel";
import type { FormField, FormFieldType } from "./types";

const field = (type: FormFieldType, extra: Partial<FormField> = {}): FormField => ({
  key: type,
  label: `L ${type}`,
  type,
  required: false,
  maps_to: null,
  ...extra,
});

const form = (fields: FormField[], extra = {}) => ({
  name: "Contact",
  fields,
  show_marketing_box: false,
  thank_you: { kind: "message" as const, text: "Thanks" },
  ...extra,
});

describe("the preview model", () => {
  it("maps each type to an input", () => {
    const types: FormFieldType[] = ["text", "email", "phone", "textarea", "select", "checkbox", "number", "date"];
    const m = previewModel(form(types.map((t) => field(t))));
    expect(m.fields.map((f) => f.input)).toEqual(["text", "email", "tel", "textarea", "select", "checkbox", "number", "date"]);
  });
  it("carries the label, the star, the placeholder and the options", () => {
    const m = previewModel(
      form([
        field("text", { required: true, placeholder: "Jane" }),
        field("select", { options: [" a ", "", "b"], placeholder: "Pick" }),
        field("checkbox", { placeholder: "ignored" }),
      ]),
    );
    expect(m.fields[0]).toMatchObject({ label: "L text", required: true, placeholder: "Jane" });
    expect(m.fields[1].options).toEqual(["a", "b"]);
    expect(m.fields[2].placeholder).toBe("");
  });
  it("names an empty label and an empty form", () => {
    const m = previewModel(form([field("text", { label: " " })], { name: "  " }));
    expect(m.fields[0].label).toBe("Untitled field");
    expect(m.title).toBe("Untitled form");
  });
  it("shows the marketing box only when it is on, and says Send", () => {
    expect(previewModel(form([])).marketing).toBeNull();
    expect(previewModel(form([], { show_marketing_box: true })).marketing).toBeNull();
    expect(previewModel(form([field("email")], { show_marketing_box: true })).marketing).not.toBeNull();
    expect(previewModel(form([field("email")], { show_marketing_box: false })).marketing).toBeNull();
    expect(previewModel(form([])).submit).toBe(SUBMIT_WORD);
    expect(previewModel(form([])).notice).toContain("privacy notice");
  });
  it("keeps the thank-you as it is", () => {
    const url = { kind: "redirect" as const, url: "https://example.com/t" };
    expect(previewModel(form([], { thank_you: url })).thanks).toEqual(url);
  });
});
