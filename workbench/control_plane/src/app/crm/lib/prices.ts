/**
 * The prices of the catalog products (CRX 10f-1, task 6199, `crm_complete.md` 10f).
 *
 * The gateway owns every rule. A price that has started is never written: a
 * change of it is 409 `price_started`, and the member adds a new price from today
 * or later in its place. This module only reads, sends and words the answers.
 * The Products tab shows while `prices` of `GET /crm/mode` is true
 * (`CRM_PRICES_ORGS` and `CRM_PRODUCTS_ORGS`).
 */

import { call } from "./api";

/** One catalog product, as `GET /crm/products` gives it. */
export type CatalogProduct = {
  id: string;
  sku: string;
  name: string;
  hsn_sac: string | null;
  gst_rate: string | null;
  unit: string | null;
};

/** One price, as `/crm/prices` gives it. `amount` is a decimal text, as `1250.50`. */
export type Price = {
  id: string;
  product_id: string;
  amount: string;
  currency: string;
  valid_from: string;
  valid_to: string | null;
  started: boolean;
  current: boolean;
  updated_at: string;
};

/** The currencies of a price. The gateway holds the same list (`PRICE_CURRENCIES`). */
export const PRICE_CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED"] as const;

/** The file types of a price list. */
export const PRICE_FILE_TYPES = ".xlsx,.csv";

export type NewPrice = {
  product_id: string;
  amount: string;
  currency: string;
  valid_from?: string;
  valid_to?: string | null;
};

export type PriceChange = {
  updated_at: string;
  amount?: string;
  currency?: string;
  valid_from?: string;
  valid_to?: string | null;
};

/** One row of a price list that the gateway refused. */
export type PriceProblem = { row: number; reason: string };

/**
 * True when the address names the Products tab, the read of the flag is done, and
 * the flag is off (or the CRM is in Mirror mode). The page then goes to the default tab.
 */
export function productsTabGone(tab: string, read: { on: boolean; settled: boolean }): boolean {
  return tab === "products" && read.settled && !read.on;
}

/** The products on one page of the Products tab. */
export const CATALOG_PAGE = 50;

/** One page of `GET /crm/products`. `total` is null past the count cap, and `total_at_least` then holds the cap. */
export type CatalogPage = {
  products: CatalogProduct[];
  total: number | null;
  total_at_least: number | null;
  offset: number;
  limit: number;
};

/** The path of one page of products, by SKU. *query* keeps the SKUs that hold it, in any case. */
export function catalogPath(query: string, offset: number): string {
  const params = new URLSearchParams({ limit: String(CATALOG_PAGE), offset: String(Math.max(0, offset)) });
  const q = query.trim();
  if (q) params.set("q", q);
  return `/products?${params}`;
}

export function listCatalog(query = "", offset = 0): Promise<CatalogPage> {
  return call<CatalogPage>(catalogPath(query, offset));
}

/** "1–50 of 230", or "1–50 of 10,000+" past the count cap. "" when the page is empty. */
export function catalogCountText(page: Pick<CatalogPage, "offset" | "total" | "total_at_least">, shown: number): string {
  if (shown <= 0) return "";
  const n = (v: number) => v.toLocaleString("en-IN");
  const all =
    page.total !== null ? n(page.total) : page.total_at_least !== null ? `${n(page.total_at_least)}+` : "";
  const range = `${n(page.offset + 1)}–${n(page.offset + shown)}`;
  return all ? `${range} of ${all}` : range;
}

/** True when a later page can hold more products. */
export function catalogHasNext(page: Pick<CatalogPage, "offset" | "total" | "total_at_least">, shown: number): boolean {
  if (shown < CATALOG_PAGE) return false;
  return page.total === null || page.offset + shown < page.total;
}

export function listPrices(productId: string): Promise<{ prices: Price[]; today: string }> {
  return call(`/prices?${new URLSearchParams({ product: productId })}`);
}

export function addPrice(body: NewPrice): Promise<Price> {
  return call<Price>("/prices", { method: "POST", body: JSON.stringify(body) });
}

export function changePrice(id: string, body: PriceChange): Promise<Price> {
  return call<Price>(`/prices/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) });
}

/** The bytes of the file. The proxy passes them on as they are. */
export function importPrices(file: File): Promise<{ added: number; rows: number }> {
  return call(`/prices/import`, {
    method: "POST",
    body: file,
    headers: { "Content-Type": "application/octet-stream" },
  });
}

/** The problems of a refused price list, from the `detail` of the refusal. */
export function problemsOf(detail: Record<string, unknown> | undefined): PriceProblem[] {
  const raw = detail?.problems;
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (p): p is PriceProblem =>
      typeof p === "object" && p !== null && typeof (p as PriceProblem).row === "number" && typeof (p as PriceProblem).reason === "string"
  );
}

/** A price as a person reads it: `INR 1,250.50`. */
export function priceText(price: Pick<Price, "amount" | "currency">): string {
  const [whole, part = "00"] = price.amount.split(".");
  return `${price.currency} ${Number(whole).toLocaleString("en-IN")}.${part}`;
}

/** The state of a price on the day `today`, in words. */
export function priceState(price: Pick<Price, "started" | "current">): "today" | "later" | "past" {
  if (price.current) return "today";
  return price.started ? "past" : "later";
}

/** True when the text is a price that the gateway takes: at most two decimals. */
export function amountOk(text: string): boolean {
  return /^[0-9]{1,13}(\.[0-9]{1,2})?$/.test(text.trim());
}

/** The words of a price list that came in. */
export function addedText(added: number): string {
  return added === 1 ? "1 price was added." : `${added} prices were added.`;
}
