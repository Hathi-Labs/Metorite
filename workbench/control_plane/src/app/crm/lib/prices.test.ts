import { describe, expect, it } from "vitest";

import { changeDraft, newDraft } from "../components/ProductsScreen";
import * as pr from "./prices";
import { NON_ENTITY_TABS, parseView } from "./urlState";
import { CRM_PRODUCTS_VIEW, CRM_RAIL, viewLabel } from "./views";

const PRICE: pr.Price = {
  id: "p1",
  product_id: "x",
  amount: "125000.50",
  currency: "INR",
  valid_from: "2027-03-10",
  valid_to: null,
  started: true,
  current: true,
  updated_at: "2027-03-01T00:00:00Z",
};

describe("CRX 10f-1: the prices of the products", () => {
  it("words a price, and its state on the day", () => {
    expect(pr.priceText(PRICE)).toBe("INR 1,25,000.50");
    expect(pr.priceState(PRICE)).toBe("today");
    expect(pr.priceState({ started: true, current: false })).toBe("past");
    expect(pr.priceState({ started: false, current: false })).toBe("later");
  });

  it("takes a price of at most two decimals, as the gateway does", () => {
    for (const ok of ["1250", "1250.5", "0.01", " 7 "]) expect(pr.amountOk(ok)).toBe(true);
    for (const bad of ["", "-1", "1.234", "1e3", "1,250", "abc"]) expect(pr.amountOk(bad)).toBe(false);
  });

  it("reads the problems of a refused price list, and only well-formed ones", () => {
    expect(pr.problemsOf({ problems: [{ row: 3, reason: "No product has the SKU." }, { row: "x" }, null] })).toEqual([
      { row: 3, reason: "No product has the SKU." },
    ]);
    expect(pr.problemsOf(undefined)).toEqual([]);
    expect(pr.addedText(1)).toBe("1 price was added.");
    expect(pr.addedText(4)).toBe("4 prices were added.");
  });

  it("starts a new price today, in the currency of the price that it replaces", () => {
    expect(newDraft("2027-03-17", PRICE)).toEqual({
      id: null,
      updated_at: null,
      amount: "125000.50",
      currency: "INR",
      valid_from: "2027-03-17",
      valid_to: "",
    });
    expect(changeDraft({ ...PRICE, started: false, valid_to: "2027-12-31" })).toMatchObject({
      id: "p1",
      updated_at: PRICE.updated_at,
      valid_to: "2027-12-31",
    });
  });

  it("keeps the Products row out of the fixed rail, and parses its tab", () => {
    expect(NON_ENTITY_TABS).toContain("products");
    expect(CRM_RAIL.map((v) => v.id)).not.toContain("products");
    expect(CRM_PRODUCTS_VIEW.label).toBe("Products");
    expect(viewLabel("products")).toBe("Products");
    expect(parseView(new URLSearchParams("tab=products")).tab).toBe("products");
  });

  it("holds the currency list of the gateway", () => {
    expect(pr.PRICE_CURRENCIES).toEqual(["INR", "USD", "EUR", "GBP", "AED"]);
  });
});

describe("CRX 10f-1 review: the Products tab reaches each product", () => {
  it("reads 50 products a page, by SKU, with the search text", () => {
    expect(pr.catalogPath("", 0)).toBe("/products?limit=50&offset=0");
    expect(pr.catalogPath("  prn-1 ", 100)).toBe("/products?limit=50&offset=100&q=prn-1");
    expect(pr.catalogPath("a&b", -5)).toBe("/products?limit=50&offset=0&q=a%26b");
  });

  it("says N of M from total, and M+ from total_at_least", () => {
    expect(pr.catalogCountText({ offset: 0, total: 230, total_at_least: null }, 50)).toBe("1–50 of 230");
    expect(pr.catalogCountText({ offset: 200, total: 230, total_at_least: null }, 30)).toBe("201–230 of 230");
    expect(pr.catalogCountText({ offset: 0, total: null, total_at_least: 10000 }, 50)).toBe("1–50 of 10,000+");
    expect(pr.catalogCountText({ offset: 0, total: 0, total_at_least: null }, 0)).toBe("");
  });

  it("offers a next page only while more products can come", () => {
    expect(pr.catalogHasNext({ offset: 0, total: 230, total_at_least: null }, 50)).toBe(true);
    expect(pr.catalogHasNext({ offset: 200, total: 230, total_at_least: null }, 30)).toBe(false);
    expect(pr.catalogHasNext({ offset: 50, total: 100, total_at_least: null }, 50)).toBe(false);
    expect(pr.catalogHasNext({ offset: 0, total: null, total_at_least: 10000 }, 50)).toBe(true);
  });

  it("sends a Products address with the flag off to the default tab, after the read", () => {
    expect(pr.productsTabGone("products", { on: false, settled: true })).toBe(true);
    expect(pr.productsTabGone("products", { on: false, settled: false })).toBe(false);
    expect(pr.productsTabGone("products", { on: true, settled: true })).toBe(false);
    expect(pr.productsTabGone("deals", { on: false, settled: true })).toBe(false);
    expect(parseView(new URLSearchParams("")).tab).toBe("deals");
  });
});
