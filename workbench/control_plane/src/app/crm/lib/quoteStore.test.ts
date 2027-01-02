/**
 * The store of an open quote (CRX 10g-2, task 7295), on a scripted gateway.
 *
 * Mutations, run by hand: make a new press in `makeAgain`, and "a retry sends the same press"
 * fails. Drop `unsure` after a lost save, and "a lost save may have landed" fails.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const saved = vi.hoisted(() => [] as string[]);
vi.mock("@/lib/export", async (real) => ({ ...(await real<object>()), saveBlob: (_: Blob, name: string) => saved.push(name) }));

import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";

import { BAD_DISCOUNT, createQuoteStore, GONE, holds, ISSUED, isDirty, LINE_IS_NEW, MAKE_DOUBT, MAKE_DOUBT_MIRROR, MAKE_DOUBT_OUT, MAKE_LEFT, NO_DATE, NO_RIGHT, OTHER_QUOTE, PRODUCT_GONE, PRODUCT_GONE_TODAY, replacedWords, SAVE_FAILED, SAVE_UNSURE, SIGNED_OUT, TEMPLATE_GONE } from "./quoteStore";
import { DOWNLOAD_GONE, DOWNLOAD_LEFT, DOWNLOAD_UNSURE, MAKE_UNSURE, MAX_LINES, SAVE_FIRST, type ItemLine, type Quote } from "./quotes";
import type { CatalogProduct } from "./prices";

const NONE = { name: "", address: "", state_code: "", pin: "", gstin: "" };
const item = (id: string, more: Partial<ItemLine> = {}): ItemLine => ({
  id, kind: "item", product_id: `p-${id}`, sku: `SKU-${id}`, name: `Printer ${id}`, hsn_sac: "8485", unit: "NOS", gst_bp: 1800,
  qty: "1", price: "100.00", price_day: "2027-03-10", old_price: false, discount_bp: 0, amount: "100.00", needs_price: false, ...more,
});
const quote = (more: Partial<Quote> = {}): Quote => ({
  id: "q1", deal_id: "d1", number: null, version: 1, currency: "INR", quote_date: "2027-03-10", valid_until: "2027-04-09", issued_at: null, replaced_by: null, state: "priced",
  subtotal: "200.00", item_count: 2, updated_by: "asha@example.com", updated_at: "T1", bill_to: NONE, ship_to: NONE,
  lines: [item("a"), item("b")], ...more,
});
const OFF: NonNullable<Quote["tax"]> = { off: true, reason: "off", place_state: null, rows: [], amount: null, total: null };
const PRODUCT = { id: "p-new", sku: "NEW-1", name: "Scanner", unit: "NOS" } as CatalogProduct;

type Reply = Response | Error;
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const refusal = (status: number, code: string, message: string, field: string | null = null) => json(status, { detail: { code, message, field } });
let script: Reply[];
let sent: { method: string; path: string; body: Record<string, unknown> | null }[];
let hold: Promise<void> | undefined;

beforeEach(() => {
  script = [];
  sent = [];
  hold = undefined;
  saved.length = 0;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    sent.push({ method: init?.method ?? "GET", path: url.replace("/api/crm", ""), body: init?.body ? JSON.parse(String(init.body)) : null });
    const next = script.shift();
    if (!next) throw new Error(`no reply is scripted for ${url}`);
    await hold;
    if (next instanceof Error) throw next;
    return next;
  });
});
afterEach(() => {
  resetAccountLeft();
  vi.unstubAllGlobals();
});

const LOST = () => new TypeError("Failed to fetch");
async function opened(q = quote()) {
  const store = createQuoteStore("d1");
  store.bind("asha@example.com", () => {});
  script.push(json(200, q));
  await store.open(q.id);
  sent = [];
  return store;
}
const keys = (store: ReturnType<typeof createQuoteStore>) => store.get().draft!.lines.map((l) => l.key);
const failed = async (work: Promise<void>) => work.then(() => "", (e: Error) => e.message);
const lines = (n: number) => sent[n].body!.lines as Record<string, unknown>[];

describe("a new quote", () => {
  it("sends one press for a double press, and opens the quote", async () => {
    const store = createQuoteStore("d1");
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(json(201, quote({ lines: [], state: "empty", subtotal: null })));
    const first = store.make("INR");
    const second = store.make("INR");
    go();
    await Promise.all([first, second]);
    expect(sent).toHaveLength(1);
    expect(store.get().openId).toBe("q1");
    expect(isDirty(store.get())).toBe(false);
  });

  it.each([["a lost line", LOST()], ["a 502 with no words", json(502, {})], ["an answer that is no quote", json(201, { ok: true })]])(
    "after %s, a retry sends the same press",
    async (_, reply) => {
      const store = createQuoteStore("d1");
      script.push(reply, json(200, quote()));
      await store.make("INR");
      expect([store.get().making, store.get().makingText]).toEqual(["unsure", MAKE_UNSURE]);
      expect(store.get().openId).toBeNull();
      await store.makeAgain();
      expect(sent[1].body).toEqual(sent[0].body);
      expect(store.get().openId).toBe("q1");
    },
  );

  it("ends the press after a refusal, so the next press has a new key", async () => {
    const store = createQuoteStore("d1");
    script.push(refusal(409, "too_many_quotes", "This deal has 50 quotes."), json(201, quote()));
    await store.make("INR");
    expect([store.get().making, store.get().makingText]).toEqual(["refused", "This deal has 50 quotes."]);
    await store.make("INR");
    expect(sent[1].body!.idem_key).not.toBe(sent[0].body!.idem_key);
  });

  it("keeps the press of an unclear make while another quote opens and closes", async () => {
    const store = createQuoteStore("d1");
    script.push(LOST(), json(200, quote()), json(200, quote({ id: "q2" })));
    await store.make("INR");
    await store.open("q1");
    store.close();
    expect(store.get().making).toBe("unsure");
    await store.makeAgain();
    expect(sent[2].body).toEqual(sent[0].body);
  });
});

describe("a save", () => {
  it("sends the whole quote with no price and no sum, and an empty day as null", async () => {
    const store = await opened();
    const [a] = keys(store);
    store.setLine(a, { qty: " 3 ", discount: "7.5" });
    store.setLine(a, { today: true });
    store.setDay("valid_until", "");
    store.addItem(PRODUCT);
    store.addText("note");
    expect(isDirty(store.get())).toBe(true);
    script.push(json(200, quote({ updated_at: "T2" })));
    await store.save();
    expect(sent[0].body).toEqual({
      updated_at: "T1", quote_date: "2027-03-10", valid_until: null, bill_to: NONE, ship_to: NONE,
      lines: [
        { id: "a", kind: "item", product_id: "p-a", qty: "3", discount_bp: 750, use_today_price: true },
        { id: "b", kind: "item", product_id: "p-b", qty: "1", discount_bp: 0, use_today_price: false },
        { kind: "item", product_id: "p-new", qty: "1", discount_bp: 0, use_today_price: false },
        { kind: "note", text: "" },
      ],
    });
    expect(isDirty(store.get())).toBe(false);
  });

  it("keeps what came during the save, and gives a new line its id", async () => {
    const store = await opened();
    const added = store.addItem(PRODUCT)!;
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(json(200, quote({ updated_at: "T2", lines: [item("a"), item("b"), item("c", { product_id: "p-new" })] })));
    const run = store.save();
    store.setLine(added, { qty: "9" });
    go();
    await run;
    const line = store.get().draft!.lines[2];
    expect([line.key, line.id, line.qty]).toEqual([added, "c", "9"]);
    expect(isDirty(store.get())).toBe(true);
  });

  it.each([
    ["lines.1.qty", "qty"], ["lines.1.discount_bp", "discount"], ["lines.1.product_id", "line"], ["lines.1", "line"], ["lines.1.id", "line"],
  ])("puts a refusal of %s at its line, and a move takes it along", async (field, part) => {
    const store = await opened();
    const b = keys(store)[1];
    store.setLine(b, { qty: "0" });
    script.push(refusal(422, "x", "The gateway says why.", field));
    expect(await failed(store.save())).toBe("Not saved. The gateway says why.");
    expect(store.get().errors).toEqual({ [`${b}.${part}`]: "The gateway says why." });
    expect(store.get().invalidCount).toBe(1);
    store.move(b, -1);
    expect(Object.keys(store.get().errors)).toEqual([`${b}.${part}`]);
    // Only an edit of that place takes its message away. A whole line has three: see the next test.
    const own = { qty: { qty: "2" }, discount: { discount: "" }, line: { today: true } }[part]!;
    if (part !== "line") store.setLine(b, part === "qty" ? { discount: "1" } : { qty: "2" });
    store.setParty("bill_to", "pin", "411002");
    store.setDay("quote_date", "2027-03-11");
    expect([Object.keys(store.get().errors), store.get().refusal]).toEqual([[`${b}.${part}`], "invalid"]);
    store.setLine(b, own);
    expect([store.get().errors, store.get().refusal]).toEqual([{}, null]);
  });

  it.each([{ qty: "2" }, { discount: "3" }, { today: true }])("the edit %o takes away the message of its line", async (patch) => {
    const store = await opened();
    const [a, b] = keys(store);
    store.setLine(a, { qty: "9" });
    script.push(refusal(422, "amount_too_large", "This sum is too large.", "lines.0"));
    await failed(store.save());
    store.setLine(b, { text: "x", qty: "1" });
    expect(store.get().errors).toEqual({ [`${a}.line`]: "This sum is too large." });
    store.setLine(a, patch);
    expect([store.get().errors, store.get().refusal]).toEqual([{}, null]);
  });

  it("a removed line comes back with its message", async () => {
    const store = await opened();
    const [a] = keys(store);
    store.setLine(a, { qty: "0" });
    script.push(refusal(422, "x", "Why.", "lines.0.qty"));
    await failed(store.save());
    const undo = store.remove(a);
    expect([store.get().errors, store.get().refusal]).toEqual([{}, null]);
    expect(undo()).toBe(true);
    expect(store.get()).toMatchObject({ errors: { [`${a}.qty`]: "Why." }, refusal: "invalid", refusalText: "Not saved. Why." });
    // A newer refusal keeps its own words, and the mark comes back all the same.
    const again = store.remove(a);
    script.push(json(403, {}));
    await failed(store.save());
    again();
    expect(store.get()).toMatchObject({ errors: { [`${a}.qty`]: "Why." }, refusal: "blocked", refusalText: NO_RIGHT });
  });

  it("either date takes away the message of the last day, and not of the first", async () => {
    const store = await opened();
    store.setDay("valid_until", "2027-01-01");
    script.push(refusal(422, "x", "Why.", "valid_until"));
    await failed(store.save());
    store.setDay("quote_date", "2026-12-01");
    expect(store.get().errors).toEqual({});
    script.push(refusal(422, "x", "Why.", "quote_date"));
    await failed(store.save());
    store.setDay("valid_until", "2027-06-01");
    expect(store.get().errors).toEqual({ quote_date: "Why." });
  });

  it.each(["bill_to.pin", "ship_to.gstin", "valid_until", "lines"])("keeps the place %s", async (field) => {
    const store = await opened();
    store.setParty("bill_to", "name", "Asha Traders");
    script.push(refusal(422, "x", "Why.", field));
    await failed(store.save());
    expect(store.get().errors).toEqual({ [field]: "Why." });
    expect(store.get().draft!.bill_to.name).toBe("Asha Traders");
  });

  it("checks the date and the percentage before it sends", async () => {
    const store = await opened();
    const [a] = keys(store);
    store.setLine(a, { discount: "7,5" });
    await failed(store.save());
    expect(store.get().errors).toEqual({ [`${a}.discount`]: BAD_DISCOUNT });
    store.setDay("quote_date", "");
    await failed(store.save());
    expect(store.get().errors).toEqual({ quote_date: NO_DATE });
    expect(sent).toHaveLength(0);
  });

  it.each([
    [json(401, { detail: "no" }), SIGNED_OUT, "fault"],
    [json(403, { detail: "no" }), NO_RIGHT, "blocked"],
    [refusal(404, "quote_not_found", "x"), GONE, "blocked"],
    [refusal(409, "mirror_mode_quote", "Zoho owns this CRM."), "Not saved. Zoho owns this CRM.", "blocked"],
    [refusal(503, "store_busy", "The CRM is busy. Try again."), "Not saved. The CRM is busy. Try again.", "fault"],
    [json(500, { detail: "Internal Server Error" }), SAVE_UNSURE, "fault"],
    [LOST(), SAVE_UNSURE, "fault"],
  ])("says it in plain words and keeps the form (%#)", async (reply, words, kind) => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(reply);
    expect(await failed(store.save())).toBe(words);
    expect([store.get().refusal, store.get().draft!.lines[0].qty, store.get().saving]).toEqual([kind, "7", false]);
    expect(isDirty(store.get())).toBe(true);
  });

  it("has words for a refusal with none", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(json(400, {}));
    const words = await failed(store.save());
    expect(words === SAVE_FAILED || words.startsWith("Not saved.")).toBe(true);
  });

  it("sends nothing after the browser moved to another account", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    leaveAccount();
    await failed(store.save());
    expect(sent).toHaveLength(0);
  });
});

describe("a save that somebody else overtook", () => {
  const theirs = () => quote({ updated_at: "T9", updated_by: "ravi@example.com", lines: [item("b", { qty: "4" })], subtotal: "400.00" });
  async function overtaken(more: Partial<Quote> = {}) {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(refusal(409, "quote_changed", "x"), json(200, { ...theirs(), ...more }));
    await failed(store.save());
    sent = [];
    return store;
  }

  it("keeps the form, and says how many lines they removed", async () => {
    const store = await overtaken();
    expect(store.get().conflict).toMatchObject({ gone: 1, mine: false, current: { updated_by: "ravi@example.com" } });
    expect(store.get().draft!.lines[0].qty).toBe("7");
    expect(isDirty(store.get())).toBe(true);
  });

  it("keeps the choice of the GST that the form never showed", async () => {
    const store = await overtaken({ tax: OFF });
    script.push(json(200, quote({ updated_at: "T10", tax: OFF })));
    await store.keepMine();
    expect(sent[0].body!.tax_off).toBe(true);
  });

  it("saves the form over their version, with a gone line as a new one", async () => {
    const store = await overtaken();
    script.push(json(200, quote({ updated_at: "T10" })));
    await store.keepMine();
    expect(sent[0].body!.updated_at).toBe("T9");
    expect(lines(0)[0]).toEqual({ kind: "item", product_id: "p-a", qty: "7", discount_bp: 0, use_today_price: false });
    expect(lines(0)[1]).toMatchObject({ id: "b", qty: "1" });
    expect(store.get().conflict).toBeNull();
  });

  it("shows their version, and the undo gives the typed form back", async () => {
    const store = await overtaken();
    const undo = store.takeTheirs();
    expect(store.get().draft!.lines).toHaveLength(1);
    expect(isDirty(store.get())).toBe(false);
    expect(undo()).toBe(true);
    expect(store.get().draft!.lines[0].qty).toBe("7");
    expect(store.get().conflict).not.toBeNull();
  });

  it("knows a save of this member in another window", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(refusal(409, "quote_changed", "x"), json(200, { ...theirs(), updated_by: "asha@example.com" }));
    await failed(store.save());
    expect(store.get().conflict?.mine).toBe(true);
  });

  it("says so when it cannot read their version, or when the quote is gone", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(refusal(409, "quote_changed", "x"), LOST());
    expect(await failed(store.save())).toContain("cannot read the new version");
    script.push(refusal(409, "quote_changed", "x"), refusal(404, "quote_not_found", "x"));
    expect(await failed(store.save())).toBe(GONE);
    expect(store.get().draft!.lines[0].qty).toBe("7");
  });
});

describe("a lost save may have landed", () => {
  const landed = (qty: string) => quote({ updated_at: "T2", lines: [item("a", { qty }), item("b")], subtotal: "800.00" });

  it("counts as not saved, and the next save sees its own lines", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(LOST());
    await failed(store.save());
    expect([store.get().unsure, isDirty(store.get())]).toEqual([true, true]);
    script.push(refusal(409, "quote_changed", "x"), json(200, landed("7")));
    await store.save();
    expect([store.get().saved!.subtotal, isDirty(store.get()), store.get().conflict]).toEqual(["800.00", false, null]);
  });

  it("puts what was typed after it on top, with no question", async () => {
    const store = await opened();
    const [a] = keys(store);
    store.setLine(a, { qty: "7" });
    script.push(LOST());
    await failed(store.save());
    store.setLine(a, { qty: "8" });
    script.push(refusal(409, "quote_changed", "x"), json(200, landed("7")), json(200, landed("8")));
    await store.save();
    expect(lines(3)[0]).toMatchObject({ id: "a", qty: "8" });
    expect(sent[3].body!.updated_at).toBe("T2");
    expect(isDirty(store.get())).toBe(false);
  });

  it("asks when the version there is of somebody else, even with the same lines", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(LOST());
    await failed(store.save());
    script.push(refusal(409, "quote_changed", "x"), json(200, { ...landed("7"), updated_by: "ravi@example.com" }));
    await failed(store.save());
    expect(store.get().conflict).not.toBeNull();
  });
});

describe("the lines", () => {
  it("move, and stop at each end", async () => {
    const store = await opened();
    const [a, b] = keys(store);
    store.move(a, -1);
    expect(keys(store)).toEqual([a, b]);
    store.move(a, 1);
    expect(keys(store)).toEqual([b, a]);
    store.move(b, 1);
    expect(isDirty(store.get())).toBe(false);
  });

  it("come back to their place by the undo, and not after a save", async () => {
    const store = await opened();
    const [a, b] = keys(store);
    const undo = store.remove(a);
    store.addText("note");
    expect(undo()).toBe(true);
    expect(keys(store).slice(0, 2)).toEqual([a, b]);
    const late = store.remove(a);
    script.push(json(200, quote({ updated_at: "T2", lines: [item("b")] })));
    await store.save();
    expect(late()).toBe(false);
  });

  it(`stop at ${MAX_LINES}`, async () => {
    const store = await opened(quote({ lines: Array.from({ length: MAX_LINES - 1 }, (_, n) => item(`l${n}`)) }));
    expect(store.addText("note")).not.toBeNull();
    expect(store.addItem(PRODUCT)).toBeNull();
    expect(store.get().draft!.lines).toHaveLength(MAX_LINES);
  });
});

describe("a late answer of a form that is closed", () => {
  /** A save of q1 that waits, while the member goes on. `answer` gives it its reply. */
  async function slowSave(...replies: Reply[]) {
    const store = await opened();
    let changes = 0;
    store.bind("asha@example.com", () => { changes++; });
    store.setLine(keys(store)[0], { qty: "7" });
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(...replies);
    const run = store.save().catch(() => {});
    hold = undefined;
    // The slow request took its reply, so each later request takes the next one.
    return { store, changes: () => changes, answer: async () => { go(); await run; } };
  }
  const ANSWERS: [string, () => Reply][] = [
    ["a 200", () => json(200, quote({ updated_at: "T2" }))],
    ["a lost line", LOST],
    ["a 409", () => refusal(409, "quote_changed", "x")],
    ["a 422", () => refusal(422, "x", "Why.", "lines.0.qty")],
    ["a 404", () => refusal(404, "quote_not_found", "x")],
  ];
  const Q2 = () => quote({ id: "q2", version: 2, updated_at: "S1", lines: [item("z")] });

  it.each(ANSWERS)("%s changes nothing of another quote", async (_, reply) => {
    const { store, changes, answer } = await slowSave(reply());
    store.close();
    script.push(json(200, Q2()));
    await store.open("q2");
    store.setLine(keys(store)[0], { qty: "3" });
    const [before, seen, count] = [store.get(), changes(), sent.length];
    await answer();
    expect(store.get()).toBe(before);
    expect(changes()).toBeGreaterThan(seen);
    expect(sent).toHaveLength(count);
    script.push(json(200, Q2()));
    await store.save();
    expect(sent.at(-1)).toMatchObject({ method: "PUT", path: "/quotes/q2", body: { updated_at: "S1", lines: [{ id: "z", qty: "3" }] } });
  });

  it.each(ANSWERS)("%s changes nothing of a new quote", async (_, reply) => {
    const { store, answer } = await slowSave(reply());
    store.close();
    script.push(json(201, quote({ id: "q3", version: 3, lines: [], state: "empty", subtotal: null })));
    await store.make("INR");
    const before = store.get();
    await answer();
    expect(store.get()).toBe(before);
    expect(store.get().openId).toBe("q3");
  });

  it("keeps the choice of the GST that came with the answer, beside words typed meanwhile", async () => {
    const { store, answer } = await slowSave(json(200, quote({ updated_at: "T2", tax: OFF })));
    store.setLine(keys(store)[1], { qty: "5" });
    await answer();
    script.push(json(200, quote({ updated_at: "T3", tax: OFF })));
    await store.save();
    expect(sent.at(-1)!.body).toMatchObject({ updated_at: "T2", tax_off: true });
  });

  it.each(ANSWERS)("%s changes nothing of the same quote, open again", async (_, reply) => {
    const { store, answer } = await slowSave(reply());
    store.close();
    script.push(json(200, quote()));
    await store.open("q1");
    store.setLine(keys(store)[1], { qty: "5" });
    const before = store.get();
    await answer();
    expect(store.get()).toBe(before);
    expect(store.get().draft!.lines.map((l) => l.qty)).toEqual(["1", "5"]);
  });

  it("the read after a 409 lands on no other quote", async () => {
    const { store, answer } = await slowSave(refusal(409, "quote_changed", "x"), json(200, quote({ updated_at: "T9" })));
    let go = () => {};
    hold = new Promise((r) => (go = r));
    const run = answer();
    await new Promise((r) => setTimeout(r, 0));
    hold = undefined;
    store.close();
    script.push(json(200, Q2()));
    await store.open("q2");
    const before = store.get();
    go();
    await run;
    expect(store.get()).toBe(before);
  });

  it("a slow make opens nothing over a quote that is open, and an undo does not bring it back to running", async () => {
    const store = createQuoteStore("d1");
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(json(201, quote({ id: "q3" })));
    const run = store.make("INR");
    hold = undefined;
    script.push(json(200, quote()));
    await store.open("q1");
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(refusal(409, "quote_changed", "x"), json(200, quote({ updated_at: "T9", updated_by: "ravi@example.com" })));
    await failed(store.save());
    const undo = store.takeTheirs();
    go();
    await run;
    expect(store.get().openId).toBe("q1");
    expect(undo()).toBe(true);
    expect(store.get().making).toBe("idle");
  });
});

