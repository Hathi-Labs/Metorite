/**
 * The quote templates of the company (CRX 10j-5, task 7565, crm_complete.md §16): the calls and the words.
 *
 * The gateway owns each rule (`routes/crm/quote_templates.py`). A template has no price, and a quote from one
 * gets the prices of that day. `quoteStore.ts` makes that quote. `GET /crm/quote-templates` runs only while
 * `quotes` of `GET /crm/mode` is true, so an org with no quotes sends no request.
 */

import { accountHasLeft } from "@/lib/accountLeave";
import { failureWords } from "@/lib/failureWords";
import { useCachedResource } from "@/lib/useCachedResource";

import { call, TRY_AGAIN } from "./api";
import { isClear } from "./quoteStore";
import { TERM_KEYS, TERM_LABELS, type Quote, type Terms } from "./quotes";

export type Template = {
  id: string;
  name: string;
  item_count: number;
  optional_count: number;
  /** The days from the date of a quote to its last day. Null: the usual days of the company. */
  validity_days: number | null;
  updated_at: string;
};
export type TemplateList = { templates: Template[]; can_edit: boolean };
export type TemplateLine =
  | { kind: "section" | "note"; text: string }
  | { kind: "item"; product_id: string; sku: string | null; name: string | null; qty: string; discount_bp: number; optional: boolean };
export type TemplateBody = Template & { terms: Terms; lines: TemplateLine[] };

export const TEMPLATES_KEY = "crm:quote-templates";
/** The limits of the gateway, for the box and the words. */
export const TEMPLATE_NAME_MAX = 80;
const MAX_DAYS = 365;

const at = (id: string) => `/quote-templates/${encodeURIComponent(id)}`;
/** The stored quote, as the admin sees it. A change of it meanwhile is 409. */
const from = (quote: Pick<Quote, "id" | "updated_at">) => ({ id: quote.id, updated_at: quote.updated_at });

export const listTemplates = () => call<TemplateList>("/quote-templates");
export const readTemplate = (id: string) => call<TemplateBody>(at(id));
export const makeTemplate = (name: string, quote: Pick<Quote, "id" | "updated_at">) =>
  call<Template>("/quote-templates", { method: "POST", body: JSON.stringify({ name, quote: from(quote) }) });
export const replaceTemplate = (old: Template, quote: Pick<Quote, "id" | "updated_at">) =>
  call<Template>(at(old.id), { method: "PATCH", body: JSON.stringify({ updated_at: old.updated_at, quote: from(quote) }) });
export const renameTemplate = (old: Template, name: string) =>
  call<Template>(at(old.id), { method: "PATCH", body: JSON.stringify({ updated_at: old.updated_at, name }) });
export const deleteTemplate = (id: string) => call<void>(at(id), { method: "DELETE" });

/** The list. *on* false sends nothing. A gateway that knows no templates answers 404, and then there is nothing to show. */
export function useTemplates(on = true) {
  return useCachedResource<TemplateList>(on ? TEMPLATES_KEY : null, listTemplates);
}

/** True while the company still has a template. An admin of a Mirror CRM can then delete it. */
export const useTemplatesLeft = (on: boolean) => (useTemplates(on).data?.templates.length ?? 0) > 0;

// ── The words ──────────────────────────────────────────────────────────────

const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

export const daysText = (days: number | null) =>
  days === null ? "The usual days of your company" : days === 0 ? "Valid on its own date only" : `Valid for ${many(days, "day")}`;

/** "3 products, 1 optional · Valid for 10 days" */
export const templateLine = (t: Pick<Template, "item_count" | "optional_count" | "validity_days">) =>
  `${many(t.item_count, "product")}${t.optional_count ? `, ${t.optional_count} optional` : ""} · ${daysText(t.validity_days)}`;

/** The days that a template of *quote* gets, by the rule of the gateway. */
export function daysOf(quote: Pick<Quote, "quote_date" | "valid_until">): number | null {
  if (!quote.valid_until) return null;
  const days = Math.round((Date.parse(quote.valid_until) - Date.parse(quote.quote_date)) / 86_400_000);
  return days <= MAX_DAYS ? days : null;
}

/** Each text that goes into a template word for word. One of them can name a customer. */
export function freeWords(quote: { lines: readonly { kind: string; text?: string }[]; terms?: Terms }): { label: string; text: string }[] {
  const lines = quote.lines.flatMap((l) => (l.kind === "item" || !l.text ? [] : [{ label: l.kind === "section" ? "Section" : "Note", text: l.text }]));
  return [...lines, ...TERM_KEYS.flatMap((k) => (quote.terms?.[k] ? [{ label: TERM_LABELS[k], text: quote.terms[k] }] : []))];
}

export const SAVE_AS = "Save as a template";
export const SAVE_TEMPLATE_FIRST = "Save the quote first. Then save it as a template.";
export const TEMPLATE_TAKES = "The products, the quantities and the discounts go in. The prices, the tax and the addresses do not. A quote from it gets the prices of its own day.";
export const CHECK_WORDS = "These words go to each customer. Make sure that none of them names this one.";
export const TEMPLATE_LEFT = "This browser moved to another account, so nothing was saved. Reload the page.";
export const TEMPLATE_UNSURE = "The server did not answer, so the change may be there already. Look at the list of templates, or try again.";
export const TEMPLATES_NOTE = "A member starts a quote from a template, with the prices of that day. A change here changes no quote.";
export const TEMPLATES_MIRROR = "Your CRM reads from Zoho now, so nobody can use these templates here. You can delete one, such as one with the name of a customer.";
export const TEMPLATES_EMPTY = "No templates yet. Open a quote of a deal and press \"Save as a template\".";
export const TEMPLATE_DELETE = "The quotes that came from it stay as they are. This cannot be undone.";

/** One write of an admin. It gives the words of a failure, or null. */
export async function tried(write: () => Promise<unknown>): Promise<string | null> {
  if (accountHasLeft()) return TEMPLATE_LEFT;
  try {
    await write();
    return null;
  } catch (error) {
    return isClear(error) ? failureWords(error, TRY_AGAIN) : TEMPLATE_UNSURE;
  }
}
