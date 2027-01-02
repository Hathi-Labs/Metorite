/**
 * The GST rate and the HSN code of a product, live (CRX 10f-3, task 7511). The real screen and the
 * real requests run on the small DOM, with a scripted gateway. All the values here are invented.
 *
 * Mutations: draw the card with the flag off; send both fields; keep the old values after a 409.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

// The card of the picture holds it, and Base UI's dialog asks the DOM for more than the small one has.
vi.mock("@/components/ui/ConfirmDialog", () => ({ default: () => null }));

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act as reactAct, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GST_OPTIONS, hsnOk, rebaseTax, taxChanges, taxDraft, type CatalogProduct } from "../lib/prices";
import ProductsScreen from "./ProductsScreen";

const PRODUCT: CatalogProduct = {
  id: "p1", sku: "KITE-1", name: "Kite printer", hsn_sac: "8485", gst_rate: null, unit: "NOS", updated_at: "2027-03-10T10:00:00Z",
};
const OTHER: CatalogProduct = { ...PRODUCT, id: "p2", sku: "KITE-2", name: "Kite filament", hsn_sac: null, gst_rate: "5" };

const act = (work: () => unknown) => reactAct(async () => { await work(); });
let root: Root | undefined;
let rows: CatalogProduct[];
let refuse: { status: number; body: unknown } | null;
let sent: { url: string; body: Record<string, unknown> }[];

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

beforeEach(() => {
  rows = [PRODUCT, OTHER];
  refuse = null;
  sent = [];
  const Watch = class { observe() {} disconnect() {} };
  vi.stubGlobal("ResizeObserver", Watch);
  vi.stubGlobal("MutationObserver", Watch);
  vi.stubGlobal("fetch", vi.fn(async (input: unknown, init?: { method?: string; body?: string }) => {
    const url = String(input);
    if (init?.method === "PATCH") {
      const body = JSON.parse(init.body ?? "{}") as Record<string, unknown>;
      sent.push({ url, body });
      if (refuse) return json(refuse.body, refuse.status);
      const changes = Object.fromEntries(Object.entries(body).filter(([k]) => k !== "updated_at"));
      const id = url.split("/").pop();
      rows = rows.map((r) => (r.id === id ? { ...r, ...changes, updated_at: "2027-03-10T11:00:00Z" } : r));
      return json(rows.find((r) => r.id === id));
    }
    if (url.includes("/prices")) return json({ prices: [], today: "2027-03-10" });
    return json({ products: rows, total: rows.length, total_at_least: null, offset: 0, limit: 50 });
  }));
});
afterEach(async () => {
  await act(async () => root?.unmount());
  root = undefined;
  while (miniDocument.body.firstChild) miniDocument.body.removeChild(miniDocument.body.firstChild);
  vi.unstubAllGlobals();
});

const settle = () => act(async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0)); });
const text = () => miniDocument.body.textContent;
const buttons = (label: string) => miniDocument.querySelectorAll("button").filter((b) => b.textContent.trim() === label);
const code = () => miniDocument.querySelectorAll("input").find((i) => i.getAttribute("placeholder") === "8485");
async function press(label: string) {
  await act(() => buttons(label).at(0)!.press());
  await settle();
}
/** The small DOM sends no form from a press, so the test sends it, as Enter does. */
async function save() {
  expect(buttons("Save")[0].hasAttribute("disabled")).toBe(false);
  await act(() => miniDocument.querySelectorAll("form").find((f) => f.getAttribute("aria-label") === "Change the GST fields")!.dispatchEvent(new MiniEvent("submit")));
  await settle();
}
async function draw(gst: boolean) {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(() => root!.render(createElement(ProductsScreen, { gst })));
  await settle();
}

