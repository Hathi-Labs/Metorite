// ── The start of a form: six templates, a copy and a sentence (CRM-M10 WF-3a, task 6089) ─
//
// A template is pure data on `commonField` and the targets route. It makes no model call and no
// request: `FormsSection` saves the model that it gives with `getFormsApi().create()`. A copy takes the
// editable part of a form. A sentence goes to the chat, which makes the draft with `crm_create_form`.

import { openAssistant } from "@/lib/shell/assistant";
import {
  blankModel,
  commonField,
  modelOf,
  NAME_MAX,
  newField,
  toInput,
  type CommonField,
  type FormModel,
} from "./editorState";
import type { Form, FormField, FormFieldType, FormIn, FormsLists } from "./types";

export type TemplateId = "contact" | "quote" | "event" | "brochure" | "service" | "dealer";

type Extra = { label: string; type: FormFieldType; required?: boolean };

type Template = {
  id: TemplateId;
  name: string;
  /** One short line for the title of the button. */
  blurb: string;
  common: CommonField[];
  /** Questions that map to no CRM field. The answer stays in the record of the submission. */
  extra: Extra[];
  thanks?: string;
  /** The common fields that are required, beside the name and the email. */
  required?: CommonField[];
};

export const TEMPLATES: readonly Template[] = [
  { id: "contact", name: "Contact us", blurb: "A name, an email, a phone and a message", common: ["name", "email", "phone", "message"], extra: [] },
  { id: "quote", name: "Request a quote", blurb: "Who they are and what they need", common: ["name", "email", "phone", "company", "message"], extra: [] },
  {
    id: "event",
    name: "Event sign-up",
    blurb: "Who comes, and how many",
    common: ["name", "email", "phone", "company"],
    extra: [{ label: "How many people will come?", type: "number" }],
    thanks: "Thank you. We have your place.",
  },
  {
    id: "brochure",
    name: "Brochure download",
    blurb: "A name and an email for the brochure",
    common: ["name", "email", "company"],
    extra: [],
    thanks: "Thank you. We will send you the brochure.",
  },
  {
    id: "service",
    name: "Service request",
    blurb: "What is wrong, and with which product",
    common: ["name", "email", "phone", "message"],
    extra: [{ label: "Product or serial number", type: "text" }],
    required: ["phone"],
  },
  {
    id: "dealer",
    name: "Dealer application",
    blurb: "Company, place and a few lines about it",
    common: ["name", "email", "phone", "company", "message"],
    extra: [{ label: "City or region", type: "text", required: true }],
    required: ["company"],
  },
];

/** The words of a field that a template changes, by the common field that it starts from. */
const ASKS: Partial<Record<TemplateId, Partial<Record<CommonField, string>>>> = {
  quote: { message: "What do you need a quote for?" },
  service: { message: "What is the problem?" },
  dealer: { message: "Tell us about your business" },
  contact: { message: "How can we help?" },
};

/**
 * The model of a template. The first owner of the company owns the answers, and `contact` is the address
 * of the member. Publish needs that address, so the form is ready to publish with no more typing.
 */
export function templateModel(id: TemplateId, lists: Pick<FormsLists, "owners">, contact: string | null = null): FormModel {
  const want = TEMPLATES.find((t) => t.id === id);
  if (!want) return { ...ownedBy(blankModel(lists), lists, contact), privacy_contact: contact };
  const fields: FormField[] = [];
  for (const which of want.common) {
    const made = commonField(which, "lead", fields);
    const label = ASKS[id]?.[which];
    if (label) made.label = label;
    if (want.required?.includes(which)) made.required = true;
    fields.push(made);
  }
  for (const each of want.extra) fields.push({ ...newField(fields), label: each.label, type: each.type, required: each.required === true });
  const model = ownedBy(blankModel(lists), lists, contact);
  return {
    ...model,
    name: want.name,
    fields,
    privacy_contact: contact,
    ...(want.thanks ? { thank_you: { kind: "message" as const, text: want.thanks } } : {}),
  };
}

/**
 * The member owns the new answers when the member is in the list of owners. Else the first owner does, as
 * `blankModel` says. The box says "Send the leads to me", so the first name of the list is wrong for most people.
 */
export function ownedBy<M extends Pick<FormModel, "owner_rule">>(model: M, lists: Pick<FormsLists, "owners">, email: string | null): M {
  const me = email?.trim().toLowerCase();
  const mine = me ? lists.owners.find((o) => o.email.toLowerCase() === me) : undefined;
  return mine ? { ...model, owner_rule: { kind: "member", email: mine.email } } : model;
}

export const COPY_SUFFIX = " (copy)";

/**
 * The input of a copy: the editable part of the form, with "(copy)" after the name. The thank-you mail is
 * not copied, because its approval belongs to the owner of a mailbox. A copy with no privacy contact takes
 * the address of the member.
 */
export function copyInput(form: Form, contact: string | null = null): FormIn {
  const rest = toInput(modelOf(form));
  delete rest.confirmation_mail;
  const name = `${form.name.slice(0, NAME_MAX - COPY_SUFFIX.length).trimEnd()}${COPY_SUFFIX}`;
  // A last day of the old form may be past, and then the copy would shut at once. The member picks a new day.
  return { ...rest, name, closes_at: null, privacy_contact: rest.privacy_contact || contact };
}

/** The words that start the chat. The member did not type all of them, so the ask has no `typed` mark. */
export const SENTENCE_PREFIX = "Make a web form: ";
export const SENTENCE_MAX = 500;

/** The ask for the chat, or null for an empty sentence. */
export function sentenceAsk(words: string): string | null {
  const text = words.replace(/\s+/g, " ").trim().slice(0, SENTENCE_MAX);
  return text ? `${SENTENCE_PREFIX}${text}` : null;
}

type Send = (opts: { text: string; fresh: true }) => unknown;

/** Send the sentence to the chat, in a new chat. It makes one call, and no model call of its own. */
export function sendSentence(words: string, send: Send = openAssistant): boolean {
  const text = sentenceAsk(words);
  if (!text) return false;
  send({ text, fresh: true });
  return true;
}
