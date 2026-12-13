/**
 * The row title of a pending action (task 6288).
 *
 * Mutations caught: the row shows the raw action name for an
 * `approval.record`; a blank summary shows an empty title; a non-string
 * summary crashes the row; a long summary is not capped; another action
 * loses its action name.
 */
import { describe, expect, it } from "vitest";

import { rowTitle, TITLE_MAX } from "./approvalSummary";

const REC = "approval.record";

describe("rowTitle", () => {
  it("uses the trimmed summary of an approval record", () => {
    expect(
      rowTitle(REC, { kind: "purchase_order", summary: "  PO 4471 to Kaveri Precision Industries  " }),
    ).toEqual({ title: "PO 4471 to Kaveri Precision Industries", mono: false });
  });

  it("falls back to the kind in words, then to the action name", () => {
    expect(rowTitle(REC, { kind: "leave_request", summary: "  " })).toEqual({
      title: "Leave request",
      mono: false,
    });
    expect(rowTitle(REC, { summary: "" })).toEqual({ title: REC, mono: true });
    expect(rowTitle(REC, undefined)).toEqual({ title: REC, mono: true });
  });

  it("ignores a summary that is not a string", () => {
    expect(rowTitle(REC, { summary: 42, kind: "discount" })).toEqual({
      title: "Discount",
      mono: false,
    });
    expect(rowTitle(REC, { summary: { a: 1 } })).toEqual({ title: REC, mono: true });
  });

  it("leaves other actions unchanged", () => {
    expect(rowTitle("whatsapp.broadcast", { summary: "Not used" })).toEqual({
      title: "whatsapp.broadcast",
      mono: true,
    });
  });

  it("caps a long summary with an ellipsis", () => {
    const { title } = rowTitle(REC, { summary: "x".repeat(500) });
    expect(title).toHaveLength(TITLE_MAX);
    expect(title.endsWith("…")).toBe(true);
  });
});
