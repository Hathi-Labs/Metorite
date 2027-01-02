/**
 * The picture of a product, live (OI-6b-5a, task 7496). The real screen and the real requests run
 * on the small DOM, with a scripted gateway. All the values here are invented.
 *
 * Mutations: draw the card with the flag off; lose the picture after a change of the GST rate; keep
 * the old id in the address after a new file; remove the picture with no question.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

// Base UI's dialog asks the DOM for more than the small one has. The words and the press stay.
/** Where the dialog gives the focus when it closes: a ref, and null is the button that opened it. */
const focus = vi.hoisted(() => ({ after: undefined as { current: unknown } | undefined }));

vi.mock("@/components/ui/ConfirmDialog", () => ({
  default: (p: { open: boolean; title: string; subject: string; body: string; confirmLabel: string; onConfirm: () => void; finalFocus?: { current: unknown } }) => {
    focus.after = p.finalFocus;
    return p.open
      ? createElement("div", null, p.title, p.subject, p.body, createElement("button", { onClick: p.onConfirm }, p.confirmLabel))
      : null;
  },
}));

import { act as reactAct, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type CatalogProduct } from "../lib/prices";
import ProductsScreen from "./ProductsScreen";

const PRODUCT: CatalogProduct = {
  id: "p1", sku: "KITE-1", name: "Kite printer", hsn_sac: "8485", gst_rate: null, unit: "NOS", updated_at: "2027-03-10T10:00:00Z",
  picture: { id: "f1", name: "kite.png" },
};
const OTHER: CatalogProduct = { ...PRODUCT, id: "p2", sku: "KITE-2", name: "Kite filament", picture: null };

const act = (work: () => unknown) => reactAct(async () => { await work(); });
let root: Root | undefined;
let refuse: { status: number; body: unknown } | null;
let sent: { method: string; url: string; body: Record<string, unknown> | null }[];

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

beforeEach(() => {
  refuse = null;
  sent = [];
  const Watch = class { observe() {} disconnect() {} };
  vi.stubGlobal("ResizeObserver", Watch);
  vi.stubGlobal("MutationObserver", Watch);
  vi.stubGlobal("FileReader", class {
    result = "";
    onload: (() => void) | null = null;
    readAsDataURL(file: File) {
      void file.text().then((t) => {
        this.result = `data:image/png;base64,${btoa(t)}`;
        this.onload?.();
      });
    }
  });
  vi.stubGlobal("fetch", vi.fn(async (input: unknown, init?: { method?: string; body?: string }) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (method !== "GET") {
      sent.push({ method, url, body: init?.body ? JSON.parse(init.body) : null });
      if (refuse) return json(refuse.body, refuse.status);
    }
    if (method === "PUT") return json({ picture: { id: "f2", name: "new.png" } });
    if (method === "DELETE") return json({ picture: null });
    // The answer of a change of the GST fields names no picture.
    if (method === "PATCH") {
      const { picture: _picture, ...rest } = PRODUCT;
      void _picture;
      return json({ ...rest, gst_rate: "18", updated_at: "2027-03-10T11:00:00Z" });
    }
    if (url.includes("/prices")) return json({ prices: [], today: "2027-03-10" });
    return json({ products: [PRODUCT, OTHER], total: 2, total_at_least: null, offset: 0, limit: 50 });
  }));
});
afterEach(async () => {
  await act(async () => root?.unmount());
  root = undefined;
  while (miniDocument.body.firstChild) miniDocument.body.removeChild(miniDocument.body.firstChild);
  vi.unstubAllGlobals();
});

const settle = () => act(async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0)); });
const text = () => miniDocument.body.textContent;
const buttons = (label: string) => miniDocument.querySelectorAll("button").filter((b) => b.textContent.trim() === label);
const src = () => miniDocument.querySelectorAll("img").map((i) => i.getAttribute("src"));
async function press(label: string) {
  await act(() => buttons(label).at(-1)!.press());
  await settle();
}
/** The picker gives *file*, as the browser does. */
async function pick(file: File) {
  const input = miniDocument.querySelectorAll("input").find((i) => i.getAttribute("accept") === "image/png,image/jpeg")!;
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  await act(() => input.dispatchEvent(new MiniEvent("change", { bubbles: true })));
  await settle();
}
async function draw(gst: boolean) {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(() => root!.render(createElement(ProductsScreen, { gst })));
  await settle();
}