describe("CRX 10f-3: the GST fields of a product", () => {
  it("draws nothing of them off the flag", async () => {
    await draw(false);
    expect(text()).toContain("Prices of Kite printer");
    expect(text()).not.toContain("GST");
  });

  it("says that a product has no rate, and never 0%", async () => {
    await draw(true);
    expect(text()).toContain("GST of Kite printer");
    expect(text()).toContain("HSN or SAC code8485");
    expect(text()).toContain("GST rateNo rate");
    await press("KITE-2 · Kite filament");
    expect(text()).toContain("HSN or SAC codeNo code");
    expect(text()).toContain("GST rate5%");
  });

  it("sends only the field that changed, and shows the new value", async () => {
    await draw(true);
    await press("Change");
    expect(buttons("Save")[0].hasAttribute("disabled")).toBe(true);
    await act(() => code()!.enter("84"));
    expect(buttons("Save")[0].hasAttribute("disabled")).toBe(true);
    await act(() => code()!.enter("84778010"));
    await save();
    expect(sent).toEqual([{ url: "/api/crm/products/p1", body: { updated_at: PRODUCT.updated_at, hsn_sac: "84778010" } }]);
    expect(text()).toContain("HSN or SAC code84778010");
    expect(code()).toBeUndefined();
  });

  it("after a change of somebody else, shows their value, keeps the text, and the next save takes the new version", async () => {
    await draw(true);
    await press("Change");
    await act(() => code()!.enter("998713"));
    const now = { ...PRODUCT, gst_rate: "18", updated_at: "2027-03-10T10:30:00Z" };
    rows = [now, OTHER];
    refuse = { status: 409, body: { detail: { code: "product_changed", message: "Somebody changed this product a moment ago.", product: now } } };
    await save();
    expect(text()).toContain("Somebody changed this product");
    expect(text()).toContain("GST rate18%");
    expect(code()!.value).toBe("998713");
    refuse = null;
    await save();
    expect(sent.at(-1)!.body).toEqual({ updated_at: "2027-03-10T10:30:00Z", hsn_sac: "998713" });
    expect(text()).toContain("GST rate18%");
    expect(text()).not.toContain("Somebody changed");
  });

  it("after a busy answer, the next save still sends the version that the member read", async () => {
    await draw(true);
    await press("Change");
    await act(() => code()!.enter("998713"));
    rows = [{ ...PRODUCT, hsn_sac: "84778010", updated_at: "2027-03-10T10:30:00Z" }, OTHER];
    refuse = { status: 503, body: { detail: { code: "store_busy", message: "The catalog is busy. Try again in a moment." } } };
    await save();
    expect(text()).toContain("The catalog is busy");
    await save();
    expect(sent.map((s) => s.body.updated_at)).toEqual([PRODUCT.updated_at, PRODUCT.updated_at]);
  });

  it("closes when the product already has the typed value, for example after a lost answer", async () => {
    await draw(true);
    await press("Change");
    await act(() => code()!.enter("998713"));
    const now = { ...PRODUCT, hsn_sac: "998713", updated_at: "2027-03-10T10:30:00Z" };
    refuse = { status: 409, body: { detail: { code: "product_changed", message: "Somebody changed this product a moment ago.", product: now } } };
    await save();
    expect(code()).toBeUndefined();
    expect(text()).toContain("HSN or SAC code998713");
    expect(text()).not.toContain("Somebody changed");
  });

  it("takes its flag from the read of the mode", () => {
    const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
    expect(page).toContain("<ProductsScreen gst={quotesFlag} />");
  });

  it("closes the form for another product", async () => {
    await draw(true);
    await press("Change");
    await press("KITE-2 · Kite filament");
    expect(code()).toBeUndefined();
  });
});

describe("the rules of the form", () => {
  it("takes a code as the gateway does, and no code", () => {
    for (const ok of ["", "8485", "847780", "84778010", " 8485 "]) expect(hsnOk(ok)).toBe(true);
    for (const bad of ["84", "84857", "abcd", "847780101"]) expect(hsnOk(bad)).toBe(false);
  });

  it("clears a field with null, and keeps no rate apart from 0", () => {
    const open = taxDraft(OTHER);
    expect(taxChanges(open)).toEqual({});
    expect(taxChanges({ ...open, gst_rate: "" })).toEqual({ gst_rate: null });
    expect(taxChanges({ ...open, gst_rate: "0", hsn_sac: " 3916 " })).toEqual({ gst_rate: "0", hsn_sac: "3916" });
    // Somebody set the code: the typed rate stays, and the code takes the value of now.
    const now = { ...OTHER, hsn_sac: "3916", gst_rate: "18" };
    expect(rebaseTax({ ...open, gst_rate: "40" }, now)).toEqual({ hsn_sac: "3916", gst_rate: "40", base: now });
    expect(taxChanges({ ...rebaseTax(open, now), gst_rate: "5" })).toEqual({ gst_rate: "5" });
    expect(GST_OPTIONS.find((o) => o.value === "")!.label).toBe("No rate");
    expect(GST_OPTIONS.find((o) => o.value === "28")!.label).toBe("28% (old rate)");
  });
});
