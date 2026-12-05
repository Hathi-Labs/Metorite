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
 * Mutation 6 (OPM-1e-4): drop `confirmText` from the body of `rowActionCopy`. "the ledger Reverse
 * says the whole posting" turns red.
 * Mutation 7 (OPM-1e-4): return `String(row[key])` from `rowActionSubject`. "names the item by its
 * title" turns red.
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
import { withMeta } from "@/lib/studio/dataDoor";
import type { DeclaredAction } from "@/lib/studio/realDoor";
import {
  parseRowActions, rowActionCopy, rowActionSubject, rowActionsFor, rowActionWrites, rowArgs, type RowAction,
} from "@/lib/studio/rowAction";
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

// OPM-1e-4: the question of the ledger Reverse names the item and says that the whole posting reverses.
describe("the words of the question (OPM-1e-4)", () => {
  const ITEM = "0b9e5a52-6f1c-4d0e-9a51-6f3a1c2d4e5f";
  const POSTING = "7c2f0a9e-1b3d-4c5e-8f60-123456789abc";
  const SCOPE = "This reverses the whole posting: every line with this posting id, not only this row.";
  /** The ledger row action of `operations.json` (PR 3705), with the two new keys. */
  const LEDGER_DEF = {
    action: "post_stock", label: "Reverse", args: { reverses: "row.posting_id" }, fixed: { kind: "reversal" },
    confirm: true, subject: "row.item", confirm_text: SCOPE,
  };
  const SPECS: FieldSpec[] = [
    { key: "item", type: "relation", label: "Item", to: "item_stock" },
    { key: "item_key", type: "text", label: "Item id" },
    { key: "posting_id", type: "text", label: "Posting id" },
  ];
  const KEYS = SPECS.map((f) => f.key);
  const ACTIONS: DeclaredAction[] = [{ id: "post_stock", uses: "logic:ops_post_stock" } as DeclaredAction];
  const ROW = { id: "e1", item: { id: ITEM }, item_key: ITEM, posting_id: POSTING };
  const ctx = { actions: ACTIONS, owner: true };

  it("the ledger Reverse says the whole posting, and names the item by its title, not a UUID", () => {
    const [a] = rowActionsFor({ row_actions: [LEDGER_DEF] }, ctx, KEYS, SPECS);
    expect(a.subject).toMatchObject({ key: "item", type: "relation", to: "item_stock" });
    expect(a.confirmText).toBe(SCOPE);
    // The action reaches the Table as node data and back.
    const [read] = parseRowActions((tableBlock(SPECS, SOURCE, "Ledger", { rowActions: [a] }).props.data as { rowActions?: unknown }).rowActions);
    expect(read).toMatchObject({ action: a.action, args: a.args, fixed: a.fixed, confirm: true, confirmText: SCOPE });
    expect(read.subject).toMatchObject({ key: "item", type: "relation", to: "item_stock" });
    const subject = rowActionSubject(read, ROW, { [ITEM]: "Steel bolt M8" });
    const copy = rowActionCopy(read.label, subject, read.confirmText);
    expect(copy).toEqual({ heading: "Reverse?", subject: "Steel bolt M8", body: SCOPE, confirmLabel: "Reverse" });
    expect(JSON.stringify(copy)).not.toContain(ITEM);
    expect(JSON.stringify(copy)).not.toContain(POSTING);
  });

  it("names the item by its title, and a missing title by words, never by its id", () => {
    const [a] = rowActionsFor({ row_actions: [LEDGER_DEF] }, ctx, KEYS, SPECS);
    expect(rowActionSubject(a, ROW, { [ITEM]: "Steel bolt M8" })).toBe("Steel bolt M8");
    expect(rowActionSubject(a, ROW, { [ITEM]: null })).toBe("Restricted");
    expect(rowActionSubject(a, ROW)).toBe("Linked record");
    expect(rowActionSubject(a, { id: "e2", item: null })).toBeNull();
    expect(rowActionSubject(REVERSAL, ROW)).toBeNull();
  });

  it("keeps the default words with no new keys", () => {
    const [a] = rowActionsFor({ row_actions: [{ ...LEDGER_DEF, subject: undefined, confirm_text: undefined }] }, ctx, KEYS, SPECS);
    expect(a).not.toHaveProperty("subject");
    expect(a).not.toHaveProperty("confirmText");
    expect(rowActionCopy("Reverse", "p-1").body).toBe("This runs “Reverse” on this row. The app checks the change before it keeps it.");
    expect(rowActionCopy("Reverse", "p-1", " ").body).toContain("on this row");
  });

  it("draws no button for a subject or a text that it cannot read", () => {
    const drop = (patch: Record<string, unknown>) => rowActionsFor({ row_actions: [{ ...LEDGER_DEF, ...patch }] }, ctx, KEYS, SPECS);
    expect(drop({ subject: "row.nope" })).toEqual([]);
    expect(drop({ subject: "item" })).toEqual([]);
    expect(drop({ confirm_text: "Two\nlines." })).toEqual([]);
    expect(drop({ confirm_text: "x".repeat(161) })).toEqual([]);
    // The cap counts code points, as the server does: 155 letters and 5 emoji are 160, not 165.
    expect(drop({ confirm_text: "x".repeat(155) + "\u{1F4E6}".repeat(5) })).toHaveLength(1);
    expect(drop({ confirm_text: "x".repeat(156) + "\u{1F4E6}".repeat(5) })).toEqual([]);
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" }, subject: { key: "x" } }])).toEqual([]);
    expect(parseRowActions([{ action: "a", label: "Go", args: { x: "id" }, confirmText: 7 }])).toEqual([]);
    // With no field specs, the type of the field is unknown, so the default subject stays.
    expect(rowActionsFor({ row_actions: [LEDGER_DEF] }, ctx, KEYS)[0]).not.toHaveProperty("subject");
  });

  it("the Table names the row by the subject of the action, and the dialog takes the text", () => {
    const table = readFileSync(resolve(__dirname, "StudioTable.tsx"), "utf-8");
    expect(table).toContain("subject={rowActionSubject(a, row, names) ?? subject}");
    expect(table).toContain("const names = rowsMeta(rows)?.names;");
    const row = readFileSync(resolve(__dirname, "StudioRowAction.tsx"), "utf-8");
    expect(row).toContain("rowActionCopy(spec.label, subject, spec.confirmText)");
    // The rows of a ledger read carry the names, and the Table still draws a button on each row.
    const rows = withMeta([ROW], { names: { [ITEM]: "Steel bolt M8" } });
    const door = fakeDoor(async () => ({ ok: true }));
    const [a] = rowActionsFor({ row_actions: [LEDGER_DEF] }, ctx, KEYS, SPECS);
    const html = renderToStaticMarkup(createElement(StudioTable, {
      data: { title: "Ledger", fields: SPECS, filterable: true, rowActions: [a] }, rows, door, source: SOURCE,
    }));
    expect((html.match(/data-row-action="post_stock"/g) ?? []).length).toBe(1);
  });
});
