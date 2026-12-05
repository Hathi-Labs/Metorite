/**
 * STU task 4849 fence: the row action of a Studio Table.
 *
 * The model (`rowAction.ts`) binds each arg to a field of the row. The flow (`createAskFlow`)
 * asks first, sends one run with the bound values, and shows the words of a refusal. The Table
 * draws one button on each row, and a Table with no row actions draws as before.
 *
 * Mutation 1: let `ask` call `door.run`. "the button asks and sends nothing" turns red.
 * Mutation 2: send `spec.args` (the field names) in place of `rowArgs(...)`. "Confirm sends one run
 * with the values of the row" turns red.
 * Mutation 3: show `ACTION_FAILED` in place of the door's words. "a refusal shows the message" turns red.
 * Mutation 4: drop `rowEnd={rowEnd}` from `StudioTable`. "draws one button on each row" turns red.
 * Mutation 5: drop `...(spec.fixed ?? {})` from `rowArgs`. "a Reverse button sends exactly" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/studio/package-preview",
}));

import GenerativeUINode from "@/components/GenerativeUINode";
import StudioTable, { rowSubject } from "@/components/studio/StudioTable";
import { clearAll, put } from "@/lib/dataCache";
import { tableBlock } from "@/lib/studio/blocks";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { type ActionResult, type StudioDataDoor, sourceKey } from "@/lib/studio/dataDoor";
import { createAskFlow } from "@/lib/studio/deleteRecord";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { parseRowActions, rowActionWrites, rowArgs, type RowAction } from "@/lib/studio/rowAction";
import { ACTION_FAILED } from "@/lib/studio/TypedActionButton";

beforeEach(() => clearAll());

type Run = (action: string, args?: Record<string, unknown>) => Promise<ActionResult>;
function fakeDoor(run: Run, scope = "t:rows"): StudioDataDoor & { run: ReturnType<typeof vi.fn> } {
  return { scope, read: async () => [], run: vi.fn(run) };
}

const REVERSE: RowAction = { action: "reverse", label: "Reverse", args: { reverses: "posting_id" }, fixed: {}, confirm: true };
/** The ledger shape of task 4729: a constant kind, and the posting id of the row. */
const REVERSAL: RowAction = { action: "post_stock", label: "Reverse", args: { reverses: "posting_id" }, fixed: { kind: "reversal" }, confirm: true };
const FIELDS: FieldSpec[] = [
  { key: "item", type: "text", label: "Item" },
  { key: "qty", type: "number", label: "Qty" },
];
const ROWS = [
  { id: "e1", item: "Bolt", qty: 4, posting_id: "p-1" },
  { id: "e2", item: "Nut", qty: -2, posting_id: "p-2" },
];
const SOURCE = { action: "object:entry.list" };

describe("the model", () => {
  it("binds each arg to the value of its field in the row, and a missing value to null", () => {
    expect(rowArgs(REVERSE, ROWS[0])).toEqual({ reverses: "p-1" });
    expect(rowArgs({ ...REVERSE, args: { reverses: "posting_id", at: "when" } }, { id: "x" }))
      .toEqual({ reverses: null, at: null });
  });

  it("reads the row actions of a node and asks first unless the node says no", () => {
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" } }]))
      .toEqual([{ action: "a", label: "Go", args: { x: "id" }, fixed: {}, confirm: true }]);
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" }, confirm: false }])[0].confirm).toBe(false);
    expect(parseRowActions([{ action: "a", label: " ", args: { x: "id" } }, { action: "a", label: "Go" }, "x", null])).toEqual([]);
    expect(parseRowActions(undefined)).toEqual([]);
  });

  it("sends the constants with the bound args, and drops a node whose constant collides or is reserved", () => {
    expect(rowArgs(REVERSAL, ROWS[0])).toEqual({ kind: "reversal", reverses: "p-1" });
    const read = parseRowActions([{ action: "post_stock", label: "Reverse", args: { reverses: "posting_id" }, fixed: { kind: "reversal" } }]);
    expect(read[0].fixed).toEqual({ kind: "reversal" });
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" }, fixed: { x: 1 } }])).toEqual([]);
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" }, fixed: { org_id: "o" } }])).toEqual([]);
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" }, fixed: { k: ["no"] } }])).toEqual([]);
  });

  it("counts a logic module and an object write as writes, and an object read as a read", () => {
    expect(rowActionWrites("logic:ops_post_stock")).toBe(true);
    expect(rowActionWrites("object:entry.delete")).toBe(true);
    expect(rowActionWrites("object:entry.update")).toBe(true);
    expect(rowActionWrites("object:entry.get")).toBe(false);
    expect(rowActionWrites("object:entry.runs")).toBe(false);
  });
});

