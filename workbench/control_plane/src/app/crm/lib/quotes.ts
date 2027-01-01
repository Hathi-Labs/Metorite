// ── The quotes of a deal (CRX 10g-2, task 7295, crm_complete.md §16 10g) ──
//
// The gateway owns each number (`routes/crm/quotes.py`). This file sends a
// product, a quantity and a discount, and it reads the price, the line sums and
// the subtotal back. ⚠️ It never adds, multiplies or rounds money. `money(x, cur,
// true)` draws a sum, and no function here makes one.
//
// The section shows while `quotes` of `GET /crm/mode` is true: a Native org on
// `CRM_QUOTES_ORGS`, `CRM_PRICES_ORGS` and `CRM_PRODUCTS_ORGS`.
//
// The form of an open quote is `quoteStore.ts`. Fence: `quotes.test.ts`.

import { dayKey, fromDayKey } from "@/components/timeline/days";
import type { SearchHit } from "@/components/ui/SearchPicker";

import { call, downloadFile } from "./api";
import { money } from "./format";
import { INDIA_STATE_CODES, INDIA_STATES } from "./places";
import { listCatalog, type CatalogProduct } from "./prices";

/** The most lines of a quote (`MAX_LINES` of `quotes.py`). The gateway checks it again. */
export const MAX_LINES = 100;

/** `empty`: no product. `needs_price`: one product has no price, so there is no subtotal. */
export type QuoteState = "empty" | "needs_price" | "priced";

/** One quote as the list of a deal gives it. Each sum is a decimal text, or null. */
export type QuoteRow = {
  id: string;
  deal_id: string;
  version: number;
  currency: string;
  quote_date: string;
  valid_until: string | null;
  /** The first download. From then on the quote does not change. Null: a draft. */
  issued_at: string | null;
  /** The version that takes the place of this one. Then this one does not change (10g-5). */
  replaced_by: { id: string; version: number } | null;
  state: QuoteState;
  subtotal: string | null;
  item_count: number;
  updated_by: string | null;
  updated_at: string;
};

export type Party = { name: string; address: string; state_code: string; pin: string; gstin: string };
export type PartyKey = keyof Party;
export const PARTY_KEYS: readonly PartyKey[] = ["name", "address", "state_code", "pin", "gstin"];

export type ItemLine = {
  id: string;
  kind: "item";
  product_id: string | null;
  sku: string | null;
  name: string | null;
  hsn_sac: string | null;
  unit: string | null;
  qty: string;
  price: string | null;
  price_day: string | null;
  /** The price is of an older quote, and the member kept it. */
  old_price: boolean;
  discount_bp: number;
  /** The GST rate of the product on its day, in basis points: 18% is 1800. Null is no rate, and never 0. */
  gst_bp: number | null;
  amount: string | null;
  needs_price: boolean;
};
export type TextLine = { id: string; kind: "section" | "note"; text: string };
export type QuoteLine = ItemLine | TextLine;

export type Quote = QuoteRow & { bill_to: Party; ship_to: Party; lines: QuoteLine[] };

/** One line of a save. No key is a price or a sum, because the gateway refuses each. */
export type LineBody =
  | { id?: string; kind: "item"; product_id?: string; qty: string; discount_bp: number; use_today_price: boolean }
  | { id?: string; kind: "section" | "note"; text: string };

export type QuoteBody = {
  updated_at: string;
  quote_date: string;
  valid_until: string | null;
  bill_to: Party;
  ship_to: Party;
  lines: LineBody[];
};

/**
 * One press of "Make a quote". ⚠️ A retry sends the SAME press, so a lost answer never makes a
 * second quote. It names no `valid_until`: the gateway fills it from the company details, and an
 * empty text would stop that.
 */
export type NewQuote = { idem_key: string; currency: string; quote_date: string };

/** A new press. The day is the local day of the member, because the gateway knows UTC only. */
export function newPress(currency: string, now: Date = new Date()): NewQuote {
  return { idem_key: crypto.randomUUID(), currency, quote_date: dayKey(now) };
}

/** The currency of a new quote: the one of the deal, or INR. The gateway refuses one that it does not know. */
export function quoteCurrency(deal: Record<string, unknown> | null | undefined): string {
  const raw = typeof deal?.currency === "string" ? deal.currency.trim().toUpperCase() : "";
  return raw || "INR";
}

// ── The calls ──────────────────────────────────────────────────────────────

/** What of a line the catalog has with another value now. */
export type Changed = "price" | "name" | "sku" | "unit" | "hsn_sac" | "gst_bp";
/** A line of a quote that does not exist yet. */
export type DraftLine = Omit<ItemLine, "id" | "price_day" | "old_price"> | Omit<TextLine, "id">;
export type DraftSide = { quote_date: string; valid_until: string | null; state: QuoteState; subtotal: string | null; currency: string; lines: DraftLine[] };
/**
 * The next version, or a copy, as the gateway would make it now: with the `old` prices and with the
 * `new` ones. `asks`: a line differs, so the member picks. `ended`: the last day of the old quote, when it is past.
 */
