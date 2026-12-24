/**
 * The tests of the save of a quote (`../data.ts`): what one save writes, and what stops it. They import no test
 * library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  createdId, formProblems, linesOf, newQuote, quoteFormOf, quoteRowOf, sameStored, savePlan, type LineForm, type QuoteForm,
} from "../data";
import { sampleRows } from "../samples";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const line = (key: string, item: string, quantity: string, price: string, extra: Partial<LineForm> = {}): LineForm => ({
  key, item, detail: "", unit: "", quantity, price, discount: "", ...extra,
});

const quote = (extra: Partial<QuoteForm> = {}): QuoteForm => ({
  number: "Q-2026-0004", customer: "Meera Iyer", company: "", email: "", phone: "", address: "", issuedOn: "2026-12-12",
  validUntil: "2027-01-11", status: "draft", discount: "", tax: "18", terms: "", lines: [line("a", "Pump", "2", "1500")], ...extra,
});

export default function dataTests({ test, expect }: TestKit): void {
  test("a new quote takes the next number, today, 30 valid days and 18% GST", () => {
    const q = newQuote(["Q-2026-0003"], "2026-12-12");
    expect([q.number, q.issuedOn, q.validUntil, q.tax, q.status, q.lines.length]).toEqual(["Q-2026-0004", "2026-12-12", "2027-01-11", "18", "draft", 1]);
  });

  test("a create sends the quote, each line as new, and the total, with no empty value", () => {
    const plan = savePlan(quote({ lines: [line("a", "Pump", "2", "1500"), line("b", "Fitting", "1", "250.50", { unit: "set", discount: "10" })] }));
    expect(plan.action).toBe("object:quote.create");
    const data = (plan.args as { data: Record<string, unknown> }).data;
    expect(Object.keys(data).includes("company")).toBe(false);
    expect(data.total).toEqual({ minor: 3_80_603, currency: "INR" }); // (Rs 3,000 + Rs 225.45) x 1.18 = Rs 3,806.03
    expect(data.lines).toEqual([
      { data: { item: "Pump", quantity: 2, unit_price: { minor: 1_50_000, currency: "INR" }, position: 1 } },
      { data: { item: "Fitting", unit: "set", quantity: 1, unit_price: { minor: 25_050, currency: "INR" }, discount_percent: 10, position: 2 } },
    ]);
  });

  test("an update is one write: the new and changed lines, and each removed line marked removed", () => {
    const before = quote({ id: "q1", lines: [line("a", "Pump", "2", "1500", { id: "l1" }), line("b", "Valve", "1", "800", { id: "l2" }), line("c", "Hose", "3", "90", { id: "l3" })] });
    const after: QuoteForm = { ...before, lines: [before.lines[0], { ...before.lines[2], quantity: "4" }, line("d", "Clamp", "10", "12")] };
    const plan = savePlan(after, before);
    expect(plan.action).toBe("object:quote.update");
    const args = plan.args as { id: string; data: { lines: { id?: string; data: Record<string, unknown> }[] } };
    expect(args.id).toBe("q1");
    // The hose moved from place 3 to place 2 and changed its quantity. The pump is the same, so it is not sent.
    expect(args.data.lines.map((l) => [l.id ?? "new", l.data.item ?? "-", l.data.position ?? "-"])).toEqual([["l3", "Hose", 2], ["new", "Clamp", 3], ["l2", "-", "-"]]);
    expect(args.data.lines[2].data).toEqual({ removed: true });
  });

  test("a removed line does not read back, and one save changes at most 49 lines", () => {
    expect(linesOf([{ id: "l1", item: "Pump", position: 1 }, { id: "l2", item: "Valve", position: 2, removed: true }]).map((l) => l.id)).toEqual(["l1"]);
    const before = quote({ id: "q1", lines: Array.from({ length: 30 }, (_, i) => line(`o${i}`, `Old ${i}`, "1", "10", { id: `l${i}` })) });
    const after: QuoteForm = { ...before, lines: Array.from({ length: 20 }, (_, i) => line(`n${i}`, `New ${i}`, "1", "10")) };
    expect(formProblems(after, before).lines).toBe("One save changes at most 49 lines. Save the changes you have, then make the rest.");
  });

  test("an update that changes no line sends no lines key, and clears an emptied field", () => {
    const before = quote({ id: "q1", company: "Sahyadri Foods", lines: [line("a", "Pump", "2", "1500", { id: "l1" })] });
    const plan = savePlan({ ...before, company: "  " }, before);
    const data = (plan.args as { data: Record<string, unknown> }).data;
    expect("lines" in data).toBe(false);
    expect(data.company).toBe(null);
  });

  test("the saved form reads back the rows of the door in their order", () => {
    const lines = linesOf([
      { id: "l2", item: "Valve", quantity: 1, unit_price: { minor: 80_000, currency: "INR" }, position: 2 },
      { id: "l1", item: "Pump", quantity: 2, unit_price: { minor: 1_50_000, currency: "INR" }, discount_percent: 5, position: 1 },
    ]);
    expect(lines.map((l) => [l.id, l.item, l.quantity, l.price, l.discount])).toEqual([["l1", "Pump", "2", "1500", "5"], ["l2", "Valve", "1", "800", ""]]);
    const form = quoteFormOf({ id: "q1", number: "Q-1", customer: "Asha", status: "sent", tax_percent: 5, issued_on: "2026-12-01" }, lines);
    expect([form.status, form.tax, form.issuedOn]).toEqual(["sent", "5", "2026-12-01"]);
    expect(quoteRowOf({ id: "q1", status: "lost", total: { minor: 500, currency: "INR" } })).toEqual({
      id: "q1", number: "", customer: "", company: "", email: "", issuedOn: "", validUntil: "", status: "draft", total: 500,
    });
  });

  test("a save stops on a missing customer, a bad email, a bad line and a send with no line", () => {
    const bad = quote({ customer: " ", email: "meera@", lines: [line("a", "", "1", "10"), line("b", "Pump", "two", "10")] });
    expect(formProblems(bad)).toEqual({
      customer: "Name the customer.",
      email: "Enter an email such as name@company.in.",
      "line:a": "Name the item.",
      "line:b": "Enter numbers only.",
    });
    expect(formProblems(quote({ status: "sent", lines: [] }))).toEqual({ lines: "Add at least one line before you send the quote." });
    expect(formProblems(quote({ lines: [line("a", "Pump", "1", "12,50x")] }))).toEqual({ "line:a": "Enter a unit price in rupees, such as 1250.50." });
    expect(formProblems(quote({ validUntil: "2026-12-01" }))).toEqual({ validUntil: "The quote must be valid on the day it is issued." });
    expect(formProblems(quote())).toEqual({});
  });

  test("a create answers its id in either shape", () => {
    expect(createdId({ id: "r1" })).toBe("r1");
    expect(createdId({ record: { id: "r2" } })).toBe("r2");
    expect(createdId(null)).toBe(null);
  });

  test("two reads of one quote are the same, and a new line is a change", () => {
    const record = { id: "q1", number: "Q-1", customer: "Asha", status: "draft" };
    const line = { id: "l1", item: "Valve", quantity: 2, unit_price: { minor: 100, currency: "INR" } };
    const read = (rows: Record<string, unknown>[]) => quoteFormOf(record, linesOf(rows));
    expect(sameStored(read([line]), read([line]))).toBe(true);
    expect(sameStored(read([line]), read([line, { ...line, id: "l2" }]))).toBe(false);
  });

  test("each sample is marked, and its total is the total of its lines", () => {
    const rows = sampleRows("2026-12-12");
    expect(rows.length).toBe(3);
    expect(rows.every((r) => r.sample === true && r.number.startsWith("Q-SAMPLE-"))).toBe(true);
    // 48 x Rs 2,850 + Rs 1,85,000 less 5% + Rs 45,000 = Rs 3,57,550, plus 18% GST.
    expect(rows[0].total).toBe(4_21_909_00);
  });
}
