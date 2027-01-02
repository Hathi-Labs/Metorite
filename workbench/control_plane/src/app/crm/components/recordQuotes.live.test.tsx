/**
 * The quotes of a deal, live (CRX 10g-2, task 7295). The real hook, the real store and the real
 * controls run on the small DOM, with a scripted gateway. All the values here are invented.
 *
 * Mutations, run by hand: draw `sumText` with no "Was" on a dirty form, and "old sums do not look
 * current" fails. Drop `holdQuote`, and "asks before the record closes" fails.
 */
import { MiniElement, MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { act as reactAct, createElement, useEffect, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import ts from "typescript";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const member = vi.hoisted(() => ({ email: "asha@example.com", organization: { id: "o1" }, capabilities: [] as string[] }));
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { ...member } }) }));
interface Shown { key?: string; variant?: string; title: string; action?: { label: string; onClick: () => void } }
let toasts: Map<string, Shown>;
const toastApi = {
  show: (t: Shown) => { toasts.set(t.key ?? t.title, t); return ""; },
  dismiss: (key: string) => { toasts.delete(key); },
};
vi.mock("@/components/ui/Toast", async (real) => ({ ...(await real<object>()), useToast: () => toastApi }));
// Base UI's dialog asks the DOM for more than the small one has. The words and the press stay.
vi.mock("@/components/ui/ConfirmDialog", () => ({
  default: (p: { open: boolean; title: string; subject: string; body: string; confirmLabel: string; onConfirm: () => void }) =>
    p.open
      ? createElement("div", null, p.title, p.subject, p.body, createElement("button", { onClick: p.onConfirm }, p.confirmLabel))
      : null,
}));

// The one dialog primitive has a focus trap, which the small DOM cannot run. A capture in a real browser checks it.
// This one keeps the control that the dialog names for the first focus.
const firstFocus = vi.hoisted(() => ({ on: undefined as unknown }));
/** The Escape key, or the cross of the dialog on the page. */
let closeModal: (() => void) | undefined;
type ModalProps = { open: boolean; onClose?: () => void; title: string; description: string; children: unknown; initialFocus?: () => unknown };
function DrawnModal(p: ModalProps) {
  useEffect(() => {
    closeModal = p.onClose;
  });
  useEffect(() => {
    firstFocus.on = p.initialFocus?.();
    // It asks once, as the real one does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return createElement("div", { "data-modal": "" }, p.title, p.description, p.children as never);
}
vi.mock("@/components/ui/Modal", () => ({ default: (p: ModalProps) => (p.open ? createElement(DrawnModal, p) : null) }));
vi.mock("./RecordPlaceMap", () => ({ default: () => null }));
const files = vi.hoisted(() => [] as string[]);
vi.mock("@/lib/export", async (real) => ({ ...(await real<object>()), saveBlob: (_: Blob, name: string) => files.push(name) }));
import { UndoProvider } from "@/components/UndoProvider";
import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";
import { answerLeave, askToLeave, mountQuestion, onUnsaved, questionOpen, takeBackLeave } from "@/lib/accountQuestion";
import { invalidate } from "@/lib/dataCache";
import { ADMIN_CAPABILITY } from "../lib/connect";
import { mayLeaveQuote, releaseQuote } from "../lib/quoteGuard";
import { BEFORE_DOWNLOAD, COMPANY_TERMS, DELETE_LEFT, DETAILS_LINK, FULL, MAKE_UNSURE, OPEN_FIELD_FIRST, OPTIONAL_GO, SAVE_FIRST, SAVE_AGAIN, SAVE_FOR_SUMS, SECTION_GOES, TAX_ON, TERMS_ADMIN, TERMS_HELP, type Quote } from "../lib/quotes";
import { MAKE_LEFT, NO_RIGHT, SAVE_UNSURE } from "../lib/quoteStore";
import { useQuotesFlag } from "../lib/useCrmMode";
import { CONNECTION_DROPPED } from "@/lib/failureWords";
import type { RecordTab } from "../lib/urlState";
import { fieldNow, keepField, partOf } from "../lib/quotePlace";
import { CHECK_WORDS, SAVE_AS, SAVE_TEMPLATE_FIRST, type Template } from "../lib/quoteTemplates";
import { useDealQuotes } from "../lib/useDealQuotes";
import QuoteEditor from "./QuoteEditor";
import RecordQuotes from "./RecordQuotes";
import RecordSheet from "./RecordSheet";
import RecordTags from "./RecordTags";

const NONE = { name: "", address: "", state_code: "", pin: "", gstin: "" };
const LINE = {
  id: "a", kind: "item" as const, product_id: "p1", sku: "KITE-1", name: "Kite printer", hsn_sac: "8485", unit: "NOS",
  gst_bp: 1800, qty: "3", price: "1250.50", price_day: "2027-03-10", old_price: false, discount_bp: 750, amount: "3470.14", needs_price: false,
};
const NOTE = { id: "n", kind: "note" as const, text: "Installation is included." };
const quote = (more: Partial<Quote> = {}): Quote => ({
  id: "q1", deal_id: "d1", number: null, version: 1, currency: "INR", quote_date: "2027-03-10", valid_until: "2027-04-09", issued_at: null, replaced_by: null, state: "priced",
  subtotal: "3470.14", item_count: 1, updated_by: "asha@example.com", updated_at: "2027-03-10T10:00:00+00:00",
  bill_to: NONE, ship_to: NONE, lines: [LINE, NOTE], ...more,
});
const NO_TAX = { off: false, reason: null, place_state: null, rows: [], amount: null, total: null };
const TAXED = {
  ...NO_TAX, place_state: "MH", amount: "624.62", total: "4094.76",
  rows: ["CGST", "SGST"].map((name) => ({ name, rate: "9", value: "3470.14", amount: "312.31" })),
};
const NEEDS = quote({ state: "needs_price", subtotal: null, lines: [{ ...LINE, price: null, price_day: null, amount: null, needs_price: true }] });

// A busy box draws the card slowly. A test that hangs still ends.
vi.setConfig({ testTimeout: 20_000, hookTimeout: 20_000 });

/** The number of the test that runs. A test that ran out of time goes on, in the page of the next one. */
let turn = 0;
/** The `act` that runs. The cleanup waits for it, because two of them break React. */
let running: Promise<void> = Promise.resolve();
/** `act` of React. A test that ran out of time stops here for good, so it presses nothing in the next test. */
async function act(work: () => Promise<unknown>) {
  const mine = turn;
  const run = (async () => { await reactAct(async () => { await work(); }); })();
  running = run.catch(() => {});
  await run;
  if (turn !== mine) await new Promise(() => {});
}

type Reply = { status: number; body: unknown } | Error;
let root: Root | undefined;
let list: Quote[];
let script: Reply[];
let sent: { method: string; url: string; body: Record<string, unknown> | null }[];
let answer: boolean;
let confirm: ReturnType<typeof vi.fn>;
/** The templates of the company. Each read of them answers at once, outside `sent` and `script`. */
let templates: { templates: Template[]; can_edit: boolean };
const PLAN: Template = { id: "t1", name: "Usual printer", item_count: 2, optional_count: 1, validity_days: 10, updated_at: "S1" };
let deal = 0;
let id: string;

/** True: the tests run in the whole card of the deal, with each flag of the CRM on. */
let full = false;
const PLACE = { country_code: "IN", state_code: "KA", state_name: "Karnataka", district: "Bengaluru Urban", city: "Whitefield", pin: "560066", lat: 12.97, lng: 77.75, precision: "pin", source: "pin" };
/** All that `page.tsx` gives the card, with each flag on. A test below reads that page, so no prop is left out. */
function cardProps(on: boolean, tab: RecordTab, onTab: (tab: RecordTab) => void) {
  const none = () => {};
  return {
    journey: true, tasks: true, map: true, quotes: on, onDelete: none, pipelineName: null, labels: null, places: new Map<string, number>(),
    entity: "deals" as const, id, tab, onTab, order: ["d0", id, "d999"], onStep: none, onClose: none,
    record: { id, name: "Showroom", currency: "INR", status_id: "s1", place: PLACE, touch: { came_from: "Web form: Showroom", latest: "Web form: Fair", latest_at: "2027-03-01T00:00:00Z" } },
    statuses: [], timeline: [], dealContacts: [], saving: false,
    tags: createElement(RecordTags, { key: `tags:${id}`, entity: "deals", id, all: [], onChanged: none }),
    onPatch: none, onMoveStatus: none, onLog: none, onToggleTask: none, onConvert: none, onSetPrimary: none, onDetach: none, onOpenContact: none,
    onNearby: none, related: undefined, callRequest: 0, onOpenRelated: none, onRetryRelated: none, onViewAll: none,
  };
}
function Card({ on }: { on: boolean }) {
  const [tab, setTab] = useState<RecordTab>("overview");
  return createElement(RecordSheet, cardProps(on, tab, setTab));
}
/** The reads of the other parts of the card. No test here asks for them. */
function otherRead(url: string): unknown {
  if (/\/tasks$/.test(url)) return { available: true, rows: [], has_more: false };
  if (/\/journey/.test(url)) return { lead: null, deal: null, items: [] };
  if (/\/tags/.test(url)) return { tags: [] };
  if (/\/fields\//.test(url)) return [];
  return undefined;
}
function Host({ on = true }: { on?: boolean }) {
  return createElement(full ? Card : Alone, { on });
}
function Alone({ on }: { on: boolean }) {
  const quotes = useDealQuotes(id, on);
  if (!quotes) return null;
  return quotes.state.openId !== null
    ? createElement(QuoteEditor, { quotes })
    : createElement(RecordQuotes, { key: id, quotes, currency: "INR" });
}
/** The page: the flag comes from the read of the mode, as in `page.tsx`. */
function FlagHost() {
  return createElement(Host, { on: useQuotesFlag() });
}
let mode: Reply;
/** Safari gives a pressed button no focus, so the page has it. */
let safari = false;
/** The next answers wait for this. */
let held: Promise<void> | null = null;
let said: ReturnType<typeof vi.spyOn>;
const settle = (ms = 0) => act(async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, ms)); });
const count = (mark: string) => miniDocument.querySelectorAll(`[${mark}]`).length;
const text = () => miniDocument.body.textContent;
const button = (label: string) =>
  miniDocument.querySelectorAll("button").filter((b) => (b.getAttribute("aria-label") ?? b.textContent.trim()) === label).at(-1);
const field = (label: string) => miniDocument.querySelectorAll("input").find((i) => i.getAttribute("aria-label") === label)!;
async function press(label: string) {
  await act(async () => button(label)!.press());
  await settle();
}
const type = (label: string, value: string) => act(async () => field(label).enter(value));
async function draw(on = true, what: Parameters<typeof createElement>[0] = Host) {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root!.render(createElement(UndoProvider, null, createElement(what as typeof Host, { on }))));
  await settle();
}
/** The page reads the mode again, as it does at a focus of the window. */
async function readModeAgain() {
  const reads = () => sent.filter((s) => s.url.endsWith("/mode")).length;
  const before = reads();
  await act(async () => invalidate("crm:mode"));
  await settle(60);
  expect(reads()).toBeGreaterThan(before);
}
/** Another deal under the open sheet, as `j` and `k` do. */
async function nextDeal() {
  id = `d${++deal}`;
  await act(async () => root!.render(createElement(UndoProvider, null, createElement(Host, { on: true }))));
  await settle();
}
async function openQuote(q = quote(), what?: typeof FlagHost) {
  list = [q];
  await draw(true, what);
  script.push({ status: 200, body: q });
  await act(async () => miniDocument.querySelector('[data-quote-row="q1"]')!.press());
  await settle();
  sent = [];
}
/** A button that ends the account asks. The dialog gets the same answer as `confirm`. True when the act may run. */
async function accountGoes(): Promise<boolean> {
  const asked = askToLeave();
  if (questionOpen()) answerLeave(confirm());
  return asked;
}
/** The dialog of the shell is on the page. */
let offQuestion = () => {};
/** The card closes, and the member opens a quote of the deal *of* in a new one. */
async function reopen(of: string) {
  await act(async () => root!.unmount());
  id = of;
  await openQuote();
}
function reloadAsks(): boolean {
  const event = new MiniEvent("beforeunload");
  (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(event, false);
  return event.defaultPrevented;
}

beforeEach(() => {
  id = `d${++deal}`;
  member.capabilities = [];
  templates = { templates: [], can_edit: false };
  list = [];
  script = [];
  sent = [];
  toasts = new Map();
  files.length = 0;
  mode = { status: 200, body: { mode: "native", quotes: true } };
  answer = true;
  said = vi.spyOn(console, "error");
  safari = false;
  held = null;
  confirm = vi.fn(() => answer);
  (window as unknown as { confirm: unknown }).confirm = confirm;
  offQuestion = mountQuestion();
  const Watch = class { observe() {} disconnect() {} };
  vi.stubGlobal("ResizeObserver", Watch);
  vi.stubGlobal("MutationObserver", Watch);
  vi.stubGlobal("getComputedStyle", () => ({ fontSize: "16px", getPropertyValue: () => "" }));
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const other = full && method === "GET" ? otherRead(url) : undefined;
    if (other !== undefined) return new Response(JSON.stringify(other), { status: 200 });
    if (method === "GET" && url.endsWith("/quote-templates")) return new Response(JSON.stringify(templates), { status: 200 });
    sent.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : null });
    if (method === "GET" && /\/deals\/[^/]+\/quotes$/.test(url)) return new Response(JSON.stringify({ quotes: list }), { status: 200 });
    const next = url.endsWith("/crm/mode") ? mode : script.shift();
    if (!next) throw new Error(`no reply is scripted for ${method} ${url}`);
    if (held) await held;
    if (next instanceof Error) throw next;
    if (next.body === "%PDF") return new Response("%PDF", { headers: { "content-type": "application/pdf" } });
    return new Response(next.status === 204 ? null : JSON.stringify(next.body), { status: next.status });
  });
});
afterEach(async () => {
  turn++;
  const wrong: unknown[] = [];
  // Each step runs, also when the step before it fails or the test ran out of time.
  const step = async (work: () => unknown) => {
    try { await work(); } catch (error) { wrong.push(error); }
  };
  await step(() => running);
  // Two parts of the card with one key: React keeps old copies of one of them on the screen.
  const clash = said.mock.calls.filter((c: unknown[]) => String(c[0]).includes("same key"));
  await step(() => reactAct(async () => root?.unmount()));
  root = undefined;
  await step(() => { while (miniDocument.body.firstChild) miniDocument.body.removeChild(miniDocument.body.firstChild); });
  await step(releaseQuote);
  await step(resetAccountLeft);
  await step(() => offQuestion());
  await step(takeBackLeave);
  await step(() => invalidate("crm:"));
  await step(() => vi.unstubAllGlobals());
  await step(() => vi.restoreAllMocks());
  expect(wrong).toEqual([]);
  expect(clash).toEqual([]);
});

