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

/** Why a quote has no tax sum (`REASONS` of `quote_tax.py`). */
export type TaxReason =
  | "off" | "other_currency" | "no_seller" | "needs_price" | "no_place" | "union_territory" | "no_rate" | "old_rate";
/** The tax that the gateway worked out. With a `reason`, the sums are null and `rows` is empty. */
export type QuoteTax = {
  /** A member turned the sum off on this quote. */
  off: boolean;
  reason: TaxReason | null;
  place_state: string | null;
  rows: { name: string; rate: string; value: string; amount: string }[];
  amount: string | null;
  total: string | null;
};

/** One quote as the list of a deal gives it. Each sum is a decimal text, or null. */
export type QuoteRow = {
  id: string;
  deal_id: string;
  /** The number of the quotes of this deal (OI-6b-3), or null before the first download. */
  number: string | null;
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
  /** Absent while the gateway keeps no tax for this quote (`CRM_QUOTE_TAX_ORGS`). */
  tax?: QuoteTax;
  item_count: number;
  /** The optional products among them (10j-1). Absent: this gateway does not know the mark, and refuses it in a save. */
  optional_count?: number;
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
  /** The customer may add it. It has an amount, and it is in no sum of the quote (10j-1). */
  optional?: boolean;
};
export type TextLine = { id: string; kind: "section" | "note"; text: string };
export type QuoteLine = ItemLine | TextLine;

export type Quote = QuoteRow & { bill_to: Party; ship_to: Party; lines: QuoteLine[] };

/** One line of a save. No key is a price or a sum, because the gateway refuses each. */
export type LineBody =
  | { id?: string; kind: "item"; product_id?: string; qty: string; discount_bp: number; use_today_price: boolean; optional?: boolean }
  | { id?: string; kind: "section" | "note"; text: string };

