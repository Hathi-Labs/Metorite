// ── The view model of a form, as the page shows it (CRM-FORMS-UI, task 4934) ─
//
// One pure function from a form to the things a visitor sees. The editor draws
// it only when the page of the server does not load (`FormPreview.tsx`).

import { takesExample } from "./editorState";
import { choicesOf, hasChoices, RATING_HINT, SCALE } from "./kit";
import type { ConsentWording, FormField, FormFieldType, FormIn, ThankYou } from "./types";

export type PreviewInputType = "text" | "email" | "tel" | "number" | "date" | "textarea" | "select" | "checkbox" | "many";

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
  /** The notice under the form. A stand-in until the server sends its text. */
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
  multiselect: "many",
  rating: "select",
};

export const PREVIEW_NOTICE = "Your privacy notice shows here. It names your company and your privacy contact.";
export const PREVIEW_MARKETING = "Your marketing opt-in text shows here. The box starts unticked.";
export const SUBMIT_WORD = "Send";

export function previewField(f: FormField): PreviewField {
  return {
    key: f.key,
    label: f.label.trim() || "Untitled field",
    required: f.required,
    type: f.type,
    input: INPUT_OF_TYPE[f.type],
    placeholder: takesExample(f.type) ? (f.placeholder ?? "") : f.type === "rating" ? RATING_HINT : "",
    options: hasChoices(f.type) ? choicesOf(f) : f.type === "rating" ? [...SCALE] : [],
  };
}

/** The rule of the server (`form_consent.box_shows`). */
export function showsMarketingBox(form: Pick<FormIn, "fields" | "show_marketing_box">): boolean {
  return form.show_marketing_box && form.fields.some((f) => f.type === "email");
}

export function previewModel(
  form: Pick<FormIn, "name" | "fields" | "show_marketing_box" | "thank_you" | "design">,
  wording?: ConsentWording | null,
): PreviewModel {
  // The box shows only with the switch on and an Email field (S4 build notes, B5).
  const box = showsMarketingBox(form);
  return {
    title: form.design?.headline?.trim() || form.name.trim() || "Untitled form",
    fields: form.fields.map(previewField),
    notice: wording?.notice || PREVIEW_NOTICE,
    marketing: box ? { label: wording?.box || PREVIEW_MARKETING } : null,
    submit: form.design?.button?.trim() || SUBMIT_WORD,
    thanks: form.thank_you,
  };
}
