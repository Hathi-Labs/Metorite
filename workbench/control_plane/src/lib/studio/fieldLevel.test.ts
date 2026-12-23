/**
 * SHARE-2c-2 fence: a sensitive field on a screen. Three rules: it gives no title, a withheld value reads as a
 * muted word, and no write sends a withheld value that the member did not type.
 *
 * Each group has a twin with no level, which must act as before the slice.
 *
 * Mutation 1: return `f.key` in `titleSlot` always. The titles turn red.
 * Mutation 2: return null in `withheldWord` for `undefined`. The words and the writes turn red.
 * Mutation 3: return an empty set in `leaveOut`. "the form" turns red.
 * Mutation 4: drop `laneWithheld` in `buildLanes`. "the board" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { CardValue } from "@/components/studio/StudioBoard";
import { KEEP_HINT, FormView } from "@/components/studio/StudioForm";
import { Value } from "@/components/studio/StudioDetail";
import { rowSubject } from "@/components/studio/StudioTable";
import { cardTitle, displayValue, fieldGrid, parseFields } from "./blocks";
import { LOCKED_LANE, buildLanes, laneWithheld, parseBoard } from "./boardModel";
import type { FieldSpec } from "./fieldCheck";
import { MARK, idHint, titleSlot, withheldWord } from "./fieldLevel";
import { blurProblem, checkForm, initialDrafts, leaveOut } from "./formModel";
import { parseGallery } from "./galleryModel";
import { createEditor } from "./inlineEdit";
import { objectBoardBlock, recordOption } from "./packagePreview";
import { searchRecords } from "./relationPick";
import { parseRowActions, rowActionSubject, rowActionsFor, rowArgs } from "./rowAction";
import { EMPTY_BUFFER, addRow, cellOf, fromStored, setCell } from "./sheetModel";
import { pasteInto } from "./sheetPaste";
import { mapView } from "./viewBlocks";

const LEVELS = ["personal", "restricted"] as const;
const f = (key: string, type: FieldSpec["type"], more: Partial<FieldSpec> = {}): FieldSpec => ({ key, type, ...more });
const ID = "0197aaaa-bbbb-7ccc-8ddd-0123456789ab";
const ROW = { id: ID, name: "Ada", note: "tall", stage: "Open" };
const fieldsOf = (level?: string): FieldSpec[] => [
  f("name", "text", level ? { sensitivity: level } : {}), f("note", "text"),
  f("stage", "select", { options: ["Open", "Done"] }), f("day", "date"),
];
const object = (level?: string) => ({ name: "person", label: "Person", fields: fieldsOf(level), rules: [] });

describe("a title", () => {
  const data = (level?: string, titleField?: string) => ({ fields: fieldsOf(level), groupBy: "stage", titleField });
  it.each([...LEVELS, undefined])("a board and a gallery, level %s", (level) => {
    const want = level ? ID : "Ada";
    for (const named of ["name", undefined]) {
      const board = parseBoard(data(level, named));
      const gallery = parseGallery(data(level, named));
      if (!board.ok || !gallery.ok) throw new Error("the block did not parse");
      expect(cardTitle(board.config.titleField, ROW)).toBe(want);
      expect(cardTitle(gallery.config.titleField, ROW)).toBe(want);
    }
  });
  it("the board block of an object names the id and keeps the value off the title", () => {
    const block = (level?: string) => JSON.stringify(
      objectBoardBlock({ name: "person" }, fieldsOf(level), new Set(), { action: "object:person.list" }));
    expect(block("restricted")).toContain('"titleField":"id"');
    expect(block()).toContain('"titleField":"name"');
  });
  it.each([["restricted", "id"], [undefined, "name"]])("a calendar, level %s", (level, want) => {
    const view = { id: "c", block: "calendar", object: "person", start: "day", card: { title: "name" } };
    const model = mapView(view as never, { actions: [{ id: "l", uses: "object:person.list" }], objects: [object(level)], owner: true } as never);
    expect(JSON.stringify(model)).toContain(`"titleField":"${want}"`);
  });
  it("a sensitive field gives the id slot, and no field gives none", () => {
    expect(titleSlot(f("name", "text", { sensitivity: "personal" }))).toBe("id");
    expect(titleSlot(f("name", "text", { sensitivity: "normal" }))).toBe("name");
    expect(titleSlot(undefined)).toBeNull();
  });
  it("the subject of a row and of its question", () => {
    expect(rowSubject(fieldsOf("personal"), ROW)).toBe(ID);
    expect(rowSubject(fieldsOf(), ROW)).toBe("Ada");
    const spec = { action: "a", label: "Do", args: {}, subject: fieldsOf("personal")[0] };
    expect(rowActionSubject(spec as never, ROW)).toBeNull();
    expect(rowActionSubject({ ...spec, subject: fieldsOf()[0] } as never, ROW)).toBe("Ada");
  });
});

describe("a pick", () => {
  it("shows the last marks of the id only when the title is the id", async () => {
    expect(recordOption(fieldsOf("personal"), ROW)).toEqual({ value: ID, label: ID, hint: "456789ab" });
    expect(recordOption(fieldsOf(), ROW)).toEqual({ value: ID, label: "Ada" });
    expect(idHint(undefined, ID)).toBeUndefined();
    const door = { scope: "t", read: async () => [ROW], run: vi.fn() };
    const find = (level: string | undefined, q: string) =>
      searchRecords(door as never, "person", { label: "Person", fields: fieldsOf(level) }, q, []);
    expect(await find("personal", "")).toEqual([{ id: ID, name: "Linked record", hint: "456789ab" }]);
    expect(await find("personal", "6789AB")).toHaveLength(1);
    expect(await find(undefined, "")).toEqual([{ id: ID, name: "Ada" }]);
  });
});

describe("the word of a withheld value", () => {
  it.each(LEVELS)("a %s field", (level) => {
    const field = f("name", "text", { sensitivity: level });
    expect(displayValue(field, undefined)).toBe("Hidden");
    expect(displayValue(field, MARK)).toBe("Restricted");
    expect(displayValue(field, "Ada")).toBe("Ada");
    expect(displayValue(field, null)).toBe("");
  });
  it("a field with no level reads as before, also with the words of the mark", () => {
    expect(displayValue(f("name", "text"), undefined)).toBe("");
    expect(displayValue(f("name", "text"), MARK)).toBe(MARK);
    expect(withheldWord(f("tags", "multiSelect", { sensitivity: "restricted" }), [MARK])).toBe("Restricted");
  });
  it("a grid marks the cell, and a block keeps the level of its field", () => {
    const fields = parseFields(fieldsOf("personal"));
    expect(fields[0].sensitivity).toBe("personal");
    expect(fieldGrid(fields, [{ id: "1", note: "x" }]).rows[0]).toMatchObject({ muted: [0] });
    expect(fieldGrid(parseFields(fieldsOf()), [{ id: "1" }]).rows[0]).not.toHaveProperty("muted");
  });
  it("a select draws the muted word and no chip", () => {
    const field = f("stage", "select", { options: ["Open"], sensitivity: "personal" });
    for (const Part of [Value, CardValue]) {
      const html = renderToStaticMarkup(createElement(Part, { field, value: undefined }));
      expect(html).toContain("Hidden");
      expect(html).toContain("text-muted-foreground");
      expect(html).not.toContain("pill");
    }
  });
});

describe("the form", () => {
  const fields: FieldSpec[] = [
    f("name", "text", { required: true, sensitivity: "personal" }), f("pay", "number", { sensitivity: "restricted" }),
    f("ok", "checkbox", { sensitivity: "personal" }), f("note", "text"),
  ];
  const stored = { id: "r1", pay: MARK, note: "x" };
  it("an untouched edit sends no withheld key, no mark and no null", () => {
    const drafts = initialDrafts(fields, stored);
    expect(JSON.stringify(drafts)).not.toContain(MARK);
    expect(checkForm(fields, drafts, stored)).toMatchObject({ ok: true, value: { note: "x" } });
    const check = checkForm(fields, { ...drafts, note: "" }, stored);
    expect(check.ok && check.value).toEqual({ note: null });
    expect(blurProblem(fields, drafts, "name", stored)).toBeNull();
  });
  it("a typed value goes, and a pressed tick goes as yes or no", () => {
    const drafts = { ...initialDrafts(fields, stored), name: "Bo", pay: "12", ok: false };
    const check = checkForm(fields, drafts, stored);
    expect(check.ok && check.value).toEqual({ name: "Bo", pay: 12, ok: false, note: "x" });
  });
  it("a value that a later read shows stays out while nobody typed", () => {
    const drafts = initialDrafts(fields, stored);
    expect(leaveOut(fields, drafts, { ...stored, name: "Ada" }, { opened: stored }).has("name")).toBe(true);
  });
  it("a locked key stays out, typed or not", () => {
    expect([...leaveOut(fields, { ...initialDrafts(fields), note: "y" }, undefined, { locked: new Set(["note"]) })]).toContain("note");
  });
  it("with no level nothing is left out, and a required blank is refused", () => {
    const plain = fields.map(({ sensitivity: _s, ...x }) => x as FieldSpec); // eslint-disable-line @typescript-eslint/no-unused-vars
    const drafts = initialDrafts(plain, { id: "r1", note: "x" });
    expect(leaveOut(plain, drafts, { id: "r1", note: "x" }).size).toBe(0);
    expect(checkForm(plain, drafts, { id: "r1", note: "x" }).ok).toBe(false);
  });
  it("the control says that a blank keeps the value", () => {
    const view = (withheld?: ReadonlySet<string>) => renderToStaticMarkup(createElement(FormView, {
      formId: "x", fields, drafts: initialDrafts(fields, stored), errors: {}, status: null, busy: false, submitLabel: "Save",
      withheld, onDraft: () => {}, onBlur: () => {}, onSubmit: () => {},
    } as never));
    expect(view(new Set(["name"]))).toContain(KEEP_HINT);
    expect(view()).not.toContain(KEEP_HINT);
  });
});

describe("the board, the cell, the sheet and the row button", () => {
  const lane = (level?: string) => {
    const p = parseBoard({ fields: [f("note", "text"), f("stage", "select", { options: ["Open"], sensitivity: level })], groupBy: "stage" });
    if (!p.ok) throw new Error(p.reason);
    return p.config;
  };
  it("a card with a withheld lane sits in a locked lane", () => {
    const lanes = buildLanes(lane("personal"), [{ id: "1", note: "x" }], {});
    expect(lanes.at(-1)).toMatchObject({ id: LOCKED_LANE, title: "Hidden", locked: true, total: 1 });
    expect(laneWithheld(lane("personal"), { id: "1" })).toBe(true);
    expect(buildLanes(lane(), [{ id: "1", note: "x" }], {}).at(-1)).toMatchObject({ id: "none", title: "No value" });
  });
  it("a blank commit over a withheld cell calls no door", async () => {
    const run = vi.fn(async () => ({ ok: true as const }));
    const door = { scope: "t", read: async () => [], run };
    const ed = createEditor(door as never, "object:person.update", fieldsOf("personal"));
    await ed.commit(ID, "name", "", undefined);
    await ed.commit(ID, "name", "", MARK);
    expect(run).not.toHaveBeenCalled();
    await ed.commit(ID, "name", "Bo", undefined);
    expect(run).toHaveBeenCalledWith("object:person.update", { id: ID, data: { name: "Bo" } });
  });
  it.each([[undefined], [MARK]])("a blank cell and a blank paste keep the withheld value %s of a stored line", (stored) => {
    const [name, note] = fieldsOf("personal");
    const buf = fromStored([{ id: "l1", note: "x", ...(stored ? { name: stored } : {}) }]);
    const uid = buf.rows[0].uid;
    expect(setCell(buf, uid, name, "").buf.rows[0].edits).toEqual({});
    const typed = setCell(buf, uid, name, "Bo").buf;
    expect(typed.rows[0].edits).toEqual({ name: "Bo" });
    expect(setCell(typed, uid, name, "").buf.rows[0].edits).toEqual({});
    const columns = [name, note].map((field) => ({ field, editable: true }));
    const out = pasteInto(buf, columns as never, "\ty", { uid, key: "name" });
    expect(out.ok && out.buf.rows[0].edits).toEqual({ note: "y" });
    expect(cellOf(buf.rows[0], "name")).toBe(stored);
    // The member copied the rows of the sheet and pasted them back: the word of the screen is no value.
    const back = pasteInto(typed, columns as never, `${stored ? "Restricted" : "Hidden"}\tz`, { uid, key: "name" });
    expect(back.ok && back.buf.rows[0].edits).toEqual({ note: "z" });
    expect(cellOf(addRow(EMPTY_BUFFER).rows[0], "name")).toBeNull();
  });
  it("a row action leaves out a withheld arg, and keeps null for a normal one", () => {
    const spec = { action: "a", label: "Do", args: { who: "name", what: "note" }, sensitive: ["name"] };
    expect(rowArgs(spec as never, { id: "1" })).toEqual({ what: null });
    expect(rowArgs(spec as never, { id: "1", name: MARK })).toEqual({ what: null });
    expect(rowArgs(spec as never, { id: "1", name: "Ada" })).toEqual({ who: "Ada", what: null });
    expect(rowActionsFor.length + parseRowActions([]).length).toBeGreaterThan(0);
  });
});
