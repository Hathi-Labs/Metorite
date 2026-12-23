/**
 * The tests of the writes of an expense claim (`../data.ts`): what one save, one decision and one payment send, what
 * stops them, who may decide, and when a read is stale. They import no test library: vitest's `it` and `expect` fit
 * the `TestKit`.
 */
import {
  approvePlan, changedSince, claimFormOf, claimRowOf, createdId, decisionBlock, formProblems, linesOf, mayEdit, newClaim, NO_CLAIMANT, NO_VIEWER,
  paidPlan, paidProblems, receiptsOf, rejectPlan, savePlan, type ClaimForm, type LineForm, type Receipt,
} from "../data";
import { copyOfSample, sampleForms, sampleRows } from "../samples";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-21";
const ANJALI = { name: "Anjali Rao", email: "anjali@example.in" };
const PRIYA = { name: "Priya Menon", email: "priya@example.in", today: TODAY };
const R1 = "file-r1";
const R2 = "file-r2";

const line = (key: string, amount: string, extra: Partial<LineForm> = {}): LineForm => ({
  key, spentOn: "2026-12-15", category: "travel", amount, reason: "Train to Pune", ...extra,
});
const receipt = (id: string | null, name = ""): Receipt => ({ key: `r-${id ?? name}`, id, name, mime: "", size: 0 });
const claim = (extra: Partial<ClaimForm> = {}): ClaimForm => ({
  ...newClaim(["CLM-2026-0004"], TODAY, ANJALI), title: "Client visit", lines: [line("a", "1840")], ...extra,
});
const dataOf = (args: Record<string, unknown>) => args.data as Record<string, unknown>;