it("a removed line that comes back after a lost save goes in as a new line", async () => {
  const store = await opened();
  const undo = store.remove(keys(store)[0]);
  script.push(LOST());
  await failed(store.save());
  expect(undo()).toBe(true);
  script.push(refusal(409, "quote_changed", "x"), json(200, quote({ updated_at: "T2", lines: [item("b")] })));
  expect(await failed(store.save())).toBe(LINE_IS_NEW);
  expect(store.get().draft!.lines[0]).toMatchObject({ id: null, product_id: "p-a" });
  expect(sent.filter((s) => s.method === "PUT")).toHaveLength(2);
  script.push(json(200, quote({ updated_at: "T3" })));
  await store.save();
  expect(lines(sent.length - 1)[0]).toEqual({ kind: "item", product_id: "p-a", qty: "1", discount_bp: 0, use_today_price: false });
});

it("a lost save counts as not saved, also when the member types the old value back", async () => {
  const store = await opened();
  store.setLine(keys(store)[0], { qty: "7" });
  script.push(LOST());
  await failed(store.save());
  store.setLine(keys(store)[0], { qty: "1" });
  // The gateway can hold 7 now, so the form is not known to be saved.
  expect(isDirty(store.get())).toBe(true);
});

it("does not take another save of the same member for the lost one", async () => {
  const store = await opened();
  store.setLine(keys(store)[0], { qty: "7" });
  script.push(LOST());
  await failed(store.save());
  // Their other tab saved 9, so the 7 of this page is in no version.
  script.push(refusal(409, "quote_changed", "x"), json(200, quote({ updated_at: "T8", lines: [item("a", { qty: "9" }), item("b")] })));
  await failed(store.save());
  expect(store.get().conflict).toMatchObject({ mine: true });
  expect(store.get().draft!.lines[0].qty).toBe("7");
});