describe("OI-6b-5a: the picture of a product", () => {
  it("draws nothing of it off the flag", async () => {
    await draw(false);
    expect(text()).toContain("Prices of Kite printer");
    expect(text()).not.toContain("Picture of");
    expect(src()).toEqual([]);
  });

  it("shows the picture of the open product, and says when there is none", async () => {
    await draw(true);
    expect(src()).toEqual(["/api/crm/products/p1/picture?v=f1"]);
    expect(buttons("Replace")).toHaveLength(1);
    await press("KITE-2 · Kite filament");
    expect(text()).toContain("This product has no picture.");
    expect(src()).toEqual([]);
    expect(buttons("Remove")).toHaveLength(0);
    expect(buttons("Add a picture")).toHaveLength(1);
  });

  it("sends the file, and then reads the new one", async () => {
    await draw(true);
    await pick(new File(["abc"], "new.png", { type: "image/png" }));
    expect(sent).toEqual([{ method: "PUT", url: "/api/crm/products/p1/picture", body: { data: btoa("abc"), name: "new.png" } }]);
    expect(src()).toEqual(["/api/crm/products/p1/picture?v=f2"]);
    // The list holds it too: another product and back.
    await press("KITE-2 · Kite filament");
    await press("KITE-1 · Kite printer");
    expect(src()).toEqual(["/api/crm/products/p1/picture?v=f2"]);
  });

  it("asks first, and then removes it", async () => {
    await draw(true);
    await press("Remove");
    expect(sent).toEqual([]);
    expect(text()).toContain("This cannot be undone.");
    expect(focus.after?.current).toBeNull();
    await press("Remove picture");
    // The button "Remove" goes, so the focus goes to the card.
    expect(focus.after?.current).toBeTruthy();
    expect(sent).toEqual([{ method: "DELETE", url: "/api/crm/products/p1/picture", body: null }]);
    expect(text()).toContain("This product has no picture.");
  });

  it("says why a file is refused, and keeps the old picture", async () => {
    await draw(true);
    await pick(new File(["x"], "a.svg", { type: "image/svg+xml" }));
    expect(sent).toEqual([]);
    expect(miniDocument.querySelectorAll("p").some((p) => p.getAttribute("role") === "alert")).toBe(true);
    refuse = { status: 422, body: { detail: { code: "picture_invalid", message: "This picture could not be read." } } };
    await pick(new File(["abc"], "new.png", { type: "image/png" }));
    expect(text()).toContain("This picture could not be read.");
    expect(src()).toEqual(["/api/crm/products/p1/picture?v=f1"]);
  });

  it("keeps the picture when the GST rate changes", async () => {
    await draw(true);
    await press("Change");
    const code = miniDocument.querySelectorAll("input").find((i) => i.getAttribute("placeholder") === "8485")!;
    await act(() => code.enter("848510"));
    await act(() => miniDocument.querySelectorAll("form").find((f) => f.getAttribute("aria-label") === "Change the GST fields")!.dispatchEvent(new MiniEvent("submit")));
    await settle();
    expect(sent.map((s) => s.method)).toEqual(["PATCH"]);
    expect(src()).toEqual(["/api/crm/products/p1/picture?v=f1"]);
  });

  it("says that a picture did not load, and tries a new one", async () => {
    await draw(true);
    await act(() => miniDocument.querySelectorAll("img")[0].dispatchEvent(new MiniEvent("error")));
    expect(text()).toContain("This picture did not load.");
    expect(src()).toEqual([]);
    await pick(new File(["abc"], "new.png", { type: "image/png" }));
    expect(src()).toEqual(["/api/crm/products/p1/picture?v=f2"]);
  });
});