export type QuoteBody = {
  updated_at: string;
  quote_date: string;
  valid_until: string | null;
  bill_to: Party;
  ship_to: Party;
  lines: LineBody[];
  /** Only for a quote that has a `tax`. Without the key, the gateway keeps what it has. */
  tax_off?: boolean;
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
export type DraftSide = { quote_date: string; valid_until: string | null; state: QuoteState; subtotal: string | null; tax?: QuoteTax; currency: string; lines: DraftLine[] };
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
export const ONLY_OPTIONAL = "Only optional items";
/** The title of the same table in the PDF. */
export const OPTIONAL_TITLE = "Optional items";
export const OPTIONAL_HELP = "These are not in the totals. The PDF shows them in a table of their own.";
type AnyLine = { kind: string; optional?: boolean };
const extra = (l: AnyLine) => l.kind === "item" && Boolean(l.optional);
/** The lines from each section to the next one. The first group has no section, and can be empty. */
function groupsOf<L extends AnyLine>(lines: readonly L[]): L[][] {
  const out: L[][] = [[]];
  for (const l of lines) {
    if (l.kind === "section") out.push([]);
    out[out.length - 1].push(l);
  }
  return out;
}
/** A section whose products are all optional. It goes with them, because a heading over nothing says nothing. */
function whole<L extends AnyLine>(group: readonly L[]): boolean {
  const items = group.filter((l) => l.kind === "item");
  return group[0]?.kind === "section" && items.length > 0 && items.every(extra);
}
/**
 * The two tables of the PDF (`_two_tables` of `quote_document.py`), which are also the two parts of the screen. Such a
 * section stands last, so no other product reads as part of it.
 */
export function printed<L extends AnyLine>(lines: readonly L[]): { counted: L[]; optional: L[] } {
  const groups = groupsOf(lines);
  const rest = groups.filter((g) => !whole(g)).flat();
  return { counted: rest.filter((l) => !extra(l)), optional: [...rest.filter(extra), ...groups.filter(whole).flat()] };
}
/** *lines* with a new *line* at the end of the products that count, and never in a section of optional ones. */
export function withLine<L extends AnyLine>(lines: readonly L[], line: L): L[] {
  const groups = groupsOf(lines);
  return [...groups.filter((g) => !whole(g)).flat(), line, ...groups.filter(whole).flat()];
}
/**
 * *lines* after *line* moves one place in its part, or null when it cannot. ⚠️ A move never puts an optional product in
 * another section. So in the optional part, a section moves with its lines, and a line stays in its section.
 */
export function movedLines<L extends AnyLine>(lines: readonly L[], line: L, step: 1 | -1): L[] | null {
  const groups = groupsOf(lines);
  const first = groups.filter((g) => !whole(g)).flat();
  const last = groups.filter(whole);
  /** *list* with *own* on the other side of its neighbour *near*. */
  const over = <T>(list: readonly T[], own: T, near: T | undefined): T[] | null => {
    if (near === undefined) return null;
    const out = list.filter((x) => x !== own);
    out.splice(out.indexOf(near) + (step === 1 ? 1 : 0), 0, own);
    return out;
  };
  const next = <T>(list: readonly T[], own: T) => over(list, own, list[list.indexOf(own) + step]);
  const at = last.find((g) => g.includes(line));
  if (!at) {
    const own = first.filter((l) => extra(l) === extra(line));
    const out = over(first, line, own[own.indexOf(line) + step]);
    return out && [...out, ...last.flat()];
  }
  if (at[0] === line) {
    const out = next(last, at);
    return out && [...first, ...out.flat()];
  }
  const out = next(at.slice(1), line);
  return out && [...first, ...last.flatMap((g) => (g === at ? [at[0], ...out] : g))];
}
export const STATE_WORDS: Record<QuoteState, string> = { empty: "No products yet", needs_price: NEEDS_PRICE, priced: "Priced" };
/** The state of a quote in words. With optional products only, the gateway says `empty`. */
export const stateWords = (quote: Pick<QuoteRow, "state" | "optional_count">) =>
  quote.state === "empty" && quote.optional_count ? ONLY_OPTIONAL : STATE_WORDS[quote.state];
export const STATE_TONES = { empty: "neutral", needs_price: "warning", priced: "success" } as const;

/** "30 Dec 2026", the local day of a moment. */
export function momentDay(moment: string): string {
  return new Date(moment).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** "KM-0142, version 2", or "Version 2" for a quote with no number. */
export const quoteName = (quote: Pick<Quote, "number" | "version">) => (quote.number ? `${quote.number}, version ${quote.version}` : `Version ${quote.version}`);
/** The title of a quote on the screen. */
export const quoteTitle = (quote: Pick<Quote, "number" | "version">) => `Quote${quote.number ? ` ${quote.number}` : ""}, version ${quote.version}`;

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
export const WITH_TAX = "with tax";
export const TAX_ON = "Work out the GST of this quote";
export const TAX_ON_HELP = "Turn it off for a buyer or a seller in an SEZ, or when the buyer pays the tax under reverse charge.";
/** "CGST 9% on ₹4,720.64" */
export const taxLabel = (row: QuoteTax["rows"][number], currency: string) => `${row.name} ${row.rate}% on ${sumText(row.value, currency)}`;

const TAKE_TODAY = "Then press \"Use today's price\" on its line, and save.";
/** Why, and what the member does about it. */
type Words = { why: string; act: string };
const REASON_WORDS: Record<Exclude<TaxReason, "no_place">, Words> = {
  off: { why: "The GST is turned off on this quote.", act: "" },
  other_currency: { why: "The GST works for a quote in INR only.", act: "" },
  no_seller: { why: "At the last save, the company details gave no GSTIN for the GST.", act: "An admin checks the GST there. Then save the quote again." },
  needs_price: { why: "A product has no price, so there is no GST yet.", act: "" },
  union_territory: { why: "This sale is inside one union territory. Its tax is not ready yet.", act: "" },
  no_rate: { why: "A product has no GST rate.", act: `Set it in Products. ${TAKE_TODAY}` },
  old_rate: {
    why: "A product has a GST rate of 12% or 28%. Most uses of both ended in September 2025.",
    act: `Check it in Products. ${TAKE_TODAY}`,
  },
};

function noPlace(quote: Pick<Quote, "bill_to" | "ship_to" | "lines">): Words {
  // An optional product settles no place, so it is never the reason.
  const items = quote.lines.filter((l): l is ItemLine => l.kind === "item" && !l.optional);
  if (items.some((l) => l.hsn_sac?.startsWith("99"))) return { why: "A product is a service. The GST of a service is not ready yet.", act: "" };
  if (items.some((l) => !l.hsn_sac)) return { why: "A product has no HSN code.", act: `Set it in Products. ${TAKE_TODAY}` };
  if (!quote.bill_to.state_code && !quote.ship_to.state_code) {
    return { why: "The quote has no state of the buyer.", act: "Choose the state of the invoice address, and save." };
  }
  return { why: "The two addresses do not settle the place of supply.", act: "Check the name, the state and the GSTIN of each." };
}

/** Why the quote has no tax sum. "" with a sum, and for a reason that this page does not know. *fixed*: nobody can change the quote. */
export function taxWhy(quote: Pick<Quote, "tax" | "state" | "bill_to" | "ship_to" | "lines">, fixed = false): string {
  const reason = quote.tax?.reason;
  // A quote with no product says so already.
  if (!reason || quote.state === "empty") return "";
  const words = reason === "no_place" ? noPlace(quote) : REASON_WORDS[reason];
  return words ? [words.why, fixed ? "" : words.act].filter(Boolean).join(" ") : "";
}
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
/** One more save works the tax out with the GST settings of now. */
export const SAVE_AGAIN = "Save the quote again";
export const LOAD_FAILED = "Could not load the new version. Try again.";
export const SAVE_FIRST = "Save the quote first. Then download it.";
export const DOWNLOAD_LEFT = "This browser moved to another account, so nothing was downloaded. Reload the page.";
export const DOWNLOAD_FAILED = "The quote was not downloaded. Try again.";
export const DOWNLOAD_UNSURE = "The server did not answer, so there is no file. Download the quote again.";
export const DOWNLOAD_OUT = "Not downloaded. You are signed out. Sign in again in a new tab, then download here.";
export const DOWNLOAD_NO_RIGHT = "Not downloaded. Your account cannot download quotes now. Ask an admin of the CRM.";
export const DOWNLOAD_GONE = "Not downloaded. This quote is not in your CRM now. Somebody deleted it, or its deal.";