it("asks for today's price once, and keeps a press that came during the save", async () => {
  const store = await opened();
  const [a, b] = keys(store);
  store.setLine(a, { today: true });
  let go = () => {};
  hold = new Promise((r) => (go = r));
  script.push(json(200, quote({ updated_at: "T2" })));
  const run = store.save();
  store.setLine(b, { today: true });
  go();
  await run;
  expect(store.get().draft!.lines.map((l) => l.today)).toEqual([false, true]);
});

it.each(["product_not_found", "product_invalid"])("says %s in words of the screen, at the line", async (why) => {
  const store = await opened();
  const [a] = keys(store);
  const no = () => refusal(422, why, "No product of your organization has this id.", "lines.0.product_id");
  store.setLine(a, { today: true });
  script.push(no());
  await failed(store.save());
  expect(store.get().errors).toEqual({ [`${a}.line`]: PRODUCT_GONE_TODAY });
  const added = store.addItem(PRODUCT)!;
  store.setLine(a, { today: false });
  script.push(refusal(422, why, "x", "lines.2.product_id"));
  await failed(store.save());
  expect(store.get().errors).toEqual({ [`${added}.line`]: PRODUCT_GONE });
});

it("never sends the form of one quote to another", async () => {
  const store = await opened();
  store.setLine(keys(store)[0], { qty: "7" });
  store.get().draft!.quote_id = "q2";
  expect(await failed(store.save())).toBe(OTHER_QUOTE);
  expect(sent).toHaveLength(0);
});