describe.each([["alone", false], ["in the card of the deal, with every flag on", true]])("the quotes %s", (_, whole) => {
beforeEach(() => {
  full = whole;
});

it("draws nothing and sends nothing off the flag", async () => {
  await draw(false);
  await settle();
  expect(full ? count("data-record-quotes") : text()).toEqual(full ? 0 : "");
  expect(sent).toEqual([]);
});

it("shows each tax and the total, and the tick takes the sum away", async () => {
  await openQuote(quote({ tax: TAXED }));
  expect(text()).toMatch(/CGST 9% on .*3,470\.14.*312\.31.*SGST 9%.*Total.*4,094\.76/);
  expect(text()).not.toContain("Tax as applicable");
  const sum = (label: string) => miniDocument.querySelectorAll("span").find((s) => s.textContent === label)!.parentNode!.textContent;
  expect(sum("Total")).toMatch(/4,094\.76/);
  const look = (amount: RegExp) => miniDocument.querySelectorAll("span").find((s) => amount.test(s.textContent))!.getAttribute("class");
  expect([look(/^₹\s?4,094\.76$/), look(/^₹\s?3,470\.14$/)].map((c) => c!.includes("font-semibold"))).toEqual([true, false]);
  const tick = () => miniDocument.querySelectorAll("input").find((i) => i.getAttribute("type") === "checkbox")!;
  expect(tick().closest("label")!.textContent).toContain(TAX_ON);
  await act(async () => tick().press());
  expect(text()).toMatch(/TotalWas .*4,094\.76/);
  expect(text()).toContain(SAVE_FOR_SUMS);
  script.push({ status: 200, body: quote({ tax: { ...NO_TAX, off: true, reason: "off" }, updated_at: "T2" }) });
  await press("Save quote");
  expect(sent.find((s) => s.method === "PUT")!.body).toMatchObject({ tax_off: true });
  expect(text()).toContain("Tax as applicable");
  expect(text()).toContain("The GST is turned off on this quote.");
  expect(text()).not.toContain("4,094.76");
});

it("names no tax and sends no tax choice while the gateway keeps none", async () => {
  await openQuote();
  expect(text()).toContain("Tax as applicable");
  expect(text()).not.toContain(TAX_ON);
  await type("Quantity of Kite printer, in NOS", "4");
  script.push({ status: 200, body: quote({ updated_at: "T2" }) });
  await press("Save quote");
  expect(sent.find((s) => s.method === "PUT")!.body).not.toHaveProperty("tax_off");
});

it("saves the same quote again after a change of the GST settings", async () => {
  await openQuote(quote({ tax: TAXED }));
  script.push({ status: 409, body: { detail: { code: "quote_tax_changed", message: "The GST settings changed.", field: null } } });
  await press("Download");
  expect(text()).toContain("The GST settings changed.");
  script.push({ status: 200, body: quote({ tax: { ...TAXED, total: "3883.10" }, updated_at: "T2" }) });
  await press(SAVE_AGAIN);
  expect(sent.filter((s) => s.method === "PUT")).toHaveLength(1);
  expect(text()).toContain("3,883.10");
  expect(text()).not.toContain("The GST settings changed.");
  expect(button(SAVE_AGAIN)).toBeUndefined();
});

it("works the GST out with one press, after an admin turned it on", async () => {
  await openQuote(quote({ tax: { ...NO_TAX, reason: "no_seller" } }));
  expect(button("Save quote")!.disabled).toBe(true);
  script.push({ status: 200, body: quote({ tax: TAXED, updated_at: "T2" }) });
  await press(SAVE_AGAIN);
  expect(sent.filter((s) => s.method === "PUT")).toHaveLength(1);
  expect(text()).toMatch(/Total.*4,094\.76/);
  expect(button(SAVE_AGAIN)).toBeUndefined();
});

it("has no tick on a quote that is not in INR", async () => {
  await openQuote(quote({ currency: "USD", tax: { ...NO_TAX, reason: "other_currency" } }));
  expect(text()).toContain("The GST works for a quote in INR only.");
  expect(text()).not.toContain(TAX_ON);
});

it("offers no second save for a downloaded quote, and no tick", async () => {
  await openQuote(quote({ tax: TAXED, issued_at: "2027-03-11T10:00:00+00:00" }));
  expect(text()).toMatch(/Total.*4,094\.76/);
  expect(text()).not.toContain(TAX_ON);
  script.push({ status: 409, body: { detail: { code: "quote_tax_changed", message: "Make the next version.", field: null } } });
  await press("Download");
  expect(text()).toContain("Make the next version.");
  expect(button(SAVE_AGAIN)).toBeUndefined();
});

it("says in the list that a sum holds the tax", async () => {
  list = [quote({ tax: TAXED }), quote({ id: "q2", version: 2, tax: { ...NO_TAX, reason: "no_place" } })];
  await draw();
  const rows = ["q1", "q2"].map((q) => miniDocument.querySelector(`[data-quote-row="${q}"]`)!.textContent);
  expect(rows[0]).toMatch(/4,094\.76 with tax/);
  expect(rows[1]).toContain("3,470.14");
  expect(rows[1]).not.toContain("with tax");
});

it("makes one quote for a double press, and opens it", async () => {
  await draw();
  expect(text()).toContain("No quotes yet.");
  script.push({ status: 201, body: quote({ lines: [], state: "empty", subtotal: null }) });
  const make = button("Make a quote")!;
  await act(async () => { make.press(); make.press(); });
  await settle();
  expect(sent.filter((s) => s.method === "POST")).toHaveLength(1);
  expect(sent.find((s) => s.method === "POST")!.body).not.toHaveProperty("valid_until");
  expect(text()).toContain("Quote, version 1");
  expect(text()).toContain("No products yet");
  expect(text()).toContain("Tax as applicable");
  expect(text()).not.toMatch(/₹\s?0/);
});

it("after a lost answer, offers only Try again, and claims nothing", async () => {
  await draw();
  script.push(new TypeError("Failed to fetch"), { status: 200, body: quote() });
  await press("Make a quote");
  expect(text()).toContain(MAKE_UNSURE);
  expect(button("Make a quote")).toBeUndefined();
  expect(toasts.size).toBe(0);
  await press("Try again");
  const posts = sent.filter((s) => s.method === "POST");
  expect(posts).toHaveLength(2);
  expect(posts[1].body).toEqual(posts[0].body);
  expect(text()).toContain("Quote, version 1");
});

it("shows each sum of the gateway, and old sums do not look current", async () => {
  await openQuote();
  expect(text()).toMatch(/Sum₹\s?3,470\.14/);
  expect(text()).toMatch(/Subtotal₹\s?3,470\.14/);
  expect(text()).not.toContain(SAVE_FOR_SUMS);
  expect(button("Save quote")!.hasAttribute("disabled")).toBe(true);
  await type("Quantity of Kite printer, in NOS", "4");
  expect(text()).toMatch(/SumWas ₹\s?3,470\.14/);
  expect(text()).toMatch(/SubtotalWas ₹\s?3,470\.14/);
  expect(text()).toContain(SAVE_FOR_SUMS);
  script.push({ status: 200, body: quote({ subtotal: "4626.85", lines: [{ ...LINE, qty: "4", amount: "4626.85" }, NOTE] }) });
  await press("Save quote");
  expect(text()).toMatch(/Subtotal₹\s?4,626\.85/);
  expect(text()).not.toContain("Was ");
});

it("says Needs a price, waits with the subtotal, and never shows 0", async () => {
  await openQuote(NEEDS);
  expect(text()).toContain("Needs a price.");
  expect(text()).toContain("SubtotalWaits for a price");
  expect(text()).not.toMatch(/₹\s?0/);
  const link = miniDocument.querySelectorAll("a").find((a) => a.textContent === "Products")!;
  expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual(["/crm?tab=products", "_blank"]);
  await press("Use today's price for Kite printer");
  expect(text()).toContain("Today's price, name, SKU, HSN, GST rate and unit come in when you save.");
  expect(text()).toContain("SubtotalAfter you save");
  script.push({ status: 422, body: { detail: { code: "no_price_today", message: "This product has no price in INR today.", field: "lines.0" } } });
  await press("Save quote");
  expect((sent[0].body!.lines as { use_today_price: boolean }[])[0].use_today_price).toBe(true);
  expect(text()).toContain("This product has no price in INR today.");
  expect(miniDocument.activeElement.textContent).toBe("This product has no price in INR today.");
});

it("puts a refused discount at its field, and the focus in it", async () => {
  await openQuote();
  const name = "Discount on Kite printer, in percent";
  await type(name, "25");
  script.push({ status: 422, body: { detail: { code: "discount_needs_approval", message: "Ask an admin for a discount over 10%.", field: "lines.0.discount_bp" } } });
  await press("Save quote");
  expect(text()).toContain("Ask an admin for a discount over 10%.");
  expect([field(name).getAttribute("aria-invalid"), field(name).value]).toEqual(["true", "25"]);
  expect(miniDocument.activeElement).toBe(field(name));
});

it("a save with a lost answer claims no success, and keeps the text", async () => {
  await openQuote();
  await type("Quantity of Kite printer, in NOS", "4");
  script.push(new TypeError("Failed to fetch"));
  await press("Save quote");
  expect(text()).toContain(SAVE_UNSURE);
  expect(text()).toContain("Unsaved");
  expect(field("Quantity of Kite printer, in NOS").value).toBe("4");
  expect(button("Try again")).toBeDefined();
});

it("lets the member choose after a 409, and takes the choice back", async () => {
  await openQuote();
  await type("Quantity of Kite printer, in NOS", "4");
  const theirs = quote({ updated_by: "ravi@example.com", updated_at: "2027-03-10T11:00:00+00:00", lines: [{ ...LINE, qty: "9" }] });
  script.push({ status: 409, body: { detail: { code: "quote_changed", message: "x", field: null } } }, { status: 200, body: theirs });
  await press("Save quote");
  expect(text()).toContain("ravi@example.com saved it on");
  expect(miniDocument.activeElement.getAttribute("data-quote-conflict")).toBe("");
  await press("Use the saved version");
  expect(field("Quantity of Kite printer, in NOS").value).toBe("9");
  await act(async () => [...toasts.values()].at(-1)!.action!.onClick());
  await settle();
  expect(field("Quantity of Kite printer, in NOS").value).toBe("4");
  script.push({ status: 200, body: quote({ lines: [{ ...LINE, qty: "4" }, NOTE] }) });
  await press("Keep what I typed and save");
  expect(sent.at(-1)!.method === "PUT" ? sent.at(-1)!.body!.updated_at : sent.at(-2)!.body!.updated_at).toBe(theirs.updated_at);
  expect(text()).not.toContain("Somebody else changed this quote");
});

it("takes today's price back with Cancel", async () => {
  await openQuote();
  await press("Use today's price for Kite printer");
  expect(text()).toContain("Unsaved");
  await press("Do not use today's price for Kite printer");
  expect(text()).not.toContain("Today's price, name, SKU, HSN, GST rate and unit come in when you save.");
  expect(text()).not.toContain("Unsaved");
});

it("keeps the focus in the save bar after a save, and says the result", async () => {
  await openQuote();
  const mark = () => miniDocument.querySelector("[data-save-mark]")!;
  await type("Quantity of Kite printer, in NOS", "4");
  script.push({ status: 200, body: quote({ updated_at: "T2", lines: [{ ...LINE, qty: "4" }, NOTE] }) });
  await press("Save quote");
  expect(miniDocument.activeElement).toBe(mark());
  expect(mark().querySelector('[role="status"]')!.textContent).toBe("Saved ✓");
  // "Keep what I typed" goes away with its box.
  await type("Quantity of Kite printer, in NOS", "5");
  const theirs = quote({ updated_by: "ravi@example.com", updated_at: "T3" });
  script.push({ status: 409, body: { detail: { code: "quote_changed", message: "x", field: null } } }, { status: 200, body: theirs });
  await press("Save quote");
  expect(miniDocument.activeElement.getAttribute("data-quote-conflict")).toBe("");
  script.push({ status: 200, body: quote({ updated_at: "T4", lines: [{ ...LINE, qty: "5" }, NOTE] }) });
  await press("Keep what I typed and save");
  expect(miniDocument.activeElement).toBe(mark());
  expect(mark().querySelector('[role="status"]')!.textContent).toBe("Saved ✓");
});

it("moves a line with the keys, keeps the focus on it, and says it", async () => {
  await openQuote();
  await press("Move Kite printer down");
  const rows = miniDocument.querySelectorAll("li").map((l) => l.textContent);
  expect(rows[0]).toContain("Note");
  expect(rows[1]).toContain("Kite printer");
  // The last place turns "down" off, so the focus goes to "up".
  expect(miniDocument.activeElement.getAttribute("aria-label")).toBe("Move Kite printer up");
  expect(miniDocument.querySelectorAll('[role="status"]').map((s) => s.textContent).join()).toContain("Moved to line 2 of 2.");
});

const QTY = "Quantity of Kite printer, in NOS";
const PIN = '[id="quote-bill_to-pin"]';
const THEIRS = quote({ updated_by: "ravi@example.com", updated_at: "2027-03-10T11:00:00+00:00", lines: [{ ...LINE, qty: "9" }] });
const CHANGED_409: Reply = { status: 409, body: { detail: { code: "quote_changed", message: "x", field: null } } };
/** Each scroll of the form, with the words of the save bar at that moment. */
function watchScroll() {
  const seen: { on: MiniElement; bar: string }[] = [];
  const spy = vi.spyOn(MiniElement.prototype, "scrollIntoView").mockImplementation(function (this: MiniElement) {
    seen.push({ on: this, bar: miniDocument.querySelector("[data-save-mark]")?.textContent ?? "" });
  });
  return { seen, stop: () => spy.mockRestore() };
}
/** Press Save, and hold the answer. The result lets it come. */
async function saveAndWait(...replies: Reply[]) {
  let go = () => {};
  held = new Promise((done) => (go = done));
  script.push(...replies);
  await press("Save quote");
  return async () => {
    held = null;
    await act(async () => go());
    await settle(80);
  };
}

it("brings the words of a refused save into view, while the focus waits at Save", async () => {
  await openQuote();
  await type(QTY, "4");
  const scroll = watchScroll();
  script.push({ status: 403, body: {} });
  await press("Save quote");
  scroll.stop();
  expect(scroll.seen.map((s) => s.bar)).toEqual([expect.stringContaining(NO_RIGHT)]);
});

it.each<[string, Reply[], string]>([
  ["422 on a field", [{ status: 422, body: { detail: { code: "x", message: "Write a quantity over 0.", field: "lines.0.qty" } } }], "Write a quantity over 0."],
  ["409", [CHANGED_409, { status: 200, body: THEIRS }], "ravi@example.com saved it on"],
  ["401", [{ status: 401, body: {} }], "You are signed out"],
  ["403", [{ status: 403, body: {} }], NO_RIGHT],
  ["404", [{ status: 404, body: {} }], "is not in your CRM now"],
  ["500", [{ status: 500, body: { detail: { code: "x", message: "" } } }], "Not saved."],
  ["lost answer", [new TypeError("Failed to fetch")], SAVE_UNSURE],
  ["save", [{ status: 200, body: quote({ lines: [{ ...LINE, qty: "0" }, NOTE] }) }], "Saved"],
])("a late %s moves neither the focus nor the view of a member who types on", async (name, replies, words) => {
  await openQuote();
  await type(QTY, "0");
  const come = await saveAndWait(...replies);
  const pin = miniDocument.querySelector(PIN)!;
  await act(async () => { pin.focus(); pin.enter("41100"); });
  const scroll = watchScroll();
  await come();
  scroll.stop();
  expect(scroll.seen).toEqual([]);
  expect(miniDocument.activeElement).toBe(pin);
  expect(text()).toContain(words);
  // The save bar is on the screen and says it, so no toast says it again.
  expect([...toasts.values()].filter((t) => t.action?.label === "Show the problem")).toEqual([]);
  // The next digit goes where the member types, and the refused field keeps its mark and its value.
  await act(async () => (miniDocument.activeElement as MiniElement).enter("411002"));
  expect([field(QTY).value, pin.value]).toEqual(["0", "411002"]);
  expect(field(QTY).getAttribute("aria-invalid")).toBe(name === "422 on a field" ? "true" : null);
  if (name === "422 on a field") {
    expect(miniDocument.querySelectorAll('[role="status"]').some((e) => e.textContent.includes("Not saved. Write a quantity over 0."))).toBe(true);
    await press("Show the problem");
    expect(miniDocument.activeElement).toBe(field(QTY));
    await act(async () => pin.focus());
  }
  script.push({ status: 200, body: quote() });
  await press(name === "409" ? "Keep what I typed and save" : "Save quote");
  const body = sent.filter((s) => s.method === "PUT").at(-1)!.body as { lines: { qty: string }[]; bill_to: { pin: string } };
  expect([body.lines[0].qty, body.bill_to.pin]).toEqual(["0", "411002"]);
});

it("says a problem that is off the screen in a toast, with the way to it", async () => {
  await openQuote();
  await type(QTY, "0");
  const come = await saveAndWait({ status: 422, body: { detail: { code: "x", message: "Write a quantity over 0.", field: "lines.0.qty" } } });
  await act(async () => miniDocument.querySelector(PIN)!.focus());
  const low = vi.spyOn(MiniElement.prototype, "getBoundingClientRect").mockReturnValue({ left: 0, right: 100, width: 100, height: 20, top: 1000, bottom: 1020 });
  await come();
  low.mockRestore();
  const toast = [...toasts.values()].find((t) => t.action?.label === "Show the problem")!;
  expect(toast.title).toBe("Not saved. Write a quantity over 0.");
  await act(async () => toast.action!.onClick());
  expect(miniDocument.activeElement).toBe(field(QTY));
});

/** A layout for the form: each line is 100 high, and *view* scrolls. The box of a 409 can change *view*. */
function layout(view: () => MiniElement, tall = () => 300, ask = 0) {
  vi.stubGlobal("getComputedStyle", (el: MiniElement) => ({ fontSize: "16px", overflowY: el === view() ? "auto" : "visible", getPropertyValue: () => (ask ? `${ask}px` : "") }));
  return vi.spyOn(MiniElement.prototype, "getBoundingClientRect").mockImplementation(function (this: MiniElement) {
    const all = miniDocument.querySelectorAll("[data-line]");
    const line = this.closest("[data-line]");
    const at = line ? all.indexOf(line) * 100 - view().scrollTop : this === view() ? 0 : (/^quote-(date|until)$/.test(this.id) ? -100 : 5000) - view().scrollTop;
    const height = this === view() ? tall() : line === this ? 100 : 20;
    return { left: 0, right: 100, width: 100, height, top: at, bottom: at + height };
  });
}
/** Longer than the 300 of the form, and no longer: each line costs time in each draw. */
const MANY = Array.from({ length: 8 }, (_, n) => ({ ...LINE, id: `l${n}`, name: `Part ${n}` }));
const form = () => miniDocument.querySelector("[data-quote-title]")!.closest("[data-quote-form]")!;
const page = () => miniDocument.querySelector("[data-quote-editor]")!;
const lineTop = (n: number) => miniDocument.querySelector(`[data-line-id="l${n}"]`)?.getBoundingClientRect().top;

it.each([
  ["Use the saved version", "one scroller while the box shows"], ["Keep what I typed and save", "one scroller while the box shows"],
  ["Use the saved version", "one scroller"], ["Keep what I typed and save", "one scroller"],
  ["Use the saved version", "two scrollers"], ["Keep what I typed and save", "two scrollers"],
])("%s gives the old place in a long quote back, with %s", async (choice, how) => {
  await openQuote(quote({ lines: MANY }));
  const one = () => how === "one scroller" || (how !== "two scrollers" && miniDocument.querySelector("[data-quote-conflict]") !== null);
  const rects = layout(() => (one() ? page() : form()));
  const own = field("Quantity of Part 6, in NOS");
  // The small DOM tells nobody of a focus, and a browser does.
  await act(async () => { own.focus(); own.dispatchEvent(new MiniEvent("focusin")); });
  await act(async () => own.enter("7"));
  (one() ? page() : form()).scrollTop = one() ? 4900 : 550;
  script.push(CHANGED_409, { status: 200, body: quote({ updated_by: "ravi@example.com", lines: MANY }) });
  await press("Save quote");
  if (one()) page().scrollTop = 5000;
  if (how === "one scroller while the box shows") form().scrollTop = 0;
  script.push({ status: 200, body: quote({ lines: MANY }) });
  await press(choice);
  // In one scroller the member had to go to the foot for Save, so the line of the last edit comes back.
  expect(how === "one scroller" ? lineTop(6) : lineTop(5)).toBe(how === "one scroller" ? 100 : -50);
  const on = miniDocument.activeElement;
  if (choice.startsWith("Keep")) expect(on.hasAttribute("data-save-mark")).toBe(true);
  else expect(on.getAttribute("data-line-id")).toBe(how === "one scroller" ? "l6" : "l5");
  rects.mockRestore();
});

it.each([
  ["the smaller form", 0, 474, 126], ["the Ask bar", 74, 548, 52],
])("a field that would go under %s moves up, and no more than that", async (_, ask, scrolled, top) => {
  await openQuote(quote({ lines: MANY }));
  const boxed = () => miniDocument.querySelector("[data-quote-conflict]") !== null;
  const rects = layout(form, () => (boxed() ? 150 : 400), ask);
  await type("Quantity of Part 1, in NOS", "7");
  const come = await saveAndWait(CHANGED_409, { status: 200, body: quote({ updated_by: "ravi@example.com", lines: MANY }) });
  const own = field("Quantity of Part 6, in NOS");
  form().scrollTop = 350;
  await act(async () => own.focus());
  await come();
  expect([form().scrollTop, own.getBoundingClientRect().top]).toEqual([scrolled, top]);
  rects.mockRestore();
});

it("an open list of a field keeps the place of the form too", async () => {
  await openQuote(quote({ lines: MANY }));
  const boxed = () => miniDocument.querySelector("[data-quote-conflict]") !== null;
  const rects = layout(() => (boxed() ? page() : form()));
  await type("Quantity of Part 1, in NOS", "7");
  const come = await saveAndWait(CHANGED_409, { status: 200, body: quote({ updated_by: "ravi@example.com", lines: MANY }) });
  form().scrollTop = 4900;
  const state = miniDocument.querySelector('[id="quote-bill_to-state_code"]')!;
  await act(async () => state.press());
  await settle();
  // The list draws at the end of the page, and its filter has the focus.
  const filter = miniDocument.querySelectorAll("input").find((i) => i.getAttribute("aria-controls") === state.getAttribute("aria-controls"))!;
  filter.focus();
  await act(async () => { filter.dispatchEvent(new MiniEvent("focusin")); });
  expect(form().contains(filter)).toBe(false);
  await come();
  expect([page().scrollTop, state.getBoundingClientRect().top, miniDocument.activeElement === filter]).toEqual([4900, 100, true]);
  // Work in the list under the box makes that field the last place, so "Keep" comes back to it.
  await act(async () => { filter.dispatchEvent(new MiniEvent("focusin")); });
  miniDocument.activeElement.blur();
  page().scrollTop = 9000;
  script.push({ status: 200, body: quote({ lines: MANY }) });
  await press("Keep what I typed and save");
  expect(state.getBoundingClientRect().top).toBe(140);
  rects.mockRestore();
});

it("work under the box of a 409 is the newer place", async () => {
  await openQuote(quote({ lines: MANY }));
  const boxed = () => miniDocument.querySelector("[data-quote-conflict]") !== null;
  const rects = layout(() => (boxed() ? page() : form()));
  form().scrollTop = 550;
  await type("Quantity of Part 6, in NOS", "7");
  script.push(CHANGED_409, { status: 200, body: quote({ updated_by: "ravi@example.com", lines: MANY }) });
  await press("Save quote");
  const own = field("Quantity of Part 2, in NOS");
  await act(async () => { own.focus(); own.dispatchEvent(new MiniEvent("focusin")); });
  miniDocument.activeElement.blur();
  script.push({ status: 200, body: quote({ lines: MANY }) });
  await press("Keep what I typed and save");
  expect([lineTop(2), lineTop(5)]).toEqual([100, 400]);
  rects.mockRestore();
});

it("goes to the title when the saved version does not have the line", async () => {
  await openQuote(quote({ lines: MANY }));
  const rects = layout(form);
  form().scrollTop = 550;
  await type("Quantity of Part 6, in NOS", "7");
  script.push(CHANGED_409, { status: 200, body: quote({ updated_by: "ravi@example.com", lines: MANY.slice(0, 5) }) });
  await press("Save quote");
  await press("Use the saved version");
  expect(miniDocument.activeElement.hasAttribute("data-quote-title")).toBe(true);
  rects.mockRestore();
});

it("keeps the field of a member who types on in its place, when the box of a 409 changes the scroller", async () => {
  await openQuote(quote({ lines: MANY }));
  const boxed = () => miniDocument.querySelector("[data-quote-conflict]") !== null;
  const rects = layout(() => (boxed() ? page() : form()));
  await type("Quantity of Part 1, in NOS", "7");
  const come = await saveAndWait(CHANGED_409, { status: 200, body: quote({ updated_by: "ravi@example.com", lines: MANY }) });
  const own = field("Quantity of Part 6, in NOS");
  form().scrollTop = 550;
  await act(async () => own.focus());
  await come();
  expect(boxed()).toBe(true);
  expect([page().scrollTop, own.getBoundingClientRect().top, miniDocument.activeElement === own]).toEqual([550, 50, true]);
  rects.mockRestore();
});

it("brings the box of a 409 into view again, after the room above the Ask bar came", async () => {
  await openQuote();
  await type("Quantity of Kite printer, in NOS", "4");
  const seen: MiniElement[] = [];
  const scroll = vi.spyOn(MiniElement.prototype, "scrollIntoView").mockImplementation(function (this: MiniElement) { seen.push(this); });
  script.push({ status: 409, body: { detail: { code: "quote_changed", message: "x", field: null } } }, { status: 200, body: quote({ updated_by: "ravi@example.com", updated_at: "2027-03-10T11:00:00+00:00", lines: [{ ...LINE, qty: "9" }] }) });
  await press("Save quote");
  await settle(80);
  scroll.mockRestore();
  expect(seen.map((e) => e.hasAttribute("data-quote-conflict"))).toEqual([true]);
});

describe("an optional product", () => {
  const EXTRA = { ...LINE, id: "x", name: "Installation", optional: true };
  const SECTION = { id: "s", kind: "section" as const, text: "Extras" };
  const rows = () => miniDocument.querySelectorAll("[data-line]").map((l) => l.getAttribute("data-line-id"));

  it("keeps its place with a mark, and the focus stays on its button", async () => {
    await openQuote(quote({ optional_count: 0 }));
    expect(text()).not.toContain(OPTIONAL_GO);
    await act(async () => button("Make Kite printer optional")!.focus());
    await press("Make Kite printer optional");
    expect(rows()).toEqual(["a", "n"]);
    for (const words of [OPTIONAL_GO, "Kite printerOptional", SAVE_FOR_SUMS]) expect(text()).toContain(words);
    expect(miniDocument.activeElement.getAttribute("aria-label")).toBe("Add Kite printer to the quote");
    await press("Add Kite printer to the quote");
    for (const words of [OPTIONAL_GO, SAVE_FOR_SUMS]) expect(text()).not.toContain(words);
  });

  it("with no other product in its section says where the section goes", async () => {
    await openQuote(quote({ optional_count: 1, lines: [LINE, SECTION, EXTRA] }));
    expect(text()).toContain(SECTION_GOES);
    await press("Move Kite printer down");
    expect([rows(), text().includes(SECTION_GOES)]).toEqual([["s", "a", "x"], false]);
  });

  it("shows no act to a member whose gateway does not know it", async () => {
    await openQuote();
    expect(button("Make Kite printer optional")).toBeUndefined();
  });

  it("stands apart on a quote that does not change, with its section", async () => {
    await openQuote(quote({ issued_at: WHEN, optional_count: 1, lines: [LINE, SECTION, EXTRA] }));
    expect(miniDocument.querySelector('[aria-labelledby="quote-lines"]')!.textContent).not.toContain("Extras");
    expect(miniDocument.querySelector('[aria-labelledby="quote-optional"]')!.textContent).toContain("Extras");
  });
});

describe("the own words of a quote", () => {
  const TERMS = { payment_terms: "Half now.\nHalf later.", delivery_terms: "", warranty: "" };
  const words = () => miniDocument.querySelector('[aria-labelledby="quote-terms"]');
  const box = (name: string) => miniDocument.querySelector(`[id="quote-terms-${name}"]`);

  it("an admin edits them, and the save sends them", async () => {
    member.capabilities = [ADMIN_CAPABILITY];
    await openQuote(quote({ terms: TERMS }));
    expect(words()!.textContent).toContain(TERMS_HELP);
    await act(async () => box("warranty")!.enter("One year"));
    expect(text()).toContain("Unsaved");
    script.push({ status: 200, body: quote({ terms: { ...TERMS, warranty: "One year" }, updated_at: "T2" }) });
    await press("Save quote");
    expect(sent.find((s) => s.method === "PUT")!.body!.terms).toEqual({ ...TERMS, warranty: "One year" });
  });

  it("another member reads them, and sees why there is no box", async () => {
    await openQuote(quote({ terms: TERMS }));
    expect(box("payment_terms")).toBeNull();
    for (const part of [TERMS_ADMIN, TERMS.payment_terms, `Warranty${COMPANY_TERMS}`]) expect(words()!.textContent).toContain(part);
  });

  it("shows a refused word at its box, also after the member lost the right", async () => {
    member.capabilities = [ADMIN_CAPABILITY];
    await openQuote(quote({ terms: TERMS }));
    await act(async () => box("warranty")!.enter("One year"));
    member.capabilities = [];
    script.push({ status: 422, body: { detail: { code: "terms_need_admin", message: "Only an admin changes the terms.", field: "terms.warranty" } } });
    await press("Save quote");
    expect([words()!.textContent.includes("Only an admin changes the terms."), box("warranty")!.getAttribute("aria-invalid")]).toEqual([true, "true"]);
  });

  /** Mutations: the boxes go at the first key after the refusal; the box of a 409 says that every term stays. */
  it("keeps the boxes of a changed word, and names each new term that stays", async () => {
    member.capabilities = [ADMIN_CAPABILITY];
    await openQuote(quote({ terms: TERMS }));
    await act(async () => box("warranty")!.enter("One year"));
    member.capabilities = [];
    const theirs = quote({ updated_by: "ravi@example.com", updated_at: "T2", terms: { payment_terms: "All now", delivery_terms: "", warranty: "Two years" } });
    script.push(CHANGED_409, { status: 200, body: theirs });
    await press("Save quote");
    expect(text()).toContain("it replaces all of that version. These new terms of it stay: Payment terms.");
    await act(async () => box("warranty")!.enter("One yea"));
    expect(box("warranty")).not.toBeNull();
    await act(async () => box("warranty")!.enter(""));
    expect(box("warranty")).toBeNull();
  });

  it("shows nothing while the gateway does not know them", async () => {
    await openQuote();
    expect(words()).toBeNull();
  });

  it("stands on a downloaded quote too", async () => {
    await openQuote(quote({ issued_at: WHEN, terms: TERMS }));
    for (const part of [TERMS.payment_terms, `Warranty${COMPANY_TERMS}`]) expect(words()!.textContent).toContain(part);
  });
});

describe("the templates", () => {
  const picker = () => miniDocument.querySelector("[data-pick-template]");

  it("starts a quote from a template in one press of it, and opens the quote", async () => {
    templates.templates = [PLAN];
    await draw();
    await press("From a template");
    expect(picker()!.textContent).toBe("Usual printer2 products, 1 optional · Valid for 10 days");
    script.push({ status: 201, body: quote() });
    await act(async () => picker()!.querySelector("button")!.press());
    await settle();
    expect(sent.find((s) => s.method === "POST")!.body).toMatchObject({ template_id: "t1", currency: "INR" });
    expect([picker(), count("data-quote-form")]).toEqual([null, 1]);
  });

  it("shows no button with no template", async () => {
    await draw();
    expect(button("From a template")).toBeUndefined();
  });

  const GONE = ["Hex bolt pack (100)", "Two", "Three", "Four", "Five", "Six"];
  it("names each product that is gone, and goes on without it after a press", async () => {
    templates.templates = [PLAN];
    await draw();
    await press("From a template");
    script.push({ status: 409, body: { detail: { code: "template_product_gone", message: "Too long to show.", field: "without_gone", products: GONE.map((name, n) => ({ product_id: `p${n}`, sku: null, name })) } } });
    await act(async () => picker()!.querySelector("button")!.press());
    await settle();
    // Each name shows, also one that looks like a status code, and more than five.
    expect(miniDocument.querySelector("[data-quotes-gone]")!.querySelectorAll("li").map((li) => li.textContent)).toEqual(GONE);
    script.push({ status: 201, body: quote() });
    await press("Make it without them");
    expect(sent.filter((s) => s.method === "POST").at(-1)!.body).toMatchObject({ template_id: "t1", without_gone: GONE.map((_, n) => `p${n}`) });
    expect(count("data-quote-form")).toBe(1);
  });

  it("an admin saves a quote as one, and sees each word that can name the customer", async () => {
    templates.can_edit = true;
    await openQuote(quote({ terms: { payment_terms: "", delivery_terms: "", warranty: "One year for Asha." } }));
    await press(SAVE_AS);
    for (const words of [CHECK_WORDS, NOTE.text, "One year for Asha.", "Valid for 30 days"]) expect(modal()!.textContent).toContain(words);
    await act(async () => miniDocument.querySelector('[id="quote-template-name"]')!.enter("Usual"));
    script.push({ status: 201, body: PLAN });
    await act(async () => void miniDocument.querySelector("[data-save-template]")!.dispatchEvent(new MiniEvent("submit")));
    await settle();
    expect(sent.find((s) => s.method === "POST")).toMatchObject({ url: "/api/crm/quote-templates", body: { name: "Usual", quote: { id: "q1", updated_at: quote().updated_at } } });
    expect([modal(), [...toasts.values()].at(-1)!.title]).toEqual([null, "Template saved: Usual"]);
  });

  it("asks for a save of the quote first, and keeps the dialog with the words of a refusal", async () => {
    templates.can_edit = true;
    await openQuote();
    await type(QTY, "5");
    await press(SAVE_AS);
    expect([modal(), text().includes(SAVE_TEMPLATE_FIRST)]).toEqual([null, true]);
    await type(QTY, "3");
    await press(SAVE_AS);
    await act(async () => miniDocument.querySelector('[id="quote-template-name"]')!.enter("Usual"));
    script.push({ status: 409, body: { detail: { code: "template_name_taken", message: "You have a template called Usual already.", field: "name" } } });
    await act(async () => void miniDocument.querySelector("[data-save-template]")!.dispatchEvent(new MiniEvent("submit")));
    await settle();
    expect(modal()!.textContent).toContain("You have a template called Usual already.");
  });

  it("keeps the dialog while the save runs", async () => {
    templates.can_edit = true;
    await openQuote();
    await press(SAVE_AS);
    await act(async () => miniDocument.querySelector('[id="quote-template-name"]')!.enter("Usual"));
    let answer = () => {};
    held = new Promise((done) => (answer = done));
    script.push({ status: 409, body: { detail: { code: "template_name_taken", message: "Taken already." } } });
    await act(async () => void miniDocument.querySelector("[data-save-template]")!.dispatchEvent(new MiniEvent("submit")));
    await act(async () => closeModal!());
    expect(modal()).not.toBeNull();
    held = null;
    await act(async () => answer());
    await settle();
    expect(modal()!.textContent).toContain("Taken already.");
  });

  it("another member has no such act", async () => {
    await openQuote();
    expect(button(SAVE_AS)).toBeUndefined();
  });
});

it("removes a line with an Undo", async () => {
  await openQuote();
  await press("Remove Kite printer");
  expect(text()).not.toContain("Kite printer");
  const toast = [...toasts.values()].at(-1)!;
  expect(toast.title).toBe("Removed Kite printer");
  await act(async () => toast.action!.onClick());
  await settle();
  expect(text()).toContain("Kite printer");
  expect(text()).not.toContain(SAVE_FOR_SUMS);
});

/** Mutations: no rate that reads as 0%; an answer of an older gateway, with no such key, that breaks the line. */
describe.each([["a draft", null], ["a downloaded quote", "2027-03-11T09:00:00+00:00"]])("the GST rate of a line in %s", (_what, issued_at) => {
  it.each([[1800, " · GST 18%"], [0, " · GST 0%"], [null, ""], [undefined, ""]])("%s", async (gst_bp, words) => {
    await openQuote(quote({ issued_at, lines: [{ ...LINE, gst_bp: gst_bp as number | null }, NOTE] }));
    const line = miniDocument.querySelectorAll("p").map((p) => p.textContent).find((t) => t.includes("HSN 8485"))!;
    expect(line.endsWith(words || "HSN 8485")).toBe(true);
  });
});

it("adds a product by search, and asks no price of the browser", async () => {
  await openQuote();
  const box = miniDocument.querySelectorAll("input").find((i) => i.getAttribute("aria-label")?.startsWith("Add a product"))!;
  const found = { products: [{ id: "p2", sku: "SCAN-2", name: "Kite scanner", unit: "NOS", hsn_sac: null }], total: 1 };
  script.push({ status: 200, body: found }, { status: 200, body: found });
  await act(async () => box.enter("SCAN"));
  await settle(80);
  const option = miniDocument.querySelectorAll('[role="option"]').find((o) => o.textContent.includes("Kite scanner"))!;
  await act(async () => { option.dispatchEvent(new MiniEvent("mousedown")); });
  await settle();
  expect(text()).toContain("The price of today comes in when you save.");
  expect(text()).toContain("After you save");
  expect(field("Quantity of Kite scanner, in NOS").value).toBe("1");
});

it("takes no more lines at the cap", async () => {
  await openQuote(quote({ lines: Array.from({ length: 100 }, (_, n) => ({ ...NOTE, id: `n${n}` })) }));
  expect(text()).toContain(FULL);
  expect(button("Add a note")!.hasAttribute("disabled")).toBe(true);
});

it("asks before the record closes, a reload and a change of account, and not without a change", async () => {
  await openQuote();
  expect([mayLeaveQuote("/crm"), reloadAsks(), await accountGoes()]).toEqual([true, false, true]);
  expect(confirm).not.toHaveBeenCalled();
  await type("Quantity of Kite printer, in NOS", "4");
  answer = false;
  expect([mayLeaveQuote("/crm?tab=deals"), await accountGoes(), reloadAsks()]).toEqual([false, false, true]);
  await press("All quotes");
  expect(text()).toContain("Quote, version 1");
  // A yes to the change of account asks no second time at the reload.
  answer = true;
  expect(await accountGoes()).toBe(true);
  expect(reloadAsks()).toBe(false);
  // The act failed and the page stayed: the next change brings the question back.
  await type("Quantity of Kite printer, in NOS", "5");
  expect(reloadAsks()).toBe(true);
  // Another tab changed the account: no save goes out as the other member.
  leaveAccount();
  const before = sent.length;
  await press("Save quote");
  expect(sent).toHaveLength(before);
  expect(text()).toContain("This browser moved to another account.");
});

it("a downloaded quote has its number in the title", async () => {
  await openQuote(quote({ number: "KM-0142", version: 2, issued_at: WHEN }));
  expect(document.querySelector("[data-quote-title]")?.textContent).toContain("Quote KM-0142, version 2");
});

/** Mutations: the title or the row with no number; the word "null" before the first download. */
it("shows the number of a quote in its title and in the list", async () => {
  await openQuote(quote({ number: "KM-0142", version: 2 }));
  expect(text()).toContain("Quote KM-0142, version 2");
  list = [quote({ number: "KM-0142", version: 2, issued_at: WHEN }), quote({ id: "q0" })];
  await press("All quotes");
  await settle();
  expect(text()).toContain("KM-0142, version 2");
  expect(text()).toContain("Version 1");
  expect(text()).not.toContain("null");
});

it("goes back to the list, and lists each quote with its version, date, state and subtotal", async () => {
  await openQuote();
  list = [quote({ id: "q2", version: 2, state: "needs_price", subtotal: null }), quote()];
  await press("All quotes");
  await settle();
  expect(miniDocument.activeElement.getAttribute("data-quote-row")).toBe("q1");
  expect(text()).toMatch(/Version 2Needs a price10 Mar 2027/);
  expect(text()).toContain("Version 1");
  expect(text()).toContain("10 Mar 2027 · Valid until 9 Apr 2027");
  expect(text()).toMatch(/Priced₹\s?3,470\.14/);
});

it.each<[string, Reply]>([
  ["a lost line", new TypeError("Failed to fetch")],
  ["a 401", { status: 401, body: {} }],
  ["a 500", { status: 500, body: {} }],
  ["a flag that is off now", { status: 200, body: { mode: "native" } }],
])("keeps the text, the guard and the save when the read of the mode gives %s", async (_, reply) => {
  await openQuote(quote(), FlagHost);
  await type("Quantity of Kite printer, in NOS", "4");
  mode = reply;
  await readModeAgain();
  expect(field("Quantity of Kite printer, in NOS").value).toBe("4");
  answer = false;
  expect([mayLeaveQuote("/crm"), await accountGoes(), reloadAsks()]).toEqual([false, false, true]);
  script.push({ status: 200, body: quote({ lines: [{ ...LINE, qty: "4" }, NOTE] }) });
  await press("Save quote");
  expect(sent.filter((s) => s.method === "PUT")).toHaveLength(1);
  expect(reloadAsks()).toBe(false);
  // With no quote open, nothing is at risk, so the section goes as the flag says.
  await press("All quotes");
  expect(full ? count("data-record-quotes") : text()).toEqual(full ? 0 : "");
});

it("keeps a new quote with no clear answer through a failed read of the mode", async () => {
  await draw(true, FlagHost);
  script.push(new TypeError("Failed to fetch"));
  await press("Make a quote");
  mode = { status: 500, body: {} };
  await readModeAgain();
  script.push({ status: 200, body: quote() });
  await press("Try again");
  const posts = sent.filter((s) => s.method === "POST");
  expect(posts[1].body).toEqual(posts[0].body);
  expect(text()).toContain("Quote, version 1");
});

it("moves the focus once on the way back, and never on another deal", async () => {
  await openQuote();
  await press("All quotes");
  expect(miniDocument.activeElement.getAttribute("data-quote-row")).toBe("q1");
  miniDocument.activeElement.blur();
  await nextDeal();
  expect(miniDocument.activeElement.getAttribute("data-quotes-make")).toBeNull();
  expect(miniDocument.activeElement.getAttribute("data-quote-row")).toBeNull();
});

it("asks again after a change of account that failed, with no other edit", async () => {
  await openQuote();
  await type("Quantity of Kite printer, in NOS", "4");
  expect([await accountGoes(), reloadAsks()]).toEqual([true, false]);
  await act(async () => takeBackLeave());
  expect(reloadAsks()).toBe(true);
  // Another form holds text too, and the one answer is no: the act does not run, so this one asks again.
  const stop = onUnsaved(() => true);
  answer = false;
  expect([await accountGoes(), reloadAsks()]).toEqual([false, true]);
  // The quote holds nothing now. The other form alone brings the question, and a no keeps the page.
  await type("Quantity of Kite printer, in NOS", "3");
  confirm.mockClear();
  expect([await accountGoes(), reloadAsks()]).toEqual([false, false]);
  expect(confirm).toHaveBeenCalledTimes(1);
  stop();
  expect(await accountGoes()).toBe(true);
  expect(confirm).toHaveBeenCalledTimes(1);
});

it("writes nothing on the next deal after another tab changed the account", async () => {
  await openQuote();
  list = [quote()];
  leaveAccount();
  await nextDeal();
  sent = [];
  await press("Make a quote");
  expect(text()).toContain(MAKE_LEFT);
  await press("Delete version 1");
  await press("Delete quote");
  expect([...toasts.values()].at(-1)!.title).toBe(DELETE_LEFT);
  expect(sent.filter((s) => s.method !== "GET")).toEqual([]);
});

it("asks before a delete, and reads a gone quote as deleted", async () => {
  list = [quote()];
  await draw();
  await press("Delete version 1");
  expect(text()).toContain("Its 1 product line goes with it. This cannot be undone.");
  expect(sent.filter((s) => s.method === "DELETE")).toHaveLength(0);
  list = [];
  script.push({ status: 404, body: { detail: { code: "quote_not_found", message: "x", field: null } } });
  await press("Delete quote");
  expect([...toasts.values()].at(-1)!.title).toBe("Version 1 is not there any more.");
  expect(text()).toContain("No quotes yet.");
});

it("says a failed read, with a way back", async () => {
  list = null as never;
  vi.stubGlobal("fetch", async () => { throw new TypeError("Failed to fetch"); });
  await draw();
  expect(text()).toContain("Could not load the quotes.");
  expect(button("Try again")).toBeDefined();
});

it("each act that ends the account asks first", () => {
  const src = readFileSync(join(__dirname, "../../../components/AccountSwitcher.tsx"), "utf-8");
  const acts = [...src.matchAll(/^.*\b(?:signOutAll|addAccount)\(\).*$/gm)].map((m) => m[0]).filter((l) => !/^\s*(?:\/\/|\*)/.test(l));
  // `signOut` asks at its start, so its own call has the ask above it.
  expect(acts.filter((l) => !l.includes("void leaveFirst(() => ")).map((l) => l.trim())).toEqual(["if (others.length === 0) await signOutAll();"]);
  expect(src).toMatch(/const signOut = async \(\) => \{\s*if \(!\(await askToLeave\(\)\)\) return;/);
  expect(src).toMatch(/const pick = async [^]{0,200}if \(!asked && !\(await askToLeave\(\)\)\) return;/);
});

});

it("draws each part of the card once, through a quote, the tabs and the next deal", async () => {
  full = true;
  const parts = ["data-record-place", "data-record-quotes", "data-record-tasks"];
  await openQuote();
  expect(count("data-record-place")).toBe(0);
  for (let n = 0; n < 3; n++) {
    await press("All quotes");
    expect(parts.map(count)).toEqual([1, 1, 1]);
    script.push({ status: 200, body: quote() });
    await act(async () => miniDocument.querySelector('[data-quote-row="q1"]')!.press());
    await settle();
  }
  await press("All quotes");
  await press("Timeline");
  expect(parts.map(count)).toEqual([0, 0, 0]);
  await press("Overview");
  await nextDeal();
  expect(parts.map(count)).toEqual([1, 1, 1]);
});

it("the card of these tests has each prop that the page gives it", () => {
  // Not the props with a flag in their value, because a flag can come under any name. A new prop
  // of the card is red here until these tests give it too.
  const file = ts.createSourceFile("page.tsx", readFileSync(join(__dirname, "../page.tsx"), "utf-8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const cards: string[][] = [];
  const walk = (node: ts.Node) => {
    if (ts.isJsxSelfClosingElement(node) && node.tagName.getText() === "RecordSheet")
      cards.push(node.attributes.properties.map((p) => (ts.isJsxAttribute(p) ? p.name.getText() : `a spread: ${p.getText()}`)));
    ts.forEachChild(node, walk);
  };
  walk(file);
  expect(cards).toHaveLength(1);
  expect(Object.keys(cardProps(true, "overview", () => {})).sort()).toEqual(cards[0].sort());
});

const EDIT_NAME = () => miniDocument.querySelectorAll("button").find((b) => b.textContent === "Showroom")!;
const OK: Reply = { status: 201, body: quote({ id: "q2", version: 2 }) };
/** Press Make a quote, or the row of a quote, and hold the answer. The result lets it come. */
async function pressAndWait(what: "make" | "open", ...replies: Reply[]) {
  full = true;
  list = [quote()];
  await draw();
  let go = () => {};
  held = new Promise((done) => (go = done));
  script.push(...replies);
  const control = what === "make" ? button("Make a quote")! : miniDocument.querySelector('[data-quote-row="q1"]')!;
  await act(async () => (safari ? control.dispatchEvent(new MiniEvent("click")) : control.press()));
  await settle();
  return async () => {
    held = null;
    if (what === "make") list = [quote({ id: "q2", version: 2 }), quote()];
    await act(async () => go());
    await settle(30);
  };
}
const status = () => miniDocument.querySelectorAll('[role="status"]').map((e) => e.textContent).join("|");

it.each<["make" | "open", string, Reply, string]>([
  ["make", "200", OK, "Quote 2 is ready."],
  ["make", "lost answer", new TypeError("Failed to fetch"), MAKE_UNSURE],
  ["make", "409", { status: 409, body: { detail: { code: "mirror_mode_quote", message: "Zoho owns this CRM.", field: null } } }, "Zoho owns this CRM."],
  ["open", "200", { status: 200, body: quote() }, "Quote 1 is ready."],
  ["open", "lost answer", new TypeError("Failed to fetch"), CONNECTION_DROPPED],
])("a late answer to %s (%s) leaves the field and the text of a member who types", async (what, _, reply, words) => {
  const come = await pressAndWait(what, reply);
  await act(async () => EDIT_NAME().press());
  await type("Name", "Showroom two");
  const name = field("Name");
  name.focus();
  await come();
  expect([count("data-quote-editor"), field("Name") === name, name.value, miniDocument.activeElement === name]).toEqual([0, true, "Showroom two", true]);
  expect(text()).toContain(words);
  await press("Cancel");

  if (words.startsWith("Quote")) {
    expect(status()).toContain(words);
    expect(text().includes("New")).toBe(what === "make");
    script.push({ status: 200, body: what === "make" ? (OK as { body: unknown }).body : quote() });
    await press("Open it");
    expect(count("data-quote-editor")).toBe(1);
    await press("All quotes");
    expect(text()).not.toContain("is ready.");
  }
});

it.each(["make", "open"] as const)("a late answer to %s leaves an open tag box, and a dirty field with no focus", async (what) => {
  const come = await pressAndWait(what, what === "make" ? OK : { status: 200, body: quote() });
  await act(async () => EDIT_NAME().press());
  await type("Name", "Showroom two");
  await press("Add a tag");
  const tag = miniDocument.querySelectorAll("input").find((i) => i.getAttribute("aria-label") === "Find or name a tag")!;
  tag.focus();
  await act(async () => tag.enter("Fai"));
  await come();
  expect([count("data-quote-editor"), field("Name").value, tag.value, miniDocument.activeElement === tag]).toEqual([0, "Showroom two", "Fai", true]);
  // The press of "Open it" with the open field says why nothing opens, and the text stays.
  miniDocument.activeElement.blur();
  script.push({ status: 200, body: quote({ id: what === "make" ? "q2" : "q1", version: what === "make" ? 2 : 1 }) });
  let go = () => {};
  held = new Promise((done) => (go = done));
  await press("Open it");
  // The button does not turn off while it reads, so the keyboard keeps its place.
  const busy = miniDocument.querySelectorAll("button").find((b) => b.textContent === "Opening…" && b.getAttribute("aria-busy") === "true")!;
  expect([miniDocument.activeElement === busy, busy.disabled]).toEqual([true, false]);
  held = null;
  await act(async () => go());
  await settle(30);
  expect([count("data-quote-editor"), field("Name").value]).toEqual([0, "Showroom two"]);
  expect(status()).toContain(OPEN_FIELD_FIRST);
  expect(miniDocument.activeElement.textContent).toBe("Open it");
});

it.each(["make", "open"] as const)("the answer to %s opens the quote while the focus waits", async (what) => {
  const come = await pressAndWait(what, what === "make" ? OK : { status: 200, body: quote() });
  expect(count("data-quote-editor")).toBe(0);
  await come();
  expect(count("data-quote-editor")).toBe(1);
  expect(miniDocument.activeElement.hasAttribute("data-quote-title")).toBe(true);
});

it.each([["make", false], ["open", false], ["make", true], ["open", true]] as const)("the answer to %s opens nothing on another tab, or on the next deal (Safari: %s)", async (what, noFocus) => {
  safari = noFocus;
  let come = await pressAndWait(what, what === "make" ? OK : { status: 200, body: quote() });
  await press("Timeline");
  miniDocument.activeElement.blur();
  await come();
  await press("Overview");
  expect(count("data-quote-editor")).toBe(0);
  expect(status()).toContain("is ready.");
  await act(async () => root!.unmount());
  invalidate("crm:");
  come = await pressAndWait(what, what === "make" ? OK : { status: 200, body: quote() });
  await nextDeal();
  await come();
  expect([count("data-quote-editor"), count("data-record-quotes")]).toEqual([0, 1]);
  expect(text()).not.toContain("is ready.");
});

it("a focus outside the card keeps a new quote in the list, and a delete takes the offer away", async () => {
  const come = await pressAndWait("make", OK);
  const filter = miniDocument.createElement("input");
  miniDocument.body.appendChild(filter);
  filter.focus();
  await come();
  expect([count("data-quote-editor"), miniDocument.activeElement === filter]).toEqual([0, true]);
  expect(status()).toContain("Quote 2 is ready.");
  expect(status()).not.toContain(OPEN_FIELD_FIRST);
  miniDocument.body.removeChild(filter);
  await press("Delete version 2");
  list = [quote()];
  script.push({ status: 204, body: null });
  await press("Delete quote");
  expect(status()).not.toContain("is ready.");
});

it("reads a quote once for a double press on its row", async () => {
  const come = await pressAndWait("open", { status: 200, body: quote() });
  await act(async () => miniDocument.querySelector('[data-quote-row="q1"]')!.press());
  await come();
  expect(sent.filter((s) => s.url.endsWith("/quotes/q1"))).toHaveLength(1);
  expect(count("data-quote-editor")).toBe(1);
});

it("keeps an open that waits through a failed read of the mode", async () => {
  full = true;
  list = [quote()];
  await draw(true, FlagHost);
  let go = () => {};
  const wait = new Promise<void>((done) => (go = done));
  script.push({ status: 200, body: quote() });
  held = wait;
  await act(async () => miniDocument.querySelector('[data-quote-row="q1"]')!.press());
  await settle();
  held = null;
  mode = { status: 500, body: {} };
  await readModeAgain();
  await act(async () => go());
  await settle(30);
  expect(count("data-quote-editor")).toBe(1);
});

it("offers no quote that is gone", async () => {
  for (const gone of ["delete", "open"] as const) {
    const come = await pressAndWait("open", { status: 200, body: quote() });
    await press("Timeline");
    await come();
    await press("Overview");
    expect(status()).toContain("Quote 1 is ready.");
    script.push({ status: 404, body: {} });
    if (gone === "delete") {
      await press("Delete version 1");
      await press("Delete quote");
    } else {
      await press("Open it");
      expect(count("data-quote-editor")).toBe(1);
      await press("All quotes");
    }
    expect([gone, status().includes("is ready.")]).toEqual([gone, false]);
    await act(async () => root!.unmount());
    invalidate("crm:");
  }
  // A member who went on gets no offer of it either.
  const come = await pressAndWait("open", { status: 404, body: {} });
  await act(async () => EDIT_NAME().press());
  await come();
  expect([count("data-quote-editor"), button("Open it"), button("Try again")]).toEqual([0, undefined, undefined]);
});

it("an open edit with no text box keeps a quote closed, and a tick box does not", async () => {
  for (const [tag, name, value, opens] of [["div", "data-crm-editing", "", 0], ["input", "type", "checkbox", 1]] as const) {
    const come = await pressAndWait("open", { status: 200, body: quote() });
    const edit = miniDocument.createElement(tag);
    edit.setAttribute(name, value);
    miniDocument.querySelector("[data-crm-record-page]")!.appendChild(edit);
    await come();
    expect([tag, count("data-quote-editor")]).toEqual([tag, opens]);
    await act(async () => root!.unmount());
    invalidate("crm:");
  }
  await draw();
  // The edit of a custom field can hold a picker only, so it carries the mark.
  expect(readFileSync(join(__dirname, "FieldsPanel.tsx"), "utf-8")).toMatch(/\) : editing \? \(\s*<div\s*\/\/[^\n]*\n\s*data-crm-editing=""/);
});

it("draws the touch, and an open quote hides it with the tags on the Overview only", async () => {
  full = true;
  await openQuote();
  const over = (mark: string) => miniDocument.querySelector(`[${mark}]`)!.parentElement!.getAttribute("class");
  const rows = () => ["data-record-touch", "data-record-tags"].map(over);
  expect(text()).toContain("Came from: Web form: Showroom");
  expect(rows()).toEqual(Array(2).fill("contents [@media(max-height:740px)]:hidden"));
  for (const tab of ["Timeline", "Related", "Fields"]) {
    await press(tab);
    expect(rows()).toEqual(["contents", "contents"]);
  }
  await press("Overview");
  await press("All quotes");
  expect(rows()).toEqual(["contents", "contents"]);
});

/** A form that scrolls, with two list buttons and a field. *shift* is what an answer adds over them. */
function smallForm() {
  const add = (tag: string, to: MiniElement, marks: Record<string, string> = {}) => {
    const el = miniDocument.createElement(tag);
    for (const [name, value] of Object.entries(marks)) el.setAttribute(name, value);
    to.appendChild(el);
    return el;
  };
  const at = { shift: 0 };
  const view = add("form", miniDocument.body);
  const [invoice, delivery] = ["list-1", "list-2"].map((id) => add("button", view, { "aria-haspopup": "listbox", "aria-controls": id }));
  const own = add("input", view);
  vi.stubGlobal("getComputedStyle", (el: MiniElement) => ({ overflowY: el === view ? "auto" : "visible", getPropertyValue: () => "" }));
  vi.spyOn(MiniElement.prototype, "getBoundingClientRect").mockImplementation(function (this: MiniElement) {
    const top = this === view ? 0 : 100 + at.shift - view.scrollTop;
    const height = this === view ? 300 : 20;
    return { left: 0, right: 100, width: 100, height, top, bottom: top + height };
  });
  return { add, at, view, invoice, delivery, own };
}

it("an open list belongs to its own button, not to the first list button of the form", () => {
  const { add, view, invoice, delivery } = smallForm();
  const real = (el: MiniElement) => el as unknown as Element;
  for (const [n, button] of [[1, invoice], [2, delivery]] as const) {
    const filter = add("input", miniDocument.body, { "aria-controls": `list-${n}` });
    const option = add("li", add("ul", miniDocument.body, { role: "listbox", id: `list-${n}` }), { role: "option" });
    expect([filter, option].map((el) => partOf(real(view), real(el)) === real(button))).toEqual([true, true]);
  }
  expect(partOf(real(view), real(add("input", miniDocument.body, { "aria-controls": "list-3" })))).toBeNull();
});

it("holds the place of a field only while the member is in it", () => {
  const { at, view, own } = smallForm();
  const moved = (leave: boolean) => {
    view.scrollTop = 40;
    at.shift = 0;
    own.focus();
    const before = fieldNow(view as unknown as Element)!;
    at.shift = 70;
    if (leave) own.blur();
    keepField(before);
    return view.scrollTop;
  };
  expect([moved(false), moved(true)]).toEqual([110, 40]);
});

it("no other file of the quotes moves the focus or the view", () => {
  const files = [...["QuoteEditor.tsx", "QuoteIssued.tsx", "QuoteNext.tsx", "RecordQuotes.tsx"].map((f) => join(__dirname, f)),
    ...readdirSync(join(__dirname, "../lib")).filter((f) => /quote/i.test(f) && !f.includes(".test.") && f !== "quotePlace.ts").map((f) => join(__dirname, "../lib", f))];
  expect(files.length).toBeGreaterThanOrEqual(8);
  const moves = files.flatMap((f) => readFileSync(f, "utf-8").split("\n").filter((l) => /\.focus\b|\["focus"\]|scrollIntoView|scrollTo\b|scrollBy|scrollTop|autoFocus/.test(l)));
  expect(moves).toEqual([]);
});

it("in a low window the form and its save bar share one scroller", () => {
  const read = (name: string) => readFileSync(join(__dirname, name), "utf-8");
  // The limits are measured, with each flag of the CRM on: `crm_complete.md`, "10g-2, as built".
  const variant = read("../../globals.css").split("@custom-variant short {")[1].split("\n}\n")[0];
  expect(variant.match(/max-height: \d+px/g)).toEqual(["max-height: 600px", "max-height: 840px"]);
  // The page of the record scrolls, so the rule names it too, not only the parts in it.
  expect(variant).toContain("&:where([data-crm-record-page]:has([data-quote-conflict]), [data-crm-record-page]:has([data-quote-conflict]) *) {");
  expect(read("QuoteEditor.tsx")).toContain("data-quote-conflict=");
  expect(read("RecordSheet.tsx")).toContain('quoteOpen ? "contents [@media(max-height:740px)]:hidden" : "contents"');
  expect(read("RecordSheet.tsx")).toContain('shown === "overview" && quoteOpen ? "short:overflow-y-auto short:[&>*]:shrink-0"');
  const editor = read("QuoteEditor.tsx");
  expect(editor).toContain("flex min-h-0 flex-1 flex-col short:flex-none");
  expect(editor).toContain("overflow-y-auto px-4 py-3 short:flex-none short:overflow-visible");
  expect(editor).toContain("pb-askbar shrink-0 scroll-mb-[var(--askbar-extra,0px)] short:pb-3!");
  // 24 px at each density. A rem gives 21 px at compact.
  expect(editor).toContain('const ACT = "min-h-[24px]');
  expect(editor.match(/className=\{ACT\}/g)).toHaveLength(4);
  // The box of a 409 stops above the Ask bar.
  expect(editor.match(/data-quote-conflict=""\s+className="([^"]*)"/)![1].split(" ")).toEqual(expect.arrayContaining(["scroll-mb-[var(--askbar-extra,0px)]", "short:max-h-none"]));
});

it("each caller of a sign-out or an account change asks first, or has no app page behind it", () => {
  const src = join(__dirname, "../../..");
  // A whole page of its own: no deal is open there, so nothing can hold text.
  const OWN_PAGE = ["app/signup/SignUpForm.tsx", "app/signup/SignupOffActs.tsx", "components/onboarding/accountActs.ts",
    "components/onboarding/MembershipStateScreen.tsx", "components/onboarding/NoMembership.tsx"];
  // Its notice draws in the place of the app page, so the deal is off the screen before that button shows. The
  // link that led there asked `useLeaveGuard` first.
  const COVERS_ALL = "components/OrgLinkGate.tsx";
  const callers = readdirSync(src, { recursive: true, encoding: "utf-8" })
    .map((f) => f.replaceAll("\\", "/"))
    .filter((f) => /\.tsx?$/.test(f) && !f.includes(".test.") && f !== "lib/accountSwitch.ts")
    .map((f) => [f, readFileSync(join(src, f), "utf-8")])
    // The two names first: the long pattern is slow, and few files have one of them.
    .filter(([, code]) => code.includes("next-auth/react") || code.includes("@/lib/accountSwitch"))
    .filter(([, code]) => /import\s*\{[^}]*\b(?:signOut|signOutAll|signOutThis|addAccount|trySwitch|switchTo)\b[^}]*\}\s*from\s*"(?:next-auth\/react|@\/lib\/accountSwitch)"/.test(code))
    .map(([f]) => f);
  expect(callers.filter((f) => !OWN_PAGE.includes(f) && f !== COVERS_ALL).sort()).toEqual(["components/AccountSwitcher.tsx", "components/Sidebar.tsx"]);
  expect(readFileSync(join(src, COVERS_ALL), "utf-8")).toMatch(/kind === "notice"\) return <OrgLinkNotice [^\n]*\n\s*return <>\{children\}<\/>;/);
  // The old foot of the sidebar: the question comes before the device is forgotten.
  const foot = readFileSync(join(src, "components/Sidebar.tsx"), "utf-8");
  expect([...foot.matchAll(/\bsignOut\(/g)]).toHaveLength(1);
  expect(foot).toMatch(/void leaveFirst\(\(\) => \{\s*clearOutbox\(\);[^\n]*\s*return forgetThisDevice\(\)\.then\(\(\) => signOut\(\{ callbackUrl: "\/signin" \}\)\);\s*\}\);/);
});

it("each account act that fails brings the question back", () => {
  const src = readFileSync(join(__dirname, "../../../components/AccountSwitcher.tsx"), "utf-8");
  expect(src).toContain("void leaveFirst(() => addAccount())");
  expect(src).toMatch(/if \(failed\.gone\) onChanged\(\);\s*takeBackLeave\(\);/);
  expect(src).toMatch(/\} catch \{\s*takeBackLeave\(\);\s*setLeaving\(false\);/);
});

it("the page asks before it changes the list behind the card", () => {
  const src = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
  // One place sets a list, and it asks first. Each other call only forgets the list, after the same question.
  const sets = src.split("\n").filter((l) => /setCameFrom\(/.test(l)).map((l) => l.trim());
  expect(sets.filter((l) => l !== "setCameFrom(null);")).toEqual(["setCameFrom(from);"]);
  expect(src).toMatch(/if \(!mayLeaveQuote\(viewHref\(next\)\)\) return false;\s*setCameFrom\(from\);\s*openInCard\(next\);/);
  const forgets = [...src.matchAll(/([^\n]*\n){4}\s*setCameFrom\(null\);/g)].map((m) => m[0]);
  expect(forgets).toHaveLength(3);
  expect(forgets.every((f) => /mayLeaveQuote\(viewHref\(next\)\)|releaseQuote\(\)/.test(f))).toBe(true);
});

it("the record sheet holds the quotes, and shows them on a deal on the flag only", () => {
  const read = (name: string) => readFileSync(join(__dirname, name), "utf-8");
  expect(read("RecordSheet.tsx")).toContain('useDealQuotes(id, quotes && entity === "deals")');
  expect(read("../page.tsx")).toContain("quotes={quotesFlag}");
  expect(read("../page.tsx")).toContain("const quotesFlag = useQuotesFlag();");
});

// ── The download (CRX 10g-3, task 7296) ─────────────────────────────────────

const WHEN = "2027-03-11T09:00:00+00:00";
const row = (id: string) => miniDocument.querySelector(`[data-quote-row="${id}"]`)!;
const focusOn = () => miniDocument.activeElement;

describe("a download", () => {
  /** Mutations: a field in the view of a downloaded quote; no words before the first one. */
  it("gives the file, then shows the quote as text with its day", async () => {
    await openQuote();
    expect(text()).toContain(BEFORE_DOWNLOAD);
    script.push({ status: 200, body: "%PDF" }, { status: 200, body: quote({ issued_at: WHEN }) });
    await act(async () => button("Download")!.focus());
    await press("Download");
    expect(files).toEqual(["Quote DRAFT.pdf"]);
    expect(count("data-quote-form")).toBe(0);
    expect(miniDocument.querySelectorAll("input, textarea")).toHaveLength(0);
    expect(text()).toContain("Downloaded on 11 Mar 2027. This version does not change now. Make the next version for a change.");
    for (const words of ["Kite printer", "3 NOS", "7.5% discount", "3,470.14", "Installation is included.", "9 Apr 2027"]) expect(text()).toContain(words);
    expect(text()).not.toContain(BEFORE_DOWNLOAD);
    expect(focusOn()!.getAttribute("data-quote-title")).toBe("");
    // The same file again, with no read.
    sent = [];
    script.push({ status: 200, body: "%PDF" });
    await press("Download");
    expect([files.length, sent.map((s) => s.url)]).toEqual([2, ["/api/crm/quotes/q1/pdf"]]);
  });

  it("asks for a save first", async () => {
    await openQuote();
    await type("Quantity of Kite printer, in NOS", "5");
    await press("Download");
    expect(sent).toHaveLength(0);
    expect(text()).toContain(SAVE_FIRST);
    expect(field("Quantity of Kite printer, in NOS").value).toBe("5");
  });

  it("with no legal name shows the way to the company details", async () => {
    await openQuote();
    script.push({ status: 409, body: { detail: { code: "company_details_missing", message: "No legal name.", field: null } } });
    await press("Download");
    expect(text()).toContain("No legal name.");
    const link = miniDocument.querySelectorAll("a").find((a) => a.getAttribute("href") === DETAILS_LINK)!;
    expect([link.textContent, link.getAttribute("target")]).toEqual(["Open Company details", "_blank"]);
    expect(count("data-quote-form")).toBe(1);
  });

  it("of a quote that changed loads the new version by a button, and the title takes the focus", async () => {
    await openQuote();
    script.push({ status: 409, body: { detail: { code: "quote_changed", message: "This quote changed after you opened it.", field: null } } });
    await press("Download");
    expect(text()).toContain("This quote changed after you opened it.");
    script.push({ status: 200, body: quote({ updated_at: "T2", lines: [{ ...LINE, qty: "8" }, NOTE] }) });
    await act(async () => button("Load the new version")!.focus());
    await press("Load the new version");
    expect(field("Quantity of Kite printer, in NOS").value).toBe("8");
    expect([button("Load the new version"), files.length]).toEqual([undefined, 0]);
    expect(focusOn()!.getAttribute("data-quote-title")).toBe("");
  });

  /** Mutation: a form that takes words while the page of the saved quote is made. */
  it("turns the form off while it runs, and its button keeps the focus", async () => {
    await openQuote();
    let go = () => {};
    held = new Promise((r) => (go = r));
    script.push({ status: 503, body: { detail: { code: "pdf_failed", message: "The renderer is busy.", field: null } } });
    await act(async () => button("Download")!.focus());
    await press("Download");
    const form = miniDocument.querySelectorAll("fieldset").find((f) => f.contains(field("Quantity of Kite printer, in NOS")) && f.contains(field("Discount on Kite printer, in percent")) && f.contains(miniDocument.querySelectorAll("input").find((i) => i.getAttribute("id") === "quote-date")!))!;
    expect(form.hasAttribute("disabled")).toBe(true);
    expect(focusOn()).toBe(button("Making the PDF…"));
    go();
    held = null;
    await settle();
    expect(form.hasAttribute("disabled")).toBe(false);
    expect(focusOn()).toBe(button("Download"));
    expect(text()).toContain("The renderer is busy.");
  });
});

/** Mutation: a late answer of an older download that draws or moves the focus. */
it.each([
  ["file", { status: 200, body: "%PDF" }, ""],
  ["refusal", { status: 503, body: { detail: { code: "pdf_failed", message: "The renderer is busy.", field: null } } }, "Version 1: The renderer is busy."],
])("a late %s of version 1 leaves the focus in version 2, and the list has the reason", async (what, answer, words) => {
  await openQuote();
  const two = quote({ id: "q2", version: 2 });
  list = [quote(), two];
  let go = () => {};
  held = new Promise((r) => (go = r));
  script.push(answer);
  await press("Download");
  held = null;
  await press("All quotes");
  await settle();
  script.push({ status: 200, body: two }, { status: 200, body: quote({ issued_at: WHEN }) });
  await act(async () => row("q2").press());
  await settle();
  const qty = field("Quantity of Kite printer, in NOS");
  await act(async () => qty.focus());
  go();
  await settle();
  expect([focusOn() === qty, text().includes("Quote, version 2"), files.length]).toEqual([true, true, what === "file" ? 1 : 0]);
  await press("All quotes");
  await settle();
  const said = miniDocument.querySelectorAll('[role="status"]').map((e) => e.textContent).join("|");
  if (words) expect(said).toContain(words);
  else expect(said).not.toContain("Version 1");
});

// ── The next version, and a copy (CRX 10g-5, task 7298) ─────────────────────

const ITEM = Object.fromEntries(Object.entries(LINE).filter(([k]) => !["id", "price_day", "old_price"].includes(k)));
const side = (price: string | null, sum: string | null) => ({
  quote_date: "2027-03-10", valid_until: "2027-04-09", state: "priced", currency: "INR", subtotal: sum,
  lines: [{ ...ITEM, price, amount: sum, needs_price: price === null }, { kind: "note", text: NOTE.text }],
});
const next = (more: Record<string, unknown> = {}) => ({
  version: 2, ended: null, asks: true, notes: [{ changed: ["price"], gone: false }, { changed: [], gone: false }],
  old: side("1250.50", "3470.14"), new: side("1400.00", "3885.00"), seen: "s1", ...more,
});
const looks = (draft: unknown, made: unknown = null) => ({ status: 200, body: { made, draft } });
const modal = () => miniDocument.querySelector("[data-modal]");

describe("the next version", () => {
  /** Mutations: a write with no question; a price in the body; the old quote stays on the screen. */
  it("shows old and new side by side, and the answer makes it and opens it", async () => {
    await openQuote();
    script.push(looks(next()));
    await press("Make the next version");
    expect(modal()!.textContent).toContain("Version 1 stays as it is.");
    expect(modal()!.textContent).toMatch(/Price for one, old₹\s?1,250\.50Price for one, today₹\s?1,400/);
    expect(modal()!.textContent).toMatch(/Subtotal, old₹\s?3,470\.14Subtotal, today₹\s?3,885/);
    expect(sent.map((s) => [s.url, s.body!.dry_run])).toEqual([["/api/crm/quotes/q1/next", true]]);
    script.push({ status: 201, body: quote({ id: "q2", version: 2, lines: [{ ...LINE, old_price: true }, NOTE] }) });
    const keep = button("Keep the old prices")!;
    await act(async () => { keep.press(); keep.press(); });
    await settle();
    const [look, write] = sent.filter((s) => s.method === "POST");
    expect(sent.filter((s) => s.method === "POST")).toHaveLength(2);
    expect(write.body).toEqual({ idem_key: look.body!.idem_key, today: look.body!.today, seen: "s1", prices: "old" });
    expect([modal(), text().includes("Quote, version 2"), / · Old price(?! of)/.test(text())]).toEqual([null, true, true]);
    expect(focusOn()!.getAttribute("data-quote-title")).toBe("");
  });

  /** Mutations: no row with the totals; the subtotal in place of the total. */
  it("compares the two totals with tax", async () => {
    await openQuote(quote({ tax: TAXED }));
    const draft = next();
    script.push(looks({ ...draft, old: { ...draft.old, tax: TAXED }, new: { ...draft.new, tax: { ...TAXED, total: "4584.30" } } }));
    await press("Make the next version");
    expect(modal()!.textContent).toMatch(/Total with tax, old₹\s?4,094\.76Total with tax, today₹\s?4,584\.30/);
    expect(modal()!.textContent).toContain("Both totals use the GST of today.");
  });

  it.each([[TAXED, "The total with tax is ₹4,094.76."], [{ ...NO_TAX, reason: "no_seller" as const }, "The new one has no GST sum today."]])(
    "says the total of a version with the same prices", async (tax, words) => {
      await openQuote(quote({ tax: TAXED }));
      const draft = next({ asks: false, notes: [{ changed: [], gone: false }, { changed: [], gone: false }] });
      script.push(looks({ ...draft, new: { ...draft.new, tax } }));
      await press("Make the next version");
      expect(modal()!.textContent).toContain(words);
    });

  /** Mutation: "Waits for a price" for a quote whose products all have one. */
  it("says that each product is optional, and marks the one that differs", async () => {
    await openQuote();
    const extra = (price: string) => ({ ...side(price, null), state: "empty", lines: [{ ...ITEM, price, optional: true }, { kind: "note", text: NOTE.text }] });
    script.push(looks(next({ old: extra("1250.50"), new: extra("1400.00") })));
    await press("Make the next version");
    expect(modal()!.textContent).toContain("Subtotal, oldOnly optional itemsSubtotal, todayOnly optional items");
    expect(miniDocument.querySelector("[data-quote-differs]")!.textContent).toContain("Kite printerOptional");
    expect(modal()!.textContent).not.toContain("Waits for a price");
  });

  it("shows the own words that go along, and the copy says that they stay", async () => {
    await openQuote();
    const terms = { payment_terms: "", delivery_terms: "", warranty: "One year" };
    script.push(looks(next({ new: { ...side("1400.00", "3885.00"), terms } })));
    await press("Make the next version");
    expect(miniDocument.querySelector("[data-quote-terms]")!.textContent).toBe("These terms of the quote go along:WarrantyOne year");
    await press("Cancel");
    await press("Copy to a deal");
    expect(modal()!.textContent).toContain("the dates and the terms of this quote stay here.");
  });

  it("asks for a save first, and sends nothing", async () => {
    await openQuote();
    await type("Quantity of Kite printer, in NOS", "5");
    await press("Make the next version");
    expect([sent.length, modal(), text().includes("Save the quote first.")]).toEqual([0, null, true]);
    expect(field("Quantity of Kite printer, in NOS").value).toBe("5");
  });

  it("names a product that is gone, a missing price and a last day that is past", async () => {
    await openQuote();
    script.push(looks(next({
      ended: "2027-03-09", notes: [{ changed: ["price"], gone: true }, { changed: [], gone: false }], new: side(null, null),
    })));
    await press("Make the next version");
    const words = modal()!.textContent;
    expect(words).toContain("The last day, 9 Mar 2027, is past. The new version has the date 10 Mar 2027 and is valid until 9 Apr 2027.");
    expect(words).toContain("This product is not in your Products now.");
    expect(words).toMatch(/Price for one, todayNo price/);
    expect(words).toContain("Subtotal, todayWaits for a price");
    expect(words).not.toMatch(/₹\s?0/);
  });

  /** Mutations: "prices" alone for an answer that decides the HSN too; the mark of an old price with no old price. */
  it.each([[["price"], "prices", true], [["price", "hsn_sac"], "prices and details", true], [["hsn_sac"], "prices and details", false]])(
    "the answers name what they decide: %s", async (changed, what, marked) => {
      await openQuote();
      script.push(looks(next({ notes: [{ changed, gone: false }, { changed: [], gone: false }] })));
      await press("Make the next version");
      expect([button(`Use the new ${what}`), button(`Keep the old ${what}`)].map(Boolean)).toEqual([true, true]);
      expect(modal()!.textContent.includes("An old price stays marked")).toBe(marked);
      expect(modal()!.textContent).toContain("Nobody can change it while the new version is there.");
    });

  /** Mutations: the basis points as they are; a rate of 0 that reads as none; none that reads as 0. */
  it.each([[500, 1800, "5%", "18%"], [0, null, "0%", "None"], [25, 0, "0.25%", "0%"], [null, 1800, "None", "18%"]])("shows the GST rate %s beside %s", async (was, is, old, now) => {
    await openQuote();
    const both = (bp: number | null) => ({ ...side("1250.50", "3470.14"), lines: [{ ...ITEM, gst_bp: bp }, { kind: "note", text: "x" }] });
    script.push(looks(next({ notes: [{ changed: ["gst_bp"], gone: false }, { changed: [], gone: false }], old: both(was), new: both(is) })));
    await press("Make the next version");
    const words = miniDocument.querySelector("[data-quote-differs]")!.textContent;
    expect(words).toContain(`GST rate, old${old}GST rate, today${now}`);
    expect(Boolean(button("Use the new prices and details"))).toBe(true);
  });

  /** Mutation: a name in the same line as the quantity, with no `bdi`. A capture shows the real drawing. */
  it("keeps the marks of a name away from the numbers", async () => {
    const name = "Kite\u202E printer";
    await openQuote(quote({ issued_at: WHEN, lines: [{ ...LINE, name, unit: "\u202ENOS", old_price: true }, NOTE] }));
    const isolated = (where = "[data-quote-issued]") => miniDocument.querySelector(where)!.querySelectorAll("bdi").map((e) => e.textContent);
    expect(isolated()).toEqual([name, "\u202ENOS", "8485"]);
    expect(text()).toMatch(/for one · Old price(?! of)/);
    script.push(looks(next({ old: { ...side("1250.50", "3470.14"), lines: [{ ...ITEM, name }, { kind: "note", text: "x" }] } })));
    await press("Make the next version");
    const drawn = miniDocument.querySelector("[data-quote-differs]")!.querySelectorAll("p").map((p) => p.textContent);
    expect(drawn.slice(0, 2)).toEqual([name, "3 NOS"]);
    expect(isolated("[data-quote-differs]")).toEqual([name, "NOS"]);
  });

  /** Mutation: the way to the newer version drops what the member typed, with no question. */
  it("asks before typed text goes away for the newer version", async () => {
    await openQuote();
    await type("Quantity of Kite printer, in NOS", "4");
    script.push(new TypeError("Failed to fetch"));
    await press("Save quote");
    // That save landed, and somebody then made the next version. The member typed on.
    await type("Quantity of Kite printer, in NOS", "5");
    const theirs = quote({ updated_by: "asha@example.com", lines: [{ ...LINE, qty: "4" }, NOTE], replaced_by: { id: "q3", version: 3 } });
    const no = { status: 409, body: { detail: { code: "quote_replaced", message: "x", field: null } } };
    script.push(no, { status: 200, body: theirs }, no, { status: 200, body: theirs });
    await press("Save quote");
    let yes = false;
    const asked = vi.fn(() => yes);
    vi.stubGlobal("confirm", asked);
    window.confirm = asked;
    const before = sent.length;
    await press("Open version 3");
    expect([asked.mock.calls.length, sent.length, field("Quantity of Kite printer, in NOS").value]).toEqual([1, before, "5"]);
    yes = true;
    script.push({ status: 200, body: quote({ id: "q3", version: 3 }) });
    await press("Open version 3");
    expect(text()).toContain("Quote, version 3");
  });

  it("with nothing changed makes it with one answer", async () => {
    await openQuote();
    script.push(looks(next({ asks: false, notes: [{ changed: [], gone: false }, { changed: [], gone: false }] })));
    await press("Make the next version");
    expect(modal()!.textContent).toContain("The prices and details of this quote are the same today.");
    expect(modal()!.textContent).not.toContain("An old price stays marked");
    expect([button("Use the new prices"), button("Keep the old prices")]).toEqual([undefined, undefined]);
    script.push({ status: 201, body: quote({ id: "q2", version: 2 }) });
    await press("Make version 2");
    expect(sent.at(-2)?.body ?? {}).not.toHaveProperty("prices");
    expect(text()).toContain("Quote, version 2");
  });

  /** Mutations: a field in the view of a replaced version; a Download that the gateway refuses. */
  it.each([[null, false], [WHEN, true]])("a replaced version is read-only, and opens the newer one (downloaded: %s)", async (issued_at, file) => {
    await openQuote(quote({ issued_at, replaced_by: { id: "q3", version: 3 } }));
    expect(miniDocument.querySelectorAll("input, textarea")).toHaveLength(0);
    expect(text()).toContain("Version 3 takes the place of this one, so this one does not change now.");
    expect([Boolean(button("Download")), button("Make the next version")]).toEqual([file, undefined]);
    script.push({ status: 200, body: quote({ id: "q3", version: 3 }) });
    await press("Open version 3");
    expect(text()).toContain("Quote, version 3");
  });

  /** Mutations: no first focus in the copy dialog; the focus on the search in the dialog of the next version. */
  it("the copy dialog starts in the Deal field, and the other one on its first control", async () => {
    await openQuote();
    script.push(looks(next()));
    await press("Make the next version");
    expect(firstFocus.on).toBe(true);
    await press("Cancel");
    await press("Copy to a deal");
    expect((firstFocus.on as MiniElement).getAttribute("aria-label")).toBe("The deal that gets the copy");
  });

  /** Mutations: the presses live in the store of one deal; the hook names no account for them. */
  it("a press with a lost answer outlives the card and another deal, and dies with the account", async () => {
    await openQuote();
    const first = id;
    const again = async () => {
      await reopen(first);
      script.push(looks(next()));
      await press("Make the next version");
      return sent.at(-1)!.body!.idem_key;
    };
    script.push(looks(next()), new TypeError("Failed to fetch"));
    await press("Make the next version");
    const key = sent.at(-1)!.body!.idem_key;
    await press("Use the new prices");
    expect(sent.at(-1)!.body!.idem_key).toBe(key);
    await reopen(`d${++deal}`);
    expect(await again()).toBe(key);
    member.organization = { id: "o2" };
    expect(await again()).not.toBe(key);
    member.organization = { id: "o1" };
  });

  /** Mutation: the card that went away counts as one that told the member. */
  it("a slow copy and the Back button use one press, and the next card says so", async () => {
    await openQuote();
    const first = id;
    const pick = async (reply: Reply) => {
      await press("Copy to a deal");
      script[0] = { status: 200, body: { rows: [{ id: "d77", name: "Harbour office" }], total: 1 } };
      await type("The deal that gets the copy", "har");
      await settle(60);
      script.push(reply);
      await act(async () => { miniDocument.querySelector('[role="option"]')!.dispatchEvent(new MiniEvent("mousedown")); });
      await settle();
      // The list reads again after a copy, so the press is not always the last request.
      return sent.filter((one) => one.body?.idem_key).at(-1)!.body!.idem_key;
    };
    const key = await pick(looks(next({ version: 7 })));
    let go = () => {};
    held = new Promise((r) => (go = r));
    script.push({ status: 201, body: quote({ id: "q9", version: 7, deal_id: "d77" }) });
    await press("Use the new prices");
    expect(sent.at(-1)!.body).toMatchObject({ deal_id: "d77", idem_key: key });
    await act(async () => root!.render(<></>));
    go();
    held = null;
    await settle();
    await reopen(first);
    expect(await pick(looks(null, quote({ id: "q9", version: 7, deal_id: "d77" })))).toBe(key);
    expect(text()).toContain("Your earlier press made version 7 on Harbour office.");
  });

  /** Mutation: the words of a new copy for a quote that an older press made. */
  it("a copy that an earlier press made says that later changes are not in it", async () => {
    await openQuote();
    await press("Copy to a deal");
    script[0] = { status: 200, body: { rows: [{ id: "d77", name: "Harbour office" }], total: 1 } };
    await type("The deal that gets the copy", "har");
    await settle(60);
    script.push(looks(null, quote({ id: "q9", version: 7, deal_id: "d77" })));
    await act(async () => { miniDocument.querySelector('[role="option"]')!.dispatchEvent(new MiniEvent("mousedown")); });
    await settle();
    expect(text()).toContain("Your earlier press made version 7 on Harbour office. Changes after that press are not in it. Open that deal");
    expect(text()).not.toContain("Copied to");
  });

  it("copies to another deal, and shows the way to it", async () => {
    await openQuote();
    await press("Copy to a deal");
    expect(sent).toEqual([]);
    // The own deal of the quote is left out.
    script[0] = { status: 200, body: { rows: [{ id: "d1", name: "This deal" }, { id: "d77", name: "Harbour office", organization_name: "Heron Tools" }], total: 2 } };
    await type("The deal that gets the copy", "har");
    await settle(60);
    const options = miniDocument.querySelectorAll('[role="option"]');
    expect(options.map((o) => o.textContent)).toEqual([expect.stringContaining("Harbour office")]);
    script.push(looks(next({ version: 4 })));
    await act(async () => { options[0].dispatchEvent(new MiniEvent("mousedown")); });
    await settle();
    expect(sent.at(-1)!.body).toMatchObject({ deal_id: "d77", dry_run: true });
    script.push({ status: 201, body: quote({ id: "q9", version: 4, deal_id: "d77" }) });
    await press("Use the new prices");
    expect(text()).toContain("Copied to Harbour office as version 4.");
    expect(text()).toContain("Quote, version 1");
    const link = miniDocument.querySelectorAll("a").find((a) => a.textContent === "Open that deal")!;
    expect(link.getAttribute("href")).toBe("/crm?tab=deals&deal=d77");
  });
});

/** Mutations: a late refusal that takes the focus from a box around the form; one that leaves it on the mark. */
it.each(["the box around the form", "All quotes", "the mark"])("a late refusal of a save moves the focus only from the mark or the page: %s", async (where) => {
  await openQuote();
  const name = "Discount on Kite printer, in percent";
  await type(name, "25");
  let go = () => {};
  held = new Promise((r) => (go = r));
  script.push({ status: 422, body: { detail: { code: "discount_needs_approval", message: "Ask an admin.", field: "lines.0.discount_bp" } } });
  await press("Save quote");
  const on = where === "the mark" ? null : (button(where) ?? miniDocument.querySelector("[data-quote-editor]")!);
  if (on) await act(async () => on.focus());
  go();
  held = null;
  await settle();
  expect(text()).toContain("Ask an admin.");
  expect(focusOn() === (on ?? field(name))).toBe(true);
});

it("the list marks a replaced quote, and offers no Delete for it", async () => {
  list = [quote({ id: "q2", version: 2 }), quote({ replaced_by: { id: "q2", version: 2 } })];
  await draw();
  expect([row("q1").textContent.includes("Replaced"), row("q2").textContent.includes("Replaced")]).toEqual([true, false]);
  expect([button("Delete version 1"), button("Delete version 2")].map(Boolean)).toEqual([false, true]);
});

/** Mutation: a Delete on a downloaded row. */
it("the list marks a downloaded quote, and offers no Delete for it", async () => {
  list = [quote({ issued_at: WHEN }), quote({ id: "q2", version: 2 })];
  await draw();
  expect([row("q1").textContent.includes("Downloaded"), row("q2").textContent.includes("Downloaded")]).toEqual([true, false]);
  expect([button("Delete version 1"), button("Delete version 2")].map(Boolean)).toEqual([false, true]);
  // A hidden button keeps the place of Delete, so the sums stand in one line.
  const place = miniDocument.querySelector("[data-quote-no-delete]")!;
  expect([place.getAttribute("aria-hidden"), place.hasAttribute("disabled"), /\binvisible\b/.test(place.getAttribute("class")!)]).toEqual(["true", true, true]);
});

/** Mutations: a row that goes away with no words; a move of the focus. */
it("a quote that is gone says so in the status row, and the focus stays", async () => {
  list = [quote({ version: 3 }), quote({ id: "q2", version: 2 })];
  await draw();
  let go = () => {};
  held = new Promise((r) => (go = r));
  script.push({ status: 404, body: { detail: { code: "quote_not_found", message: "No.", field: null } } });
  await act(async () => row("q1").press());
  const other = miniDocument.createElement("input");
  miniDocument.body.appendChild(other);
  other.focus();
  list = [list[1]];
  go();
  held = null;
  await settle();
  expect(count("data-quote-row")).toBe(1);
  const said = miniDocument.querySelectorAll('[role="status"]').map((p) => p.textContent).filter((t) => t.includes("not there"));
  expect(said).toEqual(["Version 3 is not there any more."]);
  expect(focusOn()).toBe(other);
  miniDocument.body.removeChild(other);
});
