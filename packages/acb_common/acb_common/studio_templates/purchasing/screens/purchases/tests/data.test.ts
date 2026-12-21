/**
 * The tests of the writes of a purchase request (`../data.ts`): what one save, one approval and one rejection send,
 * and what stops them. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  approvePlan, changedSince, createdId, formProblems, itemsOf, newRequest, nextPo, quotesOf, receivedPlan, rejectPlan, requestFormOf, requestRowOf,
  savePlan, type ItemForm, type QuoteForm, type RequestForm,
} from "../data";
import { sampleForms, sampleRows } from "../samples";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-21";
const BY = { name: "Priya Menon", today: TODAY };

const item = (key: string, name: string, quantity: string, price: string, extra: Partial<ItemForm> = {}): ItemForm => ({
  key, item: name, detail: "", unit: "", quantity, price, ...extra,
});
const quote = (key: string, vendor: string, total: string, extra: Partial<QuoteForm> = {}): QuoteForm => ({
  key, vendor, contact: "", total, deliveryDays: "", terms: "", validUntil: "", note: "", chosen: false, ...extra,
});
const request = (extra: Partial<RequestForm> = {}): RequestForm => ({
  ...newRequest(["PR-2026-0004"], TODAY, { name: "Anjali Rao", email: "anjali@example.in" }),
  title: "Safety shoes", items: [item("i1", "Safety shoes", "25", "1450")], quotes: [quote("q1", "Karam", "38350")], ...extra,
});

export default function dataTests({ test, expect }: TestKit): void {
  test("a new request takes the next number and the name of the member", () => {
    const r = newRequest(["PR-2026-0004"], TODAY, { name: "Anjali Rao", email: "anjali@example.in" });
    expect([r.number, r.requestedBy, r.requesterEmail, r.status, r.items.length, r.quotes.length]).toEqual(["PR-2026-0005", "Anjali Rao", "anjali@example.in", "draft", 1, 0]);
  });

  test("a create sends the request, its sums, each item and each quote in one write, with no empty value", () => {
    const plan = savePlan(request({ quotes: [quote("q1", "Karam", "38,350", { deliveryDays: "4" }), quote("q2", "Udyog", "36250")] }), true, TODAY);
    expect(plan.action).toBe("object:request.create");
    const data = (plan.args as { data: Record<string, unknown> }).data;
    expect([data.status, data.submitted_on, data.quote_count, "team" in data]).toEqual(["submitted", TODAY, 2, false]);
    expect(data.estimate).toEqual({ minor: 36_250_00, currency: "INR" });
    expect(data.lowest_quote).toEqual({ minor: 36_250_00, currency: "INR" });
    expect(data.items).toEqual([{ data: { item: "Safety shoes", quantity: 25, unit_price: { minor: 1_450_00, currency: "INR" }, position: 1 } }]);
    expect(data.quotes).toEqual([
      { data: { vendor: "Karam", total: { minor: 38_350_00, currency: "INR" }, delivery_days: 4, position: 1 } },
      { data: { vendor: "Udyog", total: { minor: 36_250_00, currency: "INR" }, position: 2 } },
    ]);
  });

  test("an update is one write: the changed lines, and each removed item or quote marked removed", () => {
    const before = request({
      id: "r1", status: "submitted", submittedOn: "2026-12-20",
      items: [item("i1", "Shoes", "25", "1450", { id: "l1" }), item("i2", "Socks", "25", "90", { id: "l2" })],
      quotes: [quote("q1", "Karam", "38350", { id: "v1" }), quote("q2", "Udyog", "36250", { id: "v2" })],
    });
    const after: RequestForm = { ...before, items: [{ ...before.items[0], quantity: "30" }], quotes: [before.quotes[0], quote("q3", "Bata", "35000")] };
    const plan = savePlan(after, true, TODAY, before);
    const args = plan.args as { id: string; data: Record<string, unknown> };
    expect([plan.action, args.id, "submitted_on" in args.data]).toEqual(["object:request.update", "r1", false]);
    const lines = (k: string) => (args.data[k] as { id?: string; data: Record<string, unknown> }[]).map((l) => [l.id ?? "new", l.data.item ?? l.data.vendor ?? "-", l.data.removed ?? false]);
    expect(lines("items")).toEqual([["l1", "Shoes", false], ["l2", "-", true]]);
    expect(lines("quotes")).toEqual([["new", "Bata", false], ["v2", "-", true]]);
  });

  test("an update with no changed line sends no lines key, and a rejected request saved again is a draft", () => {
    const before = request({ id: "r1", status: "rejected", rejectionReason: "Too dear", decidedBy: "Priya", items: [item("i1", "Shoes", "25", "1450", { id: "l1" })], quotes: [quote("q1", "Karam", "38350", { id: "v1" })] });
    const data = (savePlan({ ...before, reason: "Cheaper now" }, false, TODAY, before).args as { data: Record<string, unknown> }).data;
    expect(["items" in data, "quotes" in data, data.status, data.decided_by, data.reason]).toEqual([false, false, "draft", null, "Cheaper now"]);
    // A draft keeps the reason of the rejection. A send again clears it with the old decision.
    expect("rejection_reason" in data).toBe(false);
    const sent = (savePlan({ ...before, reason: "Cheaper now" }, true, TODAY, before).args as { data: Record<string, unknown> }).data;
    expect([sent.status, sent.submitted_on, sent.decided_by, sent.decided_on, sent.rejection_reason]).toEqual(["submitted", TODAY, null, null, null]);
  });

  test("a save that does not change the status writes no status, so it never writes over a decision", () => {
    const waiting = request({ id: "r1", status: "submitted", submittedOn: "2026-12-20", items: [item("i1", "Shoes", "25", "1450", { id: "l1" })], quotes: [quote("q1", "Karam", "38350", { id: "v1" })] });
    for (const send of [false, true]) {
      const data = (savePlan({ ...waiting, title: "Shoes, steel toe" }, send, TODAY, waiting).args as { data: Record<string, unknown> }).data;
      expect(["status" in data, "submitted_on" in data, data.title]).toEqual([false, false, "Shoes, steel toe"]);
    }
    const draft = { ...waiting, status: "draft" as const };
    expect((savePlan(draft, false, TODAY, draft).args as { data: Record<string, unknown> }).data.status).toBe(undefined);
    expect((savePlan(draft, true, TODAY, draft).args as { data: Record<string, unknown> }).data.status).toBe("submitted");
  });

  test("a request that changed after the read is stale: a decision, a removed quote, a new total, a chosen mark", () => {
    const read = request({ id: "r1", status: "submitted", items: [item("i1", "Shoes", "25", "1450", { id: "l1" })],
      quotes: [quote("q1", "Karam", "38350", { id: "v1" }), quote("q2", "Udyog", "36250", { id: "v2" })] });
    // A second read gives new React keys. The same record is not stale.
    const again: RequestForm = { ...read, items: read.items.map((i) => ({ ...i, key: `k-${i.key}` })), quotes: read.quotes.map((q) => ({ ...q, key: `k-${q.key}` })) };
    expect(changedSince(read, again)).toBe(false);
    // B approved it: the status, the PO number, the vendor and the chosen mark changed.
    expect(changedSince(read, { ...again, status: "approved", poNumber: "PO-2026-0003", vendor: "Udyog", amount: 36_250_00,
      quotes: again.quotes.map((q) => ({ ...q, chosen: q.id === "v2" })) })).toBe(true);
    expect(changedSince(read, { ...again, status: "rejected" })).toBe(true);
    expect(changedSince(read, { ...again, quotes: [again.quotes[0]] })).toBe(true);
    expect(changedSince(read, { ...again, quotes: [again.quotes[0], { ...again.quotes[1], total: "39000" }] })).toBe(true);
    expect(changedSince(read, { ...again, items: [{ ...again.items[0], quantity: "30" }] })).toBe(true);
    expect(changedSince(read, null)).toBe(true);
  });

  test("a change to any field that a save writes makes the read stale: the header, each item field, each quote field", () => {
    const read = request({ id: "r1", status: "submitted", items: [item("i1", "Shoes", "25", "1450", { id: "l1", unit: "pair", detail: "Steel toe" })],
      quotes: [quote("q1", "Karam", "38350", { id: "v1", terms: "30 days credit", contact: "Ravi", note: "Free socks" })] });
    const head: Partial<RequestForm>[] = [{ title: "Boots" }, { team: "Stores" }, { reason: "Audit" }, { neededBy: "2027-01-05" },
      { number: "PR-2026-0099" }, { requestedBy: "Asha" }, { requesterEmail: "asha@example.in" }, { rejectionReason: "Too dear" }];
    for (const patch of head) expect(changedSince(read, { ...read, ...patch })).toBe(true);
    for (const patch of [{ unit: "box" }, { detail: "Size 9" }, { item: "Boots" }, { price: "1500" }]) {
      expect(changedSince(read, { ...read, items: [{ ...read.items[0], ...patch }] })).toBe(true);
    }
    for (const patch of [{ terms: "Advance" }, { contact: "Meena" }, { note: "" }, { vendor: "Karam Ltd" }, { deliveryDays: "3" }, { validUntil: "2027-01-01" }]) {
      expect(changedSince(read, { ...read, quotes: [{ ...read.quotes[0], ...patch }] })).toBe(true);
    }
  });

  test("a save stops on a missing title, a bad item and a bad or repeated quote, and a send needs an item and a quote", () => {
    const bad = request({ title: " ", items: [item("a", "", "1", "10"), item("b", "Pump", "two", "10"), item("c", "Hose", "1", "1,2x")],
      quotes: [quote("x", "Karam", ""), quote("y", " karam ", "500"), quote("z", "", "500"), quote("w", "Udyog", "500", { deliveryDays: "soon" })] });
    expect(formProblems(bad, false)).toEqual({
      title: "Say what you want to buy.",
      "item:a": "Name the item.",
      "item:b": "Enter a quantity above 0.",
      "item:c": "Enter a price in rupees, such as 1250.50.",
      "quote:x": "Enter the total that the vendor quoted, in rupees.",
      "quote:y": "This vendor already has a quote here. Change that quote instead.",
      "quote:z": "Name the vendor.",
      "quote:w": "Enter the delivery time as a number of days.",
    });
    expect(formProblems(request({ items: [], quotes: [] }), false)).toEqual({});
    expect(formProblems(request({ items: [], quotes: [] }), true)).toEqual({
      items: "Add at least one item before you send the request.",
      quotes: "Add at least one vendor quote. The approver chooses from the quotes.",
    });
    expect(formProblems(request(), true)).toEqual({});
  });

  test("one save changes at most 49 items and quotes", () => {
    const before = request({ id: "r1", items: Array.from({ length: 30 }, (_, i) => item(`o${i}`, `Old ${i}`, "1", "10", { id: `l${i}` })) });
    const after: RequestForm = { ...before, items: Array.from({ length: 20 }, (_, i) => item(`n${i}`, `New ${i}`, "1", "10")) };
    expect(formProblems(after, false, before).items).toBe("One save changes at most 49 items and quotes. Save the changes you have, then make the rest.");
  });

  test("an approval is one write: the status, the PO number, the vendor, its total and the chosen marks", () => {
    const form = request({ id: "r1", status: "submitted", quotes: [quote("q1", "Karam", "38350", { id: "v1", chosen: true }), quote("q2", "Udyog", "36250", { id: "v2" })] });
    const plan = approvePlan(form, "q2", "PO-2026-0003", BY);
    expect(plan?.action).toBe("object:request.update");
    expect(plan?.args).toEqual({
      id: "r1",
      data: {
        status: "approved", po_number: "PO-2026-0003", vendor: "Udyog", amount: { minor: 36_250_00, currency: "INR" },
        decided_by: "Priya Menon", decided_on: TODAY, rejection_reason: null,
        quotes: [{ id: "v1", data: { chosen: false } }, { id: "v2", data: { chosen: true } }],
      },
    });
    expect(approvePlan(form, "nope", "PO-2026-0003", BY)).toBe(null);
    expect(approvePlan({ ...form, id: undefined }, "q2", "PO-2026-0003", BY)).toBe(null);
  });

  test("a rejection needs a reason, and a received mark needs an approved request", () => {
    const form = request({ id: "r1", status: "submitted" });
    expect(rejectPlan(form, " no ", BY)).toBe(null);
    expect(rejectPlan(form, "  Wait for the new lease. ", BY)?.args).toEqual({
      id: "r1", data: { status: "rejected", rejection_reason: "Wait for the new lease.", decided_by: "Priya Menon", decided_on: TODAY },
    });
    expect(receivedPlan(form, TODAY)).toBe(null);
    expect(receivedPlan({ ...form, status: "approved" }, TODAY)?.args).toEqual({ id: "r1", data: { status: "received", received_on: TODAY } });
  });

  test("the next PO number reads the PO numbers of the requests", () => {
    expect(nextPo([{ poNumber: "PO-2026-0002" }, { poNumber: "" }, { poNumber: "PO-2026-0009" }], TODAY)).toBe("PO-2026-0010");
  });

  test("a request reads back from the rows of the door, less each removed line", () => {
    const items = itemsOf([
      { id: "l2", item: "Socks", quantity: 25, unit_price: { minor: 9_000, currency: "INR" }, position: 2 },
      { id: "l1", item: "Shoes", quantity: 25, unit_price: { minor: 1_45_000, currency: "INR" }, position: 1 },
      { id: "l3", item: "Gone", quantity: 1, position: 3, removed: true },
    ]);
    expect(items.map((l) => [l.id, l.item, l.quantity, l.price])).toEqual([["l1", "Shoes", "25", "1450"], ["l2", "Socks", "25", "90"]]);
    const quotes = quotesOf([{ id: "v1", vendor: "Karam", total: { minor: 38_35_000, currency: "INR" }, delivery_days: 4, chosen: true, valid_until: "2027-01-05T00:00:00Z" }]);
    expect([quotes[0].total, quotes[0].deliveryDays, quotes[0].chosen, quotes[0].validUntil]).toEqual(["38350", "4", true, "2027-01-05"]);
    const form = requestFormOf({ id: "r1", number: "PR-1", title: "Shoes", status: "approved", po_number: "PO-2026-0001", amount: { minor: 500, currency: "INR" } }, items, quotes);
    expect([form.status, form.poNumber, form.amount, form.items.length]).toEqual(["approved", "PO-2026-0001", 500, 2]);
    expect(requestRowOf({ id: "r2", status: "lost", quote_count: 3, lowest_quote: { minor: 700, currency: "INR" } })).toEqual({
      id: "r2", number: "", title: "", team: "", requestedBy: "", requesterEmail: "", neededBy: "", status: "draft", submittedOn: "",
      vendor: "", amount: 0, estimate: 0, lowestQuote: 700, quoteCount: 3, poNumber: "", decidedOn: "",
    });
  });

  test("a create answers its id in either shape", () => {
    expect(createdId({ id: "r1" })).toBe("r1");
    expect(createdId({ record: { id: "r2" } })).toBe("r2");
    expect(createdId(null)).toBe(null);
  });

  test("each sample is marked, holds each status, and counts its own sums", () => {
    const forms = sampleForms(TODAY);
    const rows = sampleRows(forms, TODAY);
    expect(rows.every((r) => r.sample === true && r.number.startsWith("PR-SAMPLE-"))).toBe(true);
    expect([...new Set(rows.map((r) => r.status))].sort()).toEqual(["approved", "draft", "received", "rejected", "submitted"]);
    // The laptops: 2 x Rs 92,000 + 2 x Rs 1,800. Sai is the cheapest, but its price expired two days ago.
    expect([rows[0].estimate, rows[0].lowestQuote, rows[0].quoteCount]).toEqual([1_87_600_00, 1_86_900_00, 3]);
    const approved = forms.find((f) => f.status === "approved");
    expect([approved?.poNumber, approved?.vendor, approved?.amount]).toEqual(["PO-SAMPLE-0002", "Airtech Services", 64_900_00]);
  });
}
