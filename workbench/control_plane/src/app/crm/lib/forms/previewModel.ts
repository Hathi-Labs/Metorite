// ── The view model of a form, as the page shows it (CRM-FORMS-UI, task 4934) ─
//
// One pure function from a form to the things a visitor sees. The live preview
// draws it, and the hosted page can draw the same model later, so the two never
// disagree. The preview is inert: it never submits.

import type { FormField, FormFieldType, FormIn, ThankYou } from "./types";

export type PreviewInputType = "text" | "email" | "tel" | "number" | "date" | "textarea" | "select" | "checkbox";

export type PreviewField = {
  key: string;
  label: string;
  /** The label with a star when the field is required: for the screen only. */
  required: boolean;
  type: FormFieldType;
  input: PreviewInputType;
  placeholder: string;
  options: string[];
};

export type PreviewModel = {
  title: string;
  fields: PreviewField[];
  /** The notice under the form. The text comes from the server. */
  notice: string;
  /** The separate, unticked marketing box. Null when the form has none. */
  marketing: { label: string } | null;
  submit: string;
  thanks: ThankYou;
};

export const INPUT_OF_TYPE: Record<FormFieldType, PreviewInputType> = {
  text: "text",
  email: "email",
  phone: "tel",
  textarea: "textarea",
  select: "select",
  checkbox: "checkbox",
  number: "number",
  date: "date",
};

export const PREVIEW_NOTICE = "Your privacy notice shows here. It comes from your organization's settings.";
export const PREVIEW_MARKETING = "Your marketing opt-in text shows here. The box starts unticked.";
export const SUBMIT_WORD = "Send";

export function previewField(f: FormField): PreviewField {
  return {
    key: f.key,
    label: f.label.trim() || "Untitled field",
    required: f.required,
    type: f.type,
    input: INPUT_OF_TYPE[f.type],
    placeholder: f.type === "checkbox" ? "" : (f.placeholder ?? ""),
    options: f.type === "select" ? (f.options ?? []).map((o) => o.trim()).filter(Boolean) : [],
  };
}

export function previewModel(
  form: Pick<FormIn, "name" | "fields" | "show_marketing_box" | "thank_you">,
): PreviewModel {
  return {
    title: form.name.trim() || "Untitled form",
    fields: form.fields.map(previewField),
    notice: PREVIEW_NOTICE,
    marketing: form.show_marketing_box ? { label: PREVIEW_MARKETING } : null,
    submit: SUBMIT_WORD,
    thanks: form.thank_you,
  };
}