describe("the ask-first run", () => {
  it("the button asks and sends nothing, and Cancel sends nothing", () => {
    const door = fakeDoor(async () => ({ ok: true }));
    const flow = createAskFlow(door, "reverse", rowArgs(REVERSE, ROWS[0]));
    flow.ask();
    expect(flow.getState().open).toBe(true);
    flow.cancel();
    expect(flow.getState().open).toBe(false);
    expect(door.run).not.toHaveBeenCalled();
  });

  it("Confirm sends one run with the values of the row, and a second Confirm sends nothing more", async () => {
    let release: (v: ActionResult) => void = () => {};
    const door = fakeDoor(() => new Promise<ActionResult>((r) => { release = r; }));
    const flow = createAskFlow(door, "reverse", rowArgs(REVERSE, ROWS[1]));
    flow.ask();
    const first = flow.confirm();
    const second = flow.confirm();
    release({ ok: true });
    expect(await first).toBe(true);
    expect(await second).toBe(false);
    expect(door.run).toHaveBeenCalledTimes(1);
    expect(door.run).toHaveBeenCalledWith("reverse", { reverses: "p-2" });
    expect(flow.getState().open).toBe(false);
  });

  it("a refusal shows the message of the door and keeps the dialog open", async () => {
    const msg = "This posting is already reversed.";
    const door = fakeDoor(async () => ({ ok: false, message: msg }));
    const flow = createAskFlow(door, "reverse", rowArgs(REVERSE, ROWS[0]));
    flow.ask();
    expect(await flow.confirm()).toBe(false);
    expect(flow.getState()).toMatchObject({ open: true, busy: false, error: msg });
    expect(flow.getState().error).not.toBe(ACTION_FAILED);
  });

  it("a Reverse button sends exactly {kind: reversal, reverses: <the posting of the row>}", async () => {
    const door = fakeDoor(async () => ({ ok: true }));
    const flow = createAskFlow(door, REVERSAL.action, rowArgs(REVERSAL, ROWS[1]));
    flow.ask();
    await flow.confirm();
    expect(door.run).toHaveBeenCalledTimes(1);
    expect(door.run.mock.calls[0]).toEqual(["post_stock", { kind: "reversal", reverses: "p-2" }]);
  });

  it("a rule refusal shows the rule and its own sentence", async () => {
    const door = fakeDoor(async () => ({
      ok: false, message: "Stock would go below zero.", data: { rule: "no_negative", message: "Stock would go below zero." },
    }));
    const flow = createAskFlow(door, "reverse", { reverses: "p-1" });
    await flow.confirm();
    expect(flow.getState().error).toBe("Refused by no_negative: Stock would go below zero.");
  });
});

describe("the Table", () => {
  const door = fakeDoor(async () => ({ ok: true }));
  const draw = (data: Record<string, unknown>) =>
    renderToStaticMarkup(createElement(StudioTable, { data, rows: ROWS, door, source: SOURCE }));
  const data = { title: "Ledger", fields: FIELDS, filterable: true, rowActions: [REVERSE] };

  it("draws one button on each row, and sends nothing on draw", () => {
    const html = draw(data);
    expect((html.match(/data-row-action="reverse"/g) ?? []).length).toBe(ROWS.length);
    expect(html).toContain(">Reverse<");
    expect(door.run).not.toHaveBeenCalled();
  });

  it("names the row in the question: the first text field, else the id", () => {
    expect(rowSubject(FIELDS, ROWS[0])).toBe("Bolt");
    expect(rowSubject(FIELDS, { id: "e9", item: " ", qty: 1 })).toBe("e9");
    expect(rowSubject([{ key: "qty", type: "number", label: "Qty" }], ROWS[1])).toBe("e2");
  });

  it("draws a known read with no question as the typed action button", () => {
    const html = draw({ ...data, rowActions: [{ ...REVERSE, action: "peek", label: "Peek", confirm: false }] });
    expect((html.match(/>Peek</g) ?? []).length).toBe(ROWS.length);
    expect(html).not.toContain("data-row-action");
  });

  it("draws no row action column when the node has none", () => {
    const html = draw({ title: "Ledger", fields: FIELDS, filterable: true });
    expect(html).not.toContain("data-row-end");
    expect(html).not.toContain("data-row-action");
  });

  it("a bound grid with row actions and no edit draws the door table with its buttons", () => {
    const d: StudioDataDoor = { scope: "t:bound", read: async () => [], run: vi.fn(async () => ({ ok: true })) };
    put(sourceKey(d, SOURCE), ROWS);
    const html = renderToStaticMarkup(createElement(
      StudioDataContext.Provider, { value: d },
      createElement(GenerativeUINode, { spec: tableBlock(FIELDS, SOURCE, "Ledger", { rowActions: [REVERSE] }) }),
    ));
    expect((html.match(/data-row-action="reverse"/g) ?? []).length).toBe(ROWS.length);
    expect(html).not.toContain("data-cell-edit");
  });

  it("uses the house controls only", () => {
    const src = readFileSync(resolve(__dirname, "StudioRowAction.tsx"), "utf-8");
    expect(src).not.toMatch(/<button\b/);
    expect(src).not.toMatch(/window\.confirm|(?<![.\w])confirm\(/);
    expect(src).toContain('from "@/components/ui/ConfirmDialog"');
  });
});