export type NextDraft = {
  version: number;
  ended: string | null;
  asks: boolean;
  notes: { changed: Changed[]; gone: boolean }[];
  old: DraftSide;
  new: DraftSide;
  seen: string;
};
/** One press. ⚠️ A retry sends the same key. No key is a price: the gateway reads both sides. */
export type NextPress = { idem_key: string; today: string; deal_id?: string };

/** An answer with another shape is no answer: the caller then says that it does not know. */
function checked(answer: Quote): Quote {
  if (!answer || typeof answer.id !== "string" || typeof answer.updated_at !== "string" || !Array.isArray(answer.lines)) {
    throw new TypeError("the answer is not a quote");
  }
  return answer;
}

export async function listQuotes(dealId: string): Promise<QuoteRow[]> {
  return (await call<{ quotes: QuoteRow[] }>(`/deals/${encodeURIComponent(dealId)}/quotes`)).quotes;
}

export async function makeQuote(dealId: string, body: NewQuote): Promise<Quote> {
  return checked(await call<Quote>(`/deals/${encodeURIComponent(dealId)}/quotes`, { method: "POST", body: JSON.stringify(body) }));
}

export async function readQuote(id: string): Promise<Quote> {
  return checked(await call<Quote>(`/quotes/${encodeURIComponent(id)}`));
}