it("names the quote that the member just closed, once", async () => {
  const store = await opened();
  expect(store.takeBack()).toBeNull();
  store.close();
  expect([store.takeBack(), store.takeBack()]).toEqual(["q1", null]);
});

describe("a press with no clear answer", () => {
  it.each([401, 403, 404, 408, 429, 409])("stays through a %i", async (status) => {
    const store = createQuoteStore("d1");
    script.push(LOST(), status === 409 ? refusal(409, "mirror_mode_quote", "Zoho owns this CRM.") : json(status, { detail: "no" }), json(200, quote()));
    await store.make("INR");
    await store.makeAgain();
    // One sentence, and none that says "it was not made".
    expect([store.get().making, store.get().makingText]).toEqual(["unsure", ({ 401: MAKE_DOUBT_OUT, 408: MAKE_UNSURE, 409: MAKE_DOUBT_MIRROR } as Record<number, string>)[status] ?? MAKE_DOUBT]);
    // Also a press of "Make a quote" sends the same key.
    await store.make("INR");
    expect(sent.map((s) => s.body!.idem_key)).toEqual(Array(3).fill(sent[0].body!.idem_key));
    expect(store.get().openId).toBe("q1");
  });

  it("starts with a 408 too, because the request can have landed", async () => {
    const store = createQuoteStore("d1");
    script.push(json(408, {}), json(200, quote()));
    await store.make("INR");
    expect(store.get().making).toBe("unsure");
    expect(store.get().makingText).toBe(MAKE_UNSURE);
    await store.makeAgain();
    expect(sent[1].body).toEqual(sent[0].body);
  });

  it.each([[409, "too_many_quotes"], [422, "currency_invalid"]])("ends at a %i %s, because the key made no quote", async (status, code) => {
    const store = createQuoteStore("d1");
    script.push(LOST(), refusal(status, code, "No."));
    await store.make("INR");
    await store.makeAgain();
    expect(store.get().making).toBe("refused");
  });
});