export default function dataTests({ test, expect }: TestKit): void {
  test("a new claim takes the next number and the name and email of the member", () => {
    const c = newClaim(["CLM-2026-0004"], TODAY, ANJALI);
    expect([c.number, c.claimant, c.claimantEmail, c.status, c.lines.length, c.lines[0].spentOn, c.receipts.length])
      .toEqual(["CLM-2026-0005", "Anjali Rao", "anjali@example.in", "draft", 1, TODAY, 0]);
  });

  test("a create sends the claim, its total, each expense and each uploaded receipt in one write, with no empty value", () => {
    const form = claim({ lines: [line("a", "1,840"), line("b", "620", { category: "local", reason: "Cab" })], receipts: [receipt(R1, "bill.pdf"), receipt(null, "preview.png")] });
    const plan = savePlan(form, true, TODAY);
    expect(plan.action).toBe("object:claim.create");
    const data = dataOf(plan.args);
    expect([data.status, data.submitted_on, data.line_count, "team" in data, "note" in data]).toEqual(["submitted", TODAY, 2, false, false]);
    expect(data.total).toEqual({ minor: 2_460_00, currency: "INR" });
    // A pick of the draft preview has no id, so it is never written.
    expect(data.receipts).toEqual([{ id: R1 }]);
    expect(data.lines).toEqual([
      { data: { spent_on: "2026-12-15", category: "travel", amount: { minor: 1_840_00, currency: "INR" }, reason: "Train to Pune", position: 1 } },
      { data: { spent_on: "2026-12-15", category: "local", amount: { minor: 620_00, currency: "INR" }, reason: "Cab", position: 2 } },
    ]);
    expect("receipts" in dataOf(savePlan(claim(), false, TODAY).args)).toBe(false);
  });

  test("an update is one write: the changed expenses, each removed one marked removed, and always the receipts", () => {
    const before = claim({ id: "c1", status: "submitted", submittedOn: "2026-12-20",
      lines: [line("a", "1840", { id: "l1" }), line("b", "620", { id: "l2" })], receipts: [receipt(R1)] });
    const after: ClaimForm = { ...before, lines: [{ ...before.lines[0], amount: "1900" }, line("c", "300", { reason: "Lunch", category: "meals" })], receipts: [receipt(R1), receipt(R2, "hotel.pdf")] };
    const plan = savePlan(after, true, TODAY, before);
    const args = plan.args as { id: string; data: Record<string, unknown> };
    expect([plan.action, args.id, "status" in args.data, "submitted_on" in args.data]).toEqual(["object:claim.update", "c1", false, false]);
    const lines = (args.data.lines as { id?: string; data: Record<string, unknown> }[]).map((l) => [l.id ?? "new", l.data.reason ?? "-", l.data.removed ?? false]);
    expect(lines).toEqual([["l1", "Train to Pune", false], ["new", "Lunch", false], ["l2", "-", true]]);
    expect(args.data.receipts).toEqual([{ id: R1 }, { id: R2 }]);
    // With no change to an expense, the update sends no lines key. It still names the receipts, so the platform holds
    // the time of the claim that its card read.
    const plain = dataOf(savePlan({ ...before, title: "Client visit, Pune" }, true, TODAY, before).args);
    expect(["lines" in plain, plain.receipts, plain.title]).toEqual([false, [{ id: R1 }], "Client visit, Pune"]);
  });

  test("a rejected claim saved again is a draft, and a send again clears the old decision", () => {
    const before = claim({ id: "c1", status: "rejected", rejectionReason: "No receipt", decidedBy: "Priya", decidedByEmail: "priya@example.in", lines: [line("a", "1840", { id: "l1" })] });
    const draft = dataOf(savePlan({ ...before, note: "Receipt added" }, false, TODAY, before).args);
    expect([draft.status, draft.decided_by, draft.decided_by_email, draft.decided_on, "rejection_reason" in draft]).toEqual(["draft", null, null, null, false]);
    const sent = dataOf(savePlan({ ...before, note: "Receipt added" }, true, TODAY, before).args);
    expect([sent.status, sent.submitted_on, sent.rejection_reason]).toEqual(["submitted", TODAY, null]);
  });

  test("a later send of a claim that an earlier save made a draft clears the old reason and the old decision", () => {
    // The first save after the rejection made it a draft, and kept the reason so that the member can act on it.
    const draft = claim({ id: "c1", status: "draft", rejectionReason: "No receipt", decidedBy: "", lines: [line("a", "1840", { id: "l1" })] });
    const saved = dataOf(savePlan(draft, false, TODAY, draft).args);
    expect("rejection_reason" in saved).toBe(false);
    const sent = dataOf(savePlan(draft, true, TODAY, draft).args);
    expect([sent.status, sent.submitted_on, sent.rejection_reason, sent.decided_by, sent.decided_by_email, sent.decided_on])
      .toEqual(["submitted", TODAY, null, null, null, null]);
    // A first send of a new claim writes no empty value.
    const created = dataOf(savePlan(claim(), true, TODAY).args);
    expect(["rejection_reason", "decided_by", "decided_by_email", "decided_on"].some((k) => k in created)).toBe(false);
  });

  test("a save that does not change the status writes no status, so it never writes over a decision", () => {
    const waiting = claim({ id: "c1", status: "submitted", submittedOn: "2026-12-20", lines: [line("a", "1840", { id: "l1" })] });
    for (const send of [false, true]) {
      expect("status" in dataOf(savePlan({ ...waiting, title: "Pune" }, send, TODAY, waiting).args)).toBe(false);
    }
    const draft = { ...waiting, status: "draft" as const };
    expect(dataOf(savePlan(draft, false, TODAY, draft).args).status).toBe(undefined);
    expect(dataOf(savePlan(draft, true, TODAY, draft).args).status).toBe("submitted");
  });

  test("a save stops on a missing title and on each bad expense, and a send needs an expense", () => {
    const bad = claim({ title: " ", lines: [
      line("a", "100", { spentOn: "" }), line("b", "100", { spentOn: "2026-12-22" }), line("c", "100", { category: "" }),
      line("d", "0"), line("e", "1,2x"), line("f", "100", { reason: " " }),
    ], receipts: Array.from({ length: 21 }, (_, i) => receipt(`id-${i}`)) });
    expect(formProblems(bad, false, TODAY)).toEqual({
      title: "Give the claim a short title, such as Client visit to Pune.",
      "line:a": "Enter the day of the expense.",
      "line:b": "The day of an expense cannot be after today.",
      "line:c": "Choose a category.",
      "line:d": "Enter the amount in rupees, such as 1250.50.",
      "line:e": "Enter the amount in rupees, such as 1250.50.",
      "line:f": "Say what the expense was for.",
      receipts: "A claim holds up to 20 receipts.",
    });
    expect(formProblems(claim({ lines: [] }), false, TODAY)).toEqual({});
    expect(formProblems(claim({ lines: [] }), true, TODAY)).toEqual({ lines: "Add at least one expense before you send the claim." });
    expect(formProblems(claim(), true, TODAY)).toEqual({});
  });

  test("a claim holds 30 expenses, and one save changes at most 49 of them", () => {
    expect(formProblems(claim({ lines: Array.from({ length: 31 }, (_, i) => line(`n${i}`, "10")) }), false, TODAY).lines)
      .toBe("A claim holds up to 30 expenses. Make a second claim for the rest.");
    const before = claim({ id: "c1", lines: Array.from({ length: 30 }, (_, i) => line(`o${i}`, "10", { id: `l${i}` })) });
    const after: ClaimForm = { ...before, lines: Array.from({ length: 20 }, (_, i) => line(`n${i}`, "10")) };
    expect(formProblems(after, false, TODAY, before).lines).toBe("One save changes at most 49 expenses. Save the changes you have, then make the rest.");
  });

  test("the person who filed a claim cannot decide it, and an unknown viewer cannot decide at all", () => {
    const form = claim({ id: "c1", status: "submitted" });
    expect(decisionBlock(form, " Anjali@Example.in ")).toBe("You filed this claim, so another person decides it.");
    expect(decisionBlock(form, "")).toBe("The app cannot tell who you are, so it cannot take your decision. Open the app again from Metorite.");
    expect(decisionBlock(form, "priya@example.in")).toBe(null);
    // So no plan of a decision exists for the claimant.
    const own = { ...PRIYA, email: "anjali@example.in" };
    expect([approvePlan(form, own), rejectPlan(form, "Missing bill", own), paidPlan({ ...form, status: "approved" }, TODAY, "UTR 123", own)]).toEqual([null, null, null]);
  });

  test("a claim that names no person who filed it cannot be decided, by anybody", () => {
    for (const email of ["", "   "]) {
      const form = claim({ id: "c1", status: "submitted", claimant: "", claimantEmail: email });
      expect(decisionBlock(form, "priya@example.in")).toBe(NO_CLAIMANT);
      expect(decisionBlock(form, "")).toBe(NO_VIEWER);
      expect([approvePlan(form, PRIYA), rejectPlan(form, "Missing bill", PRIYA), paidPlan({ ...form, status: "approved" }, TODAY, "UTR 123", PRIYA)])
        .toEqual([null, null, null]);
    }
  });

  test("only the person who filed an open claim may change it, and a viewer with no email changes no claim", () => {
    const form = claim({ id: "c1", status: "draft" });
    expect(mayEdit(form, " Anjali@Example.in ")).toBe(true);
    expect(mayEdit({ ...form, status: "rejected" }, "anjali@example.in")).toBe(true);
    expect(mayEdit({ ...form, status: "approved" }, "anjali@example.in")).toBe(false);
    expect(mayEdit(form, "priya@example.in")).toBe(false);
    expect(mayEdit(form, "")).toBe(false);
    expect(mayEdit(form, "  ")).toBe(false);
    // A claim that names no person: nobody changes it, also a viewer with no email.
    expect(mayEdit({ ...form, claimantEmail: "" }, "")).toBe(false);
    expect(mayEdit({ ...form, claimantEmail: "" }, "priya@example.in")).toBe(false);
    // A new claim of a viewer with no email names nobody, so it is not the viewer's to change either.
    expect(mayEdit(newClaim([], TODAY, null), "")).toBe(false);
    expect(mayEdit(newClaim([], TODAY, { name: "Asha" }), "")).toBe(false);
  });

  test("an approval and a rejection are one write each, and each names the receipts", () => {
    const form = claim({ id: "c1", status: "submitted", receipts: [receipt(R1)] });
    expect(approvePlan(form, PRIYA)?.args).toEqual({
      id: "c1", data: { status: "approved", decided_by: "Priya Menon", decided_by_email: "priya@example.in", decided_on: TODAY, rejection_reason: null, receipts: [{ id: R1 }] },
    });
    expect(rejectPlan(form, " no ", PRIYA)).toBe(null);
    expect(rejectPlan(form, "  The hotel bill is missing. ", PRIYA)?.args).toEqual({
      id: "c1", data: { status: "rejected", rejection_reason: "The hotel bill is missing.", decided_by: "Priya Menon", decided_by_email: "priya@example.in", decided_on: TODAY, receipts: [{ id: R1 }] },
    });
    expect(approvePlan({ ...form, status: "draft" }, PRIYA)).toBe(null);
    expect(approvePlan({ ...form, id: undefined }, PRIYA)).toBe(null);
  });

  test("a payment needs an approved claim, a day that is not after today or before the approval, and a reference", () => {
    const form = claim({ id: "c1", status: "approved", decidedOn: "2026-12-18", receipts: [receipt(R1)] });
    expect(paidProblems(form, "", "", TODAY)).toEqual({ paidOn: "Enter the day of the payment.", reference: "Enter the payment reference, such as the UTR number of the transfer." });
    expect(paidProblems(form, "2026-12-22", "UTR 1", TODAY).paidOn).toBe("The day of the payment cannot be after today.");
    expect(paidProblems(form, "2026-12-17", "UTR 1", TODAY).paidOn).toBe("The day of the payment cannot be before the approval.");
    // An approver ahead of finance approved on the tomorrow of finance: today is still a day that can go.
    expect(paidProblems({ decidedOn: "2026-12-22" }, TODAY, "UTR 1", TODAY)).toEqual({});
    expect(paidProblems({ decidedOn: "2026-12-22" }, "2026-12-20", "UTR 1", TODAY).paidOn).toBe("The day of the payment cannot be before the approval.");
    expect(paidPlan(form, "2026-12-20", "ab", PRIYA)).toBe(null);
    expect(paidPlan({ ...form, status: "submitted" }, "2026-12-20", "UTR 1", PRIYA)).toBe(null);
    expect(paidPlan(form, "2026-12-20", " UTR HDFC0001 ", PRIYA)?.args).toEqual({
      id: "c1", data: { status: "paid", paid_on: "2026-12-20", payment_ref: "UTR HDFC0001", paid_by: "Priya Menon", receipts: [{ id: R1 }] },
    });
  });

  test("a claim that changed after the read is stale: a decision, a payment, an expense, a receipt", () => {
    const read = claim({ id: "c1", status: "submitted", lines: [line("a", "1840", { id: "l1" })], receipts: [receipt(R1)] });
    // A second read gives new React keys. The same record is not stale.
    const again: ClaimForm = { ...read, lines: read.lines.map((l) => ({ ...l, key: `k-${l.key}` })), receipts: read.receipts.map((r) => ({ ...r, key: `k-${r.key}` })) };
    expect(changedSince(read, again)).toBe(false);
    expect(changedSince(read, { ...again, status: "approved", decidedBy: "Priya", decidedOn: TODAY })).toBe(true);
    expect(changedSince(read, { ...again, status: "paid", paidOn: TODAY, paymentRef: "UTR 1" })).toBe(true);
    expect(changedSince(read, { ...again, lines: [] })).toBe(true);
    expect(changedSince(read, { ...again, receipts: [] })).toBe(true);
    expect(changedSince(read, { ...again, receipts: [...again.receipts, receipt(R2)] })).toBe(true);
    expect(changedSince(read, null)).toBe(true);
  });

  test("a change to any field that a save writes makes the read stale: the header and each field of an expense", () => {
    const read = claim({ id: "c1", status: "submitted", team: "Sales", note: "Pune", lines: [line("a", "1840", { id: "l1" })] });
    const head: Partial<ClaimForm>[] = [{ title: "Mumbai" }, { team: "Ops" }, { note: "" }, { number: "CLM-2026-0099" },
      { claimant: "Asha" }, { claimantEmail: "asha@example.in" }, { rejectionReason: "No bill" }, { submittedOn: "2026-12-19" },
      { decidedByEmail: "x@example.in" }, { paidBy: "Kiran" }];
    for (const patch of head) expect(changedSince(read, { ...read, ...patch })).toBe(true);
    // A save writes the stored total and the count of expenses too, so a change to either one is stale.
    expect(changedSince(read, { ...read, storedTotal: read.storedTotal + 1 })).toBe(true);
    expect(changedSince(read, { ...read, storedLineCount: read.storedLineCount + 1 })).toBe(true);
    for (const patch of [{ spentOn: "2026-12-14" }, { category: "meals" as const }, { amount: "1841" }, { reason: "Bus" }]) {
      expect(changedSince(read, { ...read, lines: [{ ...read.lines[0], ...patch }] })).toBe(true);
    }
  });

  test("a claim reads back from the rows of the door, less each removed expense", () => {
    const lines = linesOf([
      { id: "l2", spent_on: "2026-12-16T00:00:00Z", category: "meals", amount: { minor: 780_00, currency: "INR" }, reason: "Lunch", position: 2 },
      { id: "l1", spent_on: "2026-12-15", category: "travel", amount: { minor: 1_840_50, currency: "INR" }, reason: "Train", position: 1 },
      { id: "l3", reason: "Gone", position: 3, removed: true },
      { id: "l4", category: "boat", reason: "Odd", position: 4 },
    ]);
    expect(lines.map((l) => [l.id, l.spentOn, l.category, l.amount, l.reason])).toEqual([
      ["l1", "2026-12-15", "travel", "1840.5", "Train"], ["l2", "2026-12-16", "meals", "780", "Lunch"], ["l4", "", "", "", "Odd"],
    ]);
    expect(receiptsOf([{ id: R1 }, { name: "x" }, null]).map((r) => r.id)).toEqual([R1]);
    const form = claimFormOf({ id: "c1", number: "CLM-1", status: "paid", paid_on: "2026-12-20", payment_ref: "UTR 1", receipts: [{ id: R1 }, { id: R2 }],
      total: { minor: 2_620_50, currency: "INR" }, line_count: 2 }, lines);
    expect([form.status, form.paidOn, form.paymentRef, form.receipts.length, form.lines.length]).toEqual(["paid", "2026-12-20", "UTR 1", 2, 3]);
    expect([form.storedTotal, form.storedLineCount]).toEqual([2_620_50, 2]);
    expect([claimFormOf({}, []).storedTotal, claimFormOf({}, []).storedLineCount]).toEqual([0, 0]);
    expect(claimRowOf({ id: "c2", status: "lost", line_count: 3, total: { minor: 700, currency: "INR" }, receipts: [{ id: R1 }] })).toEqual({
      id: "c2", number: "", title: "", claimant: "", claimantEmail: "", team: "", status: "draft", submittedOn: "", total: 700,
      lineCount: 3, receiptCount: 1, decidedOn: "", paidOn: "", paymentRef: "",
    });
  });

  test("a create answers its id in either shape", () => {
    expect(createdId({ id: "c1" })).toBe("c1");
    expect(createdId({ record: { id: "c2" } })).toBe("c2");
    expect(createdId(null)).toBe(null);
  });

  test("each sample is marked, holds each status, holds no receipt, and some are in the name of the viewer", () => {
    const meera = { name: "Meera Shah", email: "meera@example.in" };
    const forms = sampleForms(TODAY, meera);
    const rows = sampleRows(forms);
    expect(rows.every((r) => r.sample === true && r.number.startsWith("CLM-SAMPLE-"))).toBe(true);
    expect([...new Set(rows.map((r) => r.status))].sort()).toEqual(["approved", "draft", "paid", "rejected", "submitted"]);
    expect(rows.every((r) => r.receiptCount === 0)).toBe(true);
    expect(rows.filter((r) => r.claimantEmail === meera.email).map((r) => r.claimant)).toEqual(["Meera Shah", "Meera Shah", "Meera Shah"]);
    // The Pune visit: 1,840 + 620 + 4,200 + 780 + 450.
    expect(rows[0].total).toBe(7_890_00);
    expect([forms[0].storedTotal, forms[0].storedLineCount]).toEqual([7_890_00, 5]);
    // No sample expense is after today.
    expect(forms.every((f) => f.lines.every((l) => l.spentOn <= TODAY))).toBe(true);
  });

  test("a sample saved as new keeps the title and the expenses, and takes no made-up person, team, note or decision", () => {
    const colleague = sampleForms(TODAY, ANJALI).find((f) => f.status === "rejected") as ClaimForm;
    const copy = copyOfSample({ ...colleague, receipts: [receipt(R1, "bill.png")] }, ["CLM-2026-0002"], TODAY, ANJALI);
    expect([copy.id, copy.number, copy.title, copy.claimant, copy.claimantEmail, copy.team, copy.note, copy.status])
      .toEqual([undefined, "CLM-2026-0003", colleague.title, "Anjali Rao", "anjali@example.in", "", "", "draft"]);
    expect([copy.decidedBy, copy.rejectionReason, copy.paidBy, copy.paymentRef]).toEqual(["", "", "", ""]);
    expect(copy.lines.map((l) => [l.id, l.reason])).toEqual(colleague.lines.map((l) => [undefined, l.reason]));
    // A receipt that the member added on the page goes with the copy.
    expect(copy.receipts.map((r) => r.id)).toEqual([R1]);
    const plan = savePlan(copy, false, TODAY);
    expect([plan.action, dataOf(plan.args).claimant, dataOf(plan.args).claimant_email]).toEqual(["object:claim.create", "Anjali Rao", "anjali@example.in"]);
  });
}