export async function saveQuote(id: string, body: QuoteBody): Promise<Quote> {
  return checked(await call<Quote>(`/quotes/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }));
}

const nextPath = (id: string, press: NextPress) => `/quotes/${encodeURIComponent(id)}/${press.deal_id === undefined ? "next" : "copy"}`;

/** Read both drafts. Nothing is written. `made`: the quote that this press made already. */
export async function lookNext(id: string, press: NextPress): Promise<{ made: Quote | null; draft: NextDraft | null }> {
  const got = await call<{ made: Quote | null; draft: NextDraft | null }>(nextPath(id, press), { method: "POST", body: JSON.stringify({ ...press, dry_run: true }) });
  if (got?.made) return { made: checked(got.made), draft: null };
  if (typeof got?.draft?.seen !== "string" || !Array.isArray(got.draft.notes)) throw new TypeError("the answer is no draft");
  return got;
}

/** Make the next version, or the copy, as *draft* shows it. */
export async function makeNext(id: string, press: NextPress, draft: NextDraft, prices: "old" | "new"): Promise<Quote> {
  const body = { ...press, seen: draft.seen, ...(draft.asks ? { prices } : {}) };
  return checked(await call<Quote>(nextPath(id, press), { method: "POST", body: JSON.stringify(body) }));
}

export function deleteQuote(id: string): Promise<void> {
  return call<void>(`/quotes/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/** The quote as a PDF, saved by the browser. It names the version on the screen, so nobody freezes lines that they did not
 * see (409 `quote_changed`). ⚠️ The first one ends the changes of the quote. */
export function downloadQuote(quote: Pick<Quote, "id" | "updated_at">, may: () => boolean): Promise<void> {
  const body = JSON.stringify({ updated_at: quote.updated_at });
  return downloadFile(`/quotes/${encodeURIComponent(quote.id)}/pdf`, body, "application/pdf", "Quote DRAFT.pdf", may);
}

/** The products that a search finds. The catalog searches the SKU only, and the box says so. */
export async function findProducts(query: string): Promise<CatalogProduct[]> {
  return (await listCatalog(query)).products;
}

export function productHit(product: CatalogProduct): SearchHit {
  return { id: product.id, name: product.name || product.sku, hint: [product.sku, product.unit].filter(Boolean).join(" · ") };
}

// ── The discount ───────────────────────────────────────────────────────────

/** "7.5" is 750 basis points. Null for a text that is no percentage from 0 to 100. "" is no discount. */
export function discountBp(text: string): number | null {
  const typed = text.trim().replace(/\s*%$/, "");
  if (typed === "") return 0;
  const found = /^([0-9]{1,3})(?:\.([0-9]{1,2}))?$/.exec(typed);
  if (!found) return null;
  // Whole numbers only, so 7.35 is 735 and never 734.
  const bp = Number(found[1]) * 100 + Number((found[2] ?? "").padEnd(2, "0"));
  return bp <= 10_000 ? bp : null;
}

/** 750 basis points as "7.5". No discount is "". */
export function discountText(bp: number): string {
  if (!bp) return "";
  const rest = String(bp % 100).padStart(2, "0").replace(/0+$/, "");
  return `${Math.floor(bp / 100)}${rest ? `.${rest}` : ""}`;
}

/** `gst_bp` as a percent: 1800 gives `18%` and 0 gives `0%`. No rate gives an empty text. */
export function gstText(bp: number | null | undefined): string {
  return bp === null || bp === undefined ? "" : `${discountText(bp) || "0"}%`;
}

// ── What the screen says ───────────────────────────────────────────────────

/** A sum or a price of the gateway, as money. */
export function sumText(amount: string | null, currency: string): string {
  return amount === null ? "" : money(Number(amount), currency, true);
}

/** "10 Mar 2027". A day has no clock, so it never moves with the time zone. */
export function dayText(day: string | null): string {
  if (!day) return "";
  return fromDayKey(day).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export const NEEDS_PRICE = "Needs a price";
export const STATE_WORDS: Record<QuoteState, string> = { empty: "No products yet", needs_price: NEEDS_PRICE, priced: "Priced" };
export const STATE_TONES = { empty: "neutral", needs_price: "warning", priced: "success" } as const;

/** "30 Dec 2026", the local day of a moment. */
export function momentDay(moment: string): string {
  return new Date(moment).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export const DOWNLOADED = "Downloaded";
/** The words of a downloaded quote. */
export const issuedText = (moment: string) =>
  `Downloaded on ${momentDay(moment)}. This version does not change now. Make the next version for a change.`;
export const REPLACED = "Replaced";
export const replacedText = (version: number) => `Version ${version} takes the place of this one, so this one does not change now.`;
export const NO_PRICE = "No price";
/** With no day beside it: the gateway knows that the price is not of today, and not when it ended. */
export const OLD_PRICE = "Old price";
export const TODAY_COMES = "Today's price, name, SKU, HSN, GST rate and unit come in when you save.";
export const goneText = (version: number | null) => `${version === null ? "That quote" : `Version ${version}`} is not there any more.`;

/** The muted line of a quote in the list: "10 Mar 2027 · Valid until 9 Apr 2027". */
export function rowLine(row: Pick<QuoteRow, "quote_date" | "valid_until">): string {
  return [dayText(row.quote_date), row.valid_until ? `Valid until ${dayText(row.valid_until)}` : ""].filter(Boolean).join(" · ");
}

/** The states of an address, by their code. The gateway takes no other code. */
export const STATE_OPTIONS = [
  { value: "", label: "Choose a state" },
  ...INDIA_STATE_CODES.map((value, n) => ({ value, label: INDIA_STATES[n] })),
];

export const PARTY_LABELS: Record<PartyKey, string> = {
  name: "Name",
  address: "Address",
  state_code: "State",
  pin: "PIN code",
  gstin: "GSTIN",
};

export const QUOTES_EMPTY = "No quotes yet. Make one, and add your products to it.";
export const QUOTES_FAILED = "Could not load the quotes.";
export const PRODUCTS_LINK = "/crm?tab=products";
export const TAX_LINE = "Tax as applicable";
export const SAVE_FOR_SUMS = "You have unsaved changes. Save the quote to see the new sums.";
export const FULL = `A quote has at most ${MAX_LINES} lines. Remove one to add another.`;
export const MAKE_UNSURE =
  "The server did not answer, so your quote may be there already. Try again. That never makes a second quote.";
export const MAKE_FAILED = "The quote was not made. Try again.";
/** An open edit on the card would go away with the Overview. */
export const OPEN_FIELD_FIRST = "Save or cancel your change on this card first. Then open the quote.";
export const OPEN_FAILED = "Could not open this quote. Try again.";
export const DELETE_LEFT = "This browser moved to another account, so nothing was deleted. Reload the page.";
export const DELETE_UNSURE = "The server did not answer. The list shows if the quote is still there.";
export const DETAILS_LINK = "/settings/organization?tab=company-details";
export const BEFORE_DOWNLOAD = "After the download, this version does not change.";
export const LOAD_NEW = "Load the new version";
export const LOAD_FAILED = "Could not load the new version. Try again.";
export const SAVE_FIRST = "Save the quote first. Then download it.";
export const DOWNLOAD_LEFT = "This browser moved to another account, so nothing was downloaded. Reload the page.";
export const DOWNLOAD_FAILED = "The quote was not downloaded. Try again.";
export const DOWNLOAD_UNSURE = "The server did not answer, so there is no file. Download the quote again.";
export const DOWNLOAD_OUT = "Not downloaded. You are signed out. Sign in again in a new tab, then download here.";
export const DOWNLOAD_NO_RIGHT = "Not downloaded. Your account cannot download quotes now. Ask an admin of the CRM.";
export const DOWNLOAD_GONE = "Not downloaded. This quote is not in your CRM now. Somebody deleted it, or its deal.";