it("no store of this page writes after the account changed", async () => {
  const store = await opened();
  store.setLine(keys(store)[0], { qty: "7" });
  leaveAccount();
  await failed(store.save());
  const next = createQuoteStore("d2");
  await next.make("INR");
  expect(sent).toHaveLength(0);
  expect([next.get().making, next.get().makingText]).toEqual(["refused", MAKE_LEFT]);
});

it("an answer of an older open changes nothing", async () => {
  const store = createQuoteStore("d1");
  let go = () => {};
  hold = new Promise((r) => (go = r));
  script.push(json(200, quote()));
  const slow = store.open("q1");
  store.close();
  go();
  await slow;
  expect(store.get().openId).toBeNull();
});

/** Mutations: send with unsaved changes; show the old quote after a file; drop the words of a closed form. */
describe("a download", () => {
  const WHEN = "2027-03-11T09:00:00+00:00";
  const pdf = () => new Response("%PDF", { status: 200, headers: { "content-type": "application/pdf", "content-disposition": 'attachment; filename="Quote A version 1 DRAFT.pdf"' } });

  it("saves the file, and shows the quote as the gateway holds it now", async () => {
    const store = await opened();
    script.push(pdf(), json(200, quote({ issued_at: WHEN, subtotal: "9.00" })));
    await store.download();
    expect(sent.map((s) => `${s.method} ${s.path}`)).toEqual(["POST /quotes/q1/pdf", "GET /quotes/q1"]);
    // The page names the version that it shows.
    expect(sent[0].body).toEqual({ updated_at: "T1" });
    expect(saved).toEqual(["Quote A version 1 DRAFT.pdf"]);
    expect([store.get().saved!.issued_at, store.get().saved!.subtotal, store.get().download.words]).toEqual([WHEN, "9.00", ""]);
    // The second one reads nothing again.
    script.push(pdf());
    await store.download();
    expect([sent.length, saved.length]).toEqual([3, 2]);
  });

  it("is over also when the read after it fails", async () => {
    const store = await opened();
    script.push(pdf(), LOST());
    await store.download();
    expect(store.get().saved!.issued_at).not.toBeNull();
    expect(store.get().download).toEqual({ running: false, words: "", mend: null });
  });

  it("asks for a save first, and sends nothing", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    await store.download();
    expect(sent).toHaveLength(0);
    expect(store.get().download.words).toBe(SAVE_FIRST);
    script.push(json(200, quote({ lines: [item("a", { qty: "7" }), item("b")] })));
    await store.save();
    expect(store.get().download.words).toBe("");
  });

  it("takes one press, and no change of the form while it runs", async () => {
    const store = await opened();
    const [a, b] = keys(store);
    const undo = store.remove(b);
    undo();
    const again = store.remove(b);
    again();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(refusal(409, "quote_empty", "This quote has no products."));
    const one = store.download();
    void store.download();
    store.setLine(a, { qty: "7" });
    store.setDay("quote_date", "2027-01-01");
    expect([store.addText("note"), undo()]).toEqual([null, false]);
    await store.save();
    go();
    await one;
    expect(sent).toHaveLength(1);
    expect(isDirty(store.get())).toBe(false);
  });

  it.each([
    [409, "quote_needs_price", "A product in this quote has no price.", null],
    [409, "company_details_missing", "The company details have no legal name.", "details"],
    [409, "company_details_off", "Your organization does not have the company details yet.", null],
    [503, "company_details_unread", "We could not read your company details.", null],
    [429, "pdf_failed", "A PDF is already being made for you.", null],
  ])("a %i %s keeps the words of the gateway and the form", async (status, code, words, mend) => {
    const store = await opened();
    script.push(refusal(status, code, words));
    await store.download();
    expect(store.get().download).toEqual({ running: false, words, mend });
    expect([store.get().saved!.issued_at, sent.length, saved.length]).toEqual([null, 1, 0]);
    // The form is open again.
    store.setLine(keys(store)[0], { qty: "7" });
    expect(isDirty(store.get())).toBe(true);
  });

  /** Mutations: load over typed words; take a late version into another form. */
  it("of a quote that changed offers the new version, and prints nothing", async () => {
    const changed = () => refusal(409, "quote_changed", "This quote changed after you opened it.");
    const store = await opened();
    script.push(changed());
    await store.download();
    expect([store.get().download, saved.length, sent.length]).toEqual([{ running: false, words: "This quote changed after you opened it.", mend: "load" }, 0, 1]);
    // Typed words stay: no read, and the next save asks.
    store.setLine(keys(store)[0], { qty: "7" });
    await store.loadNew();
    expect([sent.length, store.get().draft!.lines[0].qty]).toEqual([1, "7"]);
    store.setLine(keys(store)[0], { qty: "1" });
    script.push(LOST());
    await store.loadNew();
    expect([store.get().download.mend, store.get().saved!.updated_at]).toEqual(["load", "T1"]);
    script.push(json(200, quote({ updated_at: "T2", subtotal: "9.00" })));
    await store.loadNew();
    expect([store.get().saved!.updated_at, store.get().download.words, store.get().loads]).toEqual(["T2", "", 1]);
    script.push(pdf(), json(200, quote({ issued_at: WHEN, updated_at: "T2" })));
    await store.download();
    expect(sent.filter((s) => s.method === "POST").at(-1)!.body).toEqual({ updated_at: "T2" });
    const other = await opened();
    script.push(changed());
    await other.download();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(json(200, quote({ updated_at: "T2" })));
    const late = other.loadNew();
    other.close();
    go();
    await late;
    expect(other.get().openId).toBeNull();
  });

  it("with no clear answer reads if the quote is downloaded now", async () => {
    const store = await opened();
    script.push(new Response("bad gateway", { status: 502 }), json(200, quote({ issued_at: WHEN })));
    await store.download();
    expect([store.get().download.words, store.get().saved!.issued_at, saved.length]).toEqual([DOWNLOAD_UNSURE, WHEN, 0]);
  });

  it("is no file when the answer is not a PDF", async () => {
    const store = await opened();
    script.push(json(200, {}), json(200, quote()));
    await store.download();
    expect([store.get().download.words, saved.length]).toEqual([DOWNLOAD_UNSURE, 0]);
  });

  it("belongs to one account", async () => {
    const store = await opened();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(pdf(), json(200, quote({ issued_at: WHEN })));
    const late = store.download();
    leaveAccount();
    go();
    await late;
    expect([store.get().download.words, saved.length]).toEqual([DOWNLOAD_LEFT, 0]);
    await store.download();
    expect(sent.filter((s) => s.method === "POST")).toHaveLength(1);
  });

  it("of a form that closed gives its file, and its refusal goes to the list", async () => {
    for (const bad of [false, true]) {
      const store = await opened();
      let go = () => {};
      hold = new Promise((r) => (go = r));
      script.push(...(bad ? [refusal(404, "quote_not_found", "No.")] : [pdf(), json(200, quote({ issued_at: WHEN }))]));
      const late = store.download();
      store.close();
      go();
      await late;
      expect([store.get().openId, store.get().saved, store.get().told]).toEqual([null, null, bad ? `Version 1: ${DOWNLOAD_GONE}` : ""]);
    }
    expect(saved).toHaveLength(1);
  });

  /** Mutations: `told` cleared by an open or a close before the member sees it; words that never go. */
  it("keeps its reason until the member is back at the list, through a quote that opens meanwhile", async () => {
    const words = `Version 1: ${DOWNLOAD_GONE}`;
    for (const when of ["open", "opening"] as const) {
      const store = await opened();
      let go = () => {};
      hold = new Promise((r) => (go = r));
      script.push(refusal(404, "quote_not_found", "No."), json(200, quote({ id: "q2", version: 2 })));
      const late = store.download();
      store.close();
      let show = () => {};
      hold = when === "opening" ? new Promise((r) => (show = r)) : undefined;
      const next = store.open("q2");
      if (when === "open") await next;
      go();
      await late;
      show();
      hold = undefined;
      await next;
      expect([when, store.get().openId, store.get().told]).toEqual([when, "q2", words]);
      expect(store.get().download.words).toBe("");
      store.close();
      expect(store.get().told).toBe(words);
      // The member saw it, so the next open clears it.
      script.push(json(200, quote({ id: "q2", version: 2 })));
      await store.open("q2");
      store.close();
      expect(store.get().told).toBe("");
    }
  });

  const BUSY = () => refusal(503, "pdf_failed", "The renderer is busy.");
  const REASON = "Version 1: The renderer is busy.";
  /** A held answer: the next request waits until the function that this gives is called. */
  const holdNext = () => {
    let go = () => {};
    hold = new Promise((r) => (go = r));
    return () => go();
  };

  /** Mutation: no `listStays` in one of the two ways that a make ends in the list. */
  it.each([
    ["is refused", () => refusal(409, "too_many_quotes", "No.")],
    ["gives a quote that does not open", () => json(201, quote({ id: "q2", version: 2 }))],
  ])("fails while a make runs that %s: the reason stands in the list, and does not come back", async (_, answer) => {
    const store = await opened();
    const failNow = holdNext();
    script.push(BUSY(), answer(), json(200, quote({ id: "q3", version: 3 })));
    const late = store.download();
    store.close();
    const makeNow = holdNext();
    const make = store.make("INR", () => "away");
    hold = undefined;
    failNow();
    await late;
    makeNow();
    await make;
    expect([store.get().openId, store.get().told]).toEqual([null, REASON]);
    await store.open("q3");
    store.close();
    expect(store.get().told).toBe("");
  });

  /** Mutation: a make that ends while another quote is open takes the reason away. */
  it("keeps its reason when a make ends behind an open quote", async () => {
    const store = await opened();
    const failNow = holdNext();
    script.push(BUSY(), refusal(409, "too_many_quotes", "No."), json(200, quote({ id: "q3", version: 3 })));
    const late = store.download();
    store.close();
    const makeNow = holdNext();
    const make = store.make("INR");
    hold = undefined;
    await store.open("q3");
    failNow();
    await late;
    makeNow();
    await make;
    store.close();
    expect(store.get().told).toBe(REASON);
  });

  /** Mutation: `withWords` that gives only the new words. */
  it("twice in a row, with nobody at the list, keeps both reasons, the older one first", async () => {
    const store = await opened();
    script.push(BUSY(), json(200, quote({ id: "q2", version: 2 })), refusal(404, "quote_not_found", "No."), json(200, quote({ id: "q3", version: 3 })));
    const failFirst = holdNext();
    const first = store.download();
    store.close();
    hold = undefined;
    await store.open("q2");
    const failSecond = holdNext();
    const second = store.download();
    store.close();
    hold = undefined;
    await store.open("q3");
    failFirst();
    await first;
    failSecond();
    await second;
    const both = `${REASON} Version 2: ${DOWNLOAD_GONE}`;
    expect([store.get().openId, store.get().told]).toEqual(["q3", both]);
    store.close();
    expect(store.get().told).toBe(both);
  });

  it("of a form that closed changes nothing in the quote that is open now, when its file comes late", async () => {
    const store = await opened();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(pdf());
    const late = store.download();
    store.close();
    hold = undefined;
    script.push(json(200, quote({ id: "q2", version: 2 })), json(200, quote({ issued_at: WHEN })));
    await store.open("q2");
    const before = store.get();
    go();
    await late;
    expect(saved).toHaveLength(1);
    expect(store.get()).toBe(before);
  });

  it("of somebody else stops the save, and keeps the typed words", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(refusal(409, "quote_issued", "This quote was downloaded."), json(200, quote({ issued_at: WHEN })));
    expect(await failed(store.save())).toBe(ISSUED);
    expect([store.get().draft!.lines[0].qty, store.get().refusal, store.get().conflict, isDirty(store.get())]).toEqual(["7", "blocked", null, true]);
  });

  /** CRX 10g-5. Mutation: the 409 of a replaced version reads as a plain refusal, with no name of the newer one. */
  it("a next version of somebody else stops the save, keeps the typed words, and names it", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(refusal(409, "quote_replaced", "No."), json(200, quote({ replaced_by: { id: "q4", version: 4 } })));
    expect(await failed(store.save())).toBe(replacedWords(4));
    expect(replacedWords(4)).toContain("Copy what you need, then open version 4 in the list.");
    expect([store.get().draft!.lines[0].qty, store.get().refusal, store.get().conflict, isDirty(store.get())]).toEqual(["7", "blocked", null, true]);
  });

  it("a next version takes the place of the open quote, and waits in the list when the member left", async () => {
    const store = await opened();
    const next = quote({ id: "q2", version: 2 });
    store.arrive(next, "q1");
    expect([store.get().openId, store.get().saved?.version, store.get().loads]).toEqual(["q2", 2, 1]);
    store.close();
    store.arrive(quote({ id: "q3", version: 3 }), "q2");
    expect([store.get().openId, store.get().ready]).toEqual([null, { id: "q3", version: 3, made: true, form: false, failed: null }]);
    // A form with unsaved words stays.
    const other = await opened();
    other.setLine(keys(other)[0], { qty: "7" });
    other.arrive(next, "q1");
    expect([other.get().openId, other.get().draft!.lines[0].qty, other.get().ready?.id]).toEqual(["q1", "7", "q2"]);
  });

  it("after a lost save shows that the save landed", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "7" });
    script.push(LOST());
    expect(await failed(store.save())).toBe(SAVE_UNSURE);
    script.push(refusal(409, "quote_issued", "This quote was downloaded."), json(200, quote({ issued_at: WHEN, lines: [item("a", { qty: "7" }), item("b")] })));
    expect(await failed(store.save())).toBe("");
    expect([store.get().saved!.issued_at, isDirty(store.get())]).toEqual([WHEN, false]);
  });
});

