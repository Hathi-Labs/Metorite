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

export async function listCatalog(): Promise<CatalogProduct[]> {
  return (await call<{ products: CatalogProduct[] }>("/products?limit=100")).products;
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