/** Mutation: a row that goes away with no words. */
it("says that a quote is gone, when the member went on to another control", async () => {
  for (const [version, words] of [[4, "Version 4 is not there any more."], [undefined, "That quote is not there any more."]] as const) {
    const store = createQuoteStore("d1");
    let reads = 0;
    store.bind(null, () => reads++);
    script.push(refusal(404, "quote_not_found", "No."));
    await store.open("q1", () => "away", version);
    expect([store.get().told, store.get().openId, store.get().opening, reads]).toEqual([words, null, null, 1]);
    // Once: the next open clears it.
    script.push(LOST());
    await store.open("q2", () => "away", 5);
    expect([store.get().told, store.get().ready!.failed === null]).toEqual(["", false]);
  }
});

describe("an open that got its quote", () => {
  // A read that answers 200 never ends with nothing on the screen (task 7296).
  it.each(["open", "away", "form"] as const)("ends in the form or in an offer (the place: %s)", async (place) => {
    const store = createQuoteStore("deal-1");
    script.push(json(200, quote()));
    await store.open("q1", () => place);
    const { opening, openId, ready } = store.get();
    expect([opening, openId, ready?.id ?? null]).toEqual(place === "open" ? [null, "q1", null] : [null, null, "q1"]);
  });
});

describe("an open of a quote that is gone, while the member does something else", () => {
  /** The list of the deal, with quote 1 ready to open. */
  async function withReady() {
    const store = createQuoteStore("d1");
    let changes = 0;
    store.bind("asha@example.com", () => { changes++; });
    script.push(json(200, quote()));
    await store.open("q1", () => "away");
    expect(store.get().ready?.id).toBe("q1");
    changes = 0;
    return { store, changes: () => changes };
  }

  it("reads the list again", async () => {
    const { store, changes } = await withReady();
    script.push(refusal(404, "quote_not_found", "x"));
    await store.open("q2", () => "away");
    expect([changes(), store.get().opening, store.get().openFailed]).toEqual([1, null, null]);
  });

  it.each(["open", "away", "form"] as const)("takes only its own offer away (the place: %s)", async (place) => {
    const { store } = await withReady();
    script.push(refusal(404, "quote_not_found", "x"), refusal(404, "quote_not_found", "x"));
    await store.open("q2", () => place);
    expect(store.get().ready?.id).toBe("q1");
    await store.open("q1", () => place);
    expect(store.get().ready).toBeNull();
  });
});

describe("an optional product", () => {
  const mixed = (more: Partial<Quote> = {}) => quote({ optional_count: 1, lines: [item("a"), item("x", { optional: true }), item("b")], ...more });

  it("sends its mark, and a changed mark is an unsaved change", async () => {
    const store = await opened(mixed());
    const [a, x] = keys(store);
    store.setLine(a, { optional: true });
    expect(isDirty(store.get())).toBe(true);
    store.setLine(a, { optional: false });
    expect(isDirty(store.get())).toBe(false);
    store.setLine(x, { optional: false });
    store.addItem(PRODUCT);
    script.push(json(200, mixed({ updated_at: "T2" })));
    await store.save();
    expect(lines(0).map((l) => l.optional)).toEqual([false, false, false, false]);
  });

  it("sends no mark to a gateway that does not know it", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "2" });
    script.push(json(200, quote({ updated_at: "T2" })));
    await store.save();
    expect(lines(0).some((l) => "optional" in l)).toBe(false);
  });

  it("moves as each other line, one place at a time", async () => {
    const store = await opened(mixed());
    const [a, x, b] = keys(store);
    store.move(a, 1);
    expect(keys(store)).toEqual([x, a, b]);
    store.move(a, -1);
    expect(isDirty(store.get())).toBe(false);
  });

  it("stays optional when it comes back over the version of somebody else", async () => {
    const store = await opened(mixed());
    store.setLine(keys(store)[0], { qty: "5" });
    const theirs = quote({ optional_count: 0, updated_at: "T2", updated_by: "ravi@example.com" });
    script.push(refusal(409, "quote_changed", "x"), json(200, theirs));
    await failed(store.save());
    script.push(json(200, mixed({ updated_at: "T3" })));
    await store.keepMine();
    const back = lines(sent.length - 1)[1];
    expect([back.product_id, back.optional, "id" in back]).toEqual(["p-x", true, false]);
  });

  it("stays optional when an Undo brings it back", async () => {
    const store = await opened(mixed());
    const undo = store.remove(keys(store)[1]);
    expect(undo()).toBe(true);
    expect(store.get().draft!.lines.map((l) => l.optional)).toEqual([false, true, false]);
    expect(isDirty(store.get())).toBe(false);
  });

  it("with another mark there, a lost save did not land", async () => {
    const store = await opened(mixed());
    const draft = store.get().draft!;
    expect(holds(mixed(), draft)).toBe(true);
    expect(holds(mixed({ lines: [item("a"), item("x"), item("b")] }), draft)).toBe(false);
  });

  /** Mutations: `markOver` gives the mark of the form, in `keepMine` or in `landed`. */
  it("keeps the stored mark, when the gateway of this form gave none", async () => {
    const plain = quote({ lines: [item("a"), item("x"), item("b")] });
    const stored = mixed({ updated_at: "T2", updated_by: "ravi@example.com" });
    const store = await opened(plain);
    store.setLine(keys(store)[0], { qty: "5" });
    script.push(refusal(409, "quote_changed", "x"), json(200, stored));
    await failed(store.save());
    script.push(json(200, mixed({ updated_at: "T3" })));
    await store.keepMine();
    expect(lines(sent.length - 1).map((l) => l.optional)).toEqual([false, true, false]);
    // The same for a word that came while a save ran.
    const { store: other, answer } = await slowMark(plain, stored);
    other.setLine(keys(other)[2], { qty: "7" });
    await answer();
    script.push(json(200, mixed({ updated_at: "T3" })));
    await other.save();
    expect(lines(sent.length - 1).map((l) => l.optional)).toEqual([false, true, false]);
  });
});

/** A save of *first* whose answer *then* waits for `answer`. */
async function slowMark(first: Quote, then: Quote) {
  const store = await opened(first);
  store.setLine(keys(store)[0], { qty: "5" });
  let go = () => {};
  hold = new Promise((r) => (go = r));
  script.push(json(200, then));
  const work = store.save();
  return { store, answer: async () => { go(); hold = undefined; await work; } };
}

describe("the own words of a quote", () => {
  const NO_TERMS = { payment_terms: "", delivery_terms: "", warranty: "" };
  const own = (terms: Partial<typeof NO_TERMS> = {}, more: Partial<Quote> = {}) => quote({ terms: { ...NO_TERMS, ...terms }, ...more });

  it("is an unsaved change, and a save sends each of the three", async () => {
    const store = await opened(own({ warranty: "1 year" }));
    store.setTerm("payment_terms", "Half now");
    expect(isDirty(store.get())).toBe(true);
    script.push(json(200, own({ payment_terms: "Half now", warranty: "1 year" }, { updated_at: "T2" })));
    await store.save();
    expect(sent[0].body!.terms).toEqual({ payment_terms: "Half now", delivery_terms: "", warranty: "1 year" });
    expect(isDirty(store.get())).toBe(false);
  });

  it("sends no terms to a gateway that does not know them", async () => {
    const store = await opened();
    store.setLine(keys(store)[0], { qty: "2" });
    script.push(json(200, own({ warranty: "1 year" }, { updated_at: "T2" })));
    await store.save();
    expect(sent[0].body).not.toHaveProperty("terms");
    expect(store.get().draft!.terms.warranty).toBe("1 year");
  });

  it("with another word there, a lost save did not land", async () => {
    const draft = (await opened(own({ warranty: "1 year" }))).get().draft!;
    expect([own({ warranty: "1 year " }), own({ warranty: "2 years" }), own({ warranty: "1 year", delivery_terms: "x" }), quote()].map((q) => holds(q, draft))).toEqual([true, false, false, true]);
  });

  it("puts the refusal of a word at its field, and an edit there clears it", async () => {
    const store = await opened(own());
    store.setTerm("warranty", "1 year");
    script.push(refusal(422, "terms_need_admin", "Only an admin changes the terms.", "terms.warranty"));
    await failed(store.save());
    expect(store.get().errors).toEqual({ "terms.warranty": "Only an admin changes the terms." });
    store.setTerm("payment_terms", "x");
    expect(store.get().errors).not.toEqual({});
    store.setTerm("warranty", "");
    expect(store.get().errors).toEqual({});
  });

  /** Mutation: the old words of the form go over the new ones. Then a member who is no admin can never save. */
  it("keeps a new word of somebody else that this member did not change", async () => {
    const store = await opened(own({ warranty: "1 year" }));
    store.setTerm("payment_terms", "Half now");
    const theirs = own({ payment_terms: "All now", warranty: "2 years" }, { updated_at: "T2", updated_by: "ravi@example.com" });
    script.push(refusal(409, "quote_changed", "x"), json(200, theirs));
    await failed(store.save());
    expect(store.get().conflict!.terms).toEqual(["warranty"]);
    script.push(json(200, own({}, { updated_at: "T3" })));
    await store.keepMine();
    expect(sent.at(-1)!.body!.terms).toEqual({ payment_terms: "Half now", delivery_terms: "", warranty: "2 years" });
  });

  it("says nothing of the terms in a conflict that did not touch them", async () => {
    const store = await opened(own());
    store.setTerm("payment_terms", "Half now");
    script.push(refusal(409, "quote_changed", "x"), json(200, own({}, { updated_at: "T2", updated_by: "ravi@example.com" })));
    await failed(store.save());
    expect(store.get().conflict!.terms).toEqual([]);
  });

  /** Mutations: `landed` takes the stored words over the typed ones, or keeps the empty ones of an old gateway. */
  it.each([[own({ warranty: "1 year" }), "2 years"], [quote(), "1 year"]])("an answer keeps a term typed meanwhile, or brings the first ones", async (first, want) => {
    const { store, answer } = await slowMark(first, own({ warranty: "1 year" }, { updated_at: "T2" }));
    store.setLine(keys(store)[0], { qty: "9" });
    if (first.terms) store.setTerm("warranty", "2 years");
    await answer();
    expect(store.get().draft!.terms.warranty).toBe(want);
  });
});

describe("a quote from a template", () => {
  const GONE_409 = (...ids: string[]) =>
    json(409, { detail: { code: "template_product_gone", message: "Your CRM does not have these products now.", field: "without_gone", products: ids.map((product_id) => ({ product_id, sku: null, name: `Bolt ${product_id} (100)` })) } });

  it("names the template in the press, and a retry sends the same one", async () => {
    const store = createQuoteStore("d1");
    script.push(LOST(), json(200, quote()));
    await store.make("INR", undefined, { template_id: "t1" });
    await store.makeAgain();
    expect(sent[0].body).toMatchObject({ template_id: "t1" });
    expect(sent[1].body).toEqual(sent[0].body);
    expect(store.get().openId).toBe("q1");
  });

  /** Mutations: the accepted ids of before get lost; an id goes along with no press of the member. */
  it("goes on without the products that are gone, and only those that the member saw", async () => {
    const store = createQuoteStore("d1");
    script.push(GONE_409("p1"), GONE_409("p2"), json(201, quote()));
    await store.make("INR", undefined, { template_id: "t1" });
    expect(sent[0].body).not.toHaveProperty("without_gone");
    expect([store.get().making, store.get().makingText]).toEqual(["refused", TEMPLATE_GONE]);
    expect(store.get().gone).toEqual({ from: { template_id: "t1", without_gone: ["p1"] }, names: ["Bolt p1 (100)"] });
    // A quote that did not open keeps the words, the names and the way on together.
    script.unshift(json(403, {}));
    await store.open("q1");
    store.close();
    expect([store.get().makingText, store.get().gone?.names]).toEqual([TEMPLATE_GONE, ["Bolt p1 (100)"]]);
    sent.splice(1);
    await store.make("INR", undefined, store.get().gone!.from);
    expect(store.get().gone).toEqual({ from: { template_id: "t1", without_gone: ["p1", "p2"] }, names: ["Bolt p2 (100)"] });
    await store.make("INR", undefined, store.get().gone!.from);
    expect(sent[2].body).toMatchObject({ template_id: "t1", without_gone: ["p1", "p2"] });
    expect(sent[2].body!.idem_key).not.toBe(sent[1].body!.idem_key);
    expect([store.get().gone, store.get().openId]).toEqual([null, "q1"]);
  });

  it("after a lost answer, an older gateway that does not know the key proves nothing", async () => {
    const store = createQuoteStore("d1");
    script.push(LOST(), json(422, { detail: [{ type: "extra_forbidden", loc: ["body", "template_id"], msg: "Extra inputs are not permitted" }] }));
    await store.make("INR", undefined, { template_id: "t1" });
    await store.makeAgain();
    expect(store.get().making).toBe("unsure");
  });

  it("after a lost answer, a refused template proves that there is no quote", async () => {
    const store = createQuoteStore("d1");
    script.push(LOST(), refusal(404, "template_not_found", "This template was deleted."));
    await store.make("INR", undefined, { template_id: "t1" });
    await store.makeAgain();
    expect([store.get().making, store.get().makingText]).toEqual(["refused", "This template was deleted."]);
  });
});
