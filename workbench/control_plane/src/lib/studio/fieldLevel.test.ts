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
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { CardValue } from "@/components/studio/StudioBoard";
import { KEEP_HINT, FormView } from "@/components/studio/StudioForm";
import { Value } from "@/components/studio/StudioDetail";
import { rowSubject } from "@/components/studio/StudioTable";
import { gridData } from "./dataDoor";
import { cardTitle, displayValue, fieldGrid, linkText, parseFields } from "./blocks";
import { LOCKED_LANE, buildLanes, laneWithheld, parseBoard } from "./boardModel";
import type { FieldSpec } from "./fieldCheck";
import { MARK, idName, idNameCut, readsFor, titleSlot, withReads, withheldWord } from "./fieldLevel";
import { blurProblem, checkForm, initialDrafts, leaveOut } from "./formModel";
import { parseGallery } from "./galleryModel";
import { createEditor } from "./inlineEdit";
import { fieldSpecs, objectBoardBlock, readableDetail, recordName, recordTitle } from "./packagePreview";
import { searchRecords } from "./relationPick";
import { parseRowActions, rowActionSubject, rowActionsFor, rowArgs } from "./rowAction";
import { EMPTY_BUFFER, addRow, cellOf, fromStored, setCell, syncStored } from "./sheetModel";
import { pasteInto } from "./sheetPaste";
import { cardListBlock, mapView } from "./viewBlocks";
import { StudioTreeView } from "@/components/studio/StudioTree";

const LEVELS = ["personal", "restricted"] as const;
const f = (key: string, type: FieldSpec["type"], more: Partial<FieldSpec> = {}): FieldSpec => ({ key, type, ...more });
const ID = "0197aaaa-bbbb-7ccc-8ddd-0123456789ab";
const ROW = { id: ID, name: "Ada", note: "tall", stage: "Open" };
const fieldsOf = (level?: string): FieldSpec[] => [
  f("name", "text", level ? { sensitivity: level, record: "People" } : {}), f("note", "text"),
  f("stage", "select", { options: ["Open", "Done"] }), f("day", "date"),
];
const NAME = "People 456789ab";
const object = (level?: string) => ({ name: "person", label: "People", fields: fieldsOf(level), rules: [] });

describe("a title", () => {
  const data = (level?: string, titleField?: string) => ({ fields: fieldsOf(level), groupBy: "stage", titleField });
  it.each([...LEVELS, undefined])("a board and a gallery, level %s", (level) => {
    const want = level ? NAME : "Ada";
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
    expect(rowSubject(fieldsOf("personal"), ROW)).toBe(NAME);
    expect(rowSubject(fieldsOf(), ROW)).toBe("Ada");
    const spec = { action: "a", label: "Do", args: {}, subject: fieldsOf("personal")[0] };
    expect(rowActionSubject(spec as never, ROW)).toBeNull();
    expect(rowActionSubject({ ...spec, subject: fieldsOf()[0] } as never, ROW)).toBe("Ada");
  });
});

describe("the words that name a record on the screen", () => {
  it("are the object and the last marks of the id, and the data keeps the id", () => {
    expect(recordName(fieldSpecs(object("personal") as never), ROW)).toBe(NAME);
    expect(recordTitle(fieldSpecs(object("personal") as never), ROW)).toBe(ID);
    expect(recordName(fieldSpecs({ ...object("personal"), label: null } as never), ROW)).toBe("person 456789ab");
    expect(idName(null, ID)).toBe("Record 456789ab");
  });
  it("with no level the title is as before, also when it is empty", () => {
    expect(recordName(fieldsOf(), ROW)).toBe("Ada");
    expect(recordName(fieldsOf(), { id: ID })).toBe(ID);
    const p = parseBoard({ fields: fieldsOf(), groupBy: "stage", titleField: "id" });
    expect(p.ok && p.config.titleField?.key).toBe("name");
  });
  it("a picker names each hit so, and finds one by the last marks", async () => {
    const door = { scope: "t", read: async () => [ROW], run: vi.fn() };
    const find = (level: string | undefined, q: string) =>
      searchRecords(door as never, "person", { label: "Person", fields: fieldsOf(level) }, q, []);
    expect(await find("personal", "")).toEqual([{ id: ID, name: NAME }]);
    expect(await find("personal", "6789AB")).toHaveLength(1);
    expect(await find("personal", "ada")).toHaveLength(0);
    expect(await find(undefined, "")).toEqual([{ id: ID, name: "Ada" }]);
  });
  it("a stored link reads as the picker names it, and a restricted record stays so", () => {
    const boss = f("boss", "relation", { to: "person" });
    expect(linkText(boss, ID, { [ID]: ID }, fieldsOf("personal"))).toBe(NAME);
    expect(linkText(boss, ID, { [ID]: null }, fieldsOf("personal"))).toBe("Restricted");
    expect(linkText(boss, ID, { [ID]: ID }, fieldsOf())).toBe("Linked record");
    expect(linkText(boss, ID, { [ID]: "Ada" }, fieldsOf())).toBe("Ada");
  });
  it("a tree row and a grid cell with a withheld title", () => {
    const model = (labelWithheld?: FieldSpec) => ({ kind: "tree", title: "T", object: "person", field: "up", labelField: labelWithheld ? null : "name",
      ...(labelWithheld ? { labelWithheld } : {}), metaFields: [], source: { action: "a", args: {} }, canMove: false, update: null });
    const draw = (level?: string) => renderToStaticMarkup(createElement(StudioTreeView, {
      model: model(level ? fieldsOf(level)[0] : undefined) as never, rows: [ROW] as never, door: null }));
    expect(draw("personal")).toContain(NAME);
    expect(draw("personal")).not.toContain("Ada");
    expect(draw()).toContain("Ada");
    // SHARE-1f-2: a role hides a name with no level on some records. The label stays, and a record with no name has its id marks.
    const some = { ...model({ key: "name", type: "text", record: "People", reads: false }), labelField: "name" };
    const mixed = (row: object) => renderToStaticMarkup(createElement(StudioTreeView, { model: some as never, rows: [row] as never, door: null }));
    expect(mixed(ROW)).toContain("Ada");
    expect(mixed({ ...ROW, name: undefined })).toContain(NAME);
    expect(fieldGrid(fieldsOf("personal"), [{ id: ID, note: "x" }]).rows[0].cells.slice(0, 2)).toEqual([NAME, "x"]);
  });
  it("a tree view and a calendar view carry the sensitive field to the block", () => {
    const o = { ...object("personal"), fields: [...fieldsOf("personal"), f("up", "relation", { to: "person" })], rules: [{ kind: "hierarchy", field: "up" }] };
    const ctx = { actions: [{ id: "t", uses: "object:person.tree" }, { id: "l", uses: "object:person.list" }], objects: [o], owner: true };
    expect(mapView({ id: "t", block: "tree", object: "person" } as never, ctx as never)).toMatchObject({ labelField: null, labelWithheld: { key: "name", record: "People" } });
    expect(mapView({ id: "c", block: "calendar", object: "person", start: "day" } as never, ctx as never)).toMatchObject({ titleWithheld: { key: "name" } });
  });
});

describe("a title on a card, in a list and in the calendar", () => {
  const specs = [f("name", "text", { sensitivity: "personal", record: "People", reads: true }), f("note", "text"), f("city", "text"), f("pay", "number"), f("grade", "text")];
  const card = (shown: FieldSpec[], title?: string) => {
    const p = parseGallery(cardListBlock({ card: title ? { title } : undefined } as never, specs, shown, { action: "a" }, "T", undefined).props.data);
    if (!p.ok) throw new Error(p.reason);
    return p.config;
  };
  it("a card list keeps a sensitive title that the view does not list", () => {
    const c = card(specs.slice(1), "name");
    expect(cardTitle(c.titleField, ROW)).toBe(NAME);
    expect(c.cardFields.map((x) => x.key)).toEqual(["note", "city"]);
  });
  it("the value of a withheld title takes no slot of another field", () => {
    expect(card(specs).cardFields.map((x) => x.key)).toEqual(["name", "note", "city"]);
    const keys = (level?: string) => {
      const list = [{ ...specs[0], sensitivity: level }, ...specs.slice(1), f("stage", "select", { options: ["Open"] })];
      const p = parseBoard(objectBoardBlock({ name: "person" }, list, new Set(), { action: "l" })?.props.data);
      return p.ok ? p.config.cardFields.map((x) => x.key) : [];
    };
    expect(keys("personal")).toEqual(["name", "note", "city", "pay"]);
    expect(keys()).toEqual(["note", "city", "pay"]);
  });
  it("an empty title in a list names the record for the owner, and shows a value that is there", () => {
    const first = (fields: FieldSpec[], row: Record<string, unknown>, named?: boolean) => fieldGrid(fields, [{ id: ID, ...row }], undefined, named).rows[0].cells[0];
    for (const row of [{}, { name: null }, { name: " " }]) expect(first(specs, row)).toBe(NAME);
    expect(first(specs, { name: "Ada" })).toBe("Ada");
    expect(first(specs, {}, false)).toBe("");
    expect(first(fieldsOf(), {})).toBe("");
    expect((gridData({ buffer: true, fields: specs }, [{ id: "n:1", name: null }]).rows as { cells: string[] }[])[0].cells[0]).toBe("");
  });
  it("a row with no text title still gets the drawn name", () => {
    expect(rowSubject([f("n", "number", { sensitivity: "personal", record: "People" })], { id: ID, n: 4 })).toBe(NAME);
    expect(rowSubject([f("n", "number")], { id: ID, n: 4 })).toBe(ID);
  });
  it("the calendar puts the marks first", () => {
    expect(idNameCut(specs[0], ID)).toBe("456789ab People");
  });
  it("a cleared cell of the sheet stays cleared when a fresh read hides the value", () => {
    const [name] = specs;
    const buf = fromStored([{ id: "l1", name: "Ada" }]);
    const cleared = setCell(buf, buf.rows[0].uid, name, "").buf;
    const once = syncStored(cleared, [{ id: "l1" }], specs);
    expect(once.rows[0].edits).toEqual({ name: null });
    expect(syncStored(once, [{ id: "l1" }], specs).rows[0].edits).toEqual({ name: null });
    expect(syncStored(cleared, [{ id: "l1" }], fieldsOf()).rows[0].edits).toEqual({});
  });
});

describe("a member who reads the field (the owner)", () => {
  const owner = (level?: string) => fieldSpecs(readableDetail({ access: "owner", objects: [object(level)] } as never as { access: "owner"; objects: never[] }).objects[0]);
  const viewer = () => fieldSpecs(readableDetail({ access: "viewer", objects: [object("personal")] } as never as { access: "viewer"; objects: never[] }).objects[0]);
  it("only the owner reads each field, and an app with no level keeps its objects", () => {
    expect(owner("personal").map((x) => x.reads)).toEqual([true, undefined, undefined, undefined]);
    expect(viewer().some((x) => x.reads)).toBe(false);
    const plain = [object()];
    expect(withReads(plain as never, readsFor("owner"))).toBe(plain);
    const one = withReads([object("personal")] as never, (o, k) => o === "person" && k === "name") as unknown as { fields: FieldSpec[] }[];
    expect(one[0].fields[0].reads).toBe(true);
  });
  it("no value reads as empty, and the mark stays a mark", () => {
    const [name] = parseFields(owner("personal"));
    expect(displayValue(name, undefined)).toBe("");
    expect(displayValue(name, MARK)).toBe("Restricted");
    expect(displayValue(viewer()[0], undefined)).toBe("Hidden");
  });
  const fields: FieldSpec[] = [
    f("mail", "text", { sensitivity: "personal", reads: true }), f("ok", "checkbox", { sensitivity: "personal", reads: true }), f("note", "text"),
  ];
  it("a blank save works, and a value that the form showed clears", () => {
    const stored = { id: "r", note: "x" };
    const blank = checkForm(fields, initialDrafts(fields, stored), stored, { opened: stored });
    expect(blank.ok && blank.value).toEqual({ note: "x" });
    const full = { ...stored, mail: "a@b.c", ok: true };
    const cleared = checkForm(fields, { ...initialDrafts(fields, full), mail: "", ok: false }, full, { opened: full });
    expect(cleared.ok && cleared.value).toEqual({ mail: null, ok: false, note: "x" });
    const need = [{ ...fields[0], required: true }];
    expect(checkForm(need, initialDrafts(need, stored), stored).ok).toBe(false);
  });
  it("a form that opened on a read with no proof clears nothing, before and after the late read", () => {
    // `test_r8_an_open_object_gives_a_personal_value_to_no_surface_but_the_app` shows that such a read exists for the owner.
    const opened = { id: "r", note: "x" };
    const drafts = initialDrafts(fields, opened);
    for (const now of [opened, { ...opened, mail: "a@b.c", ok: true }]) {
      const out = checkForm(fields, drafts, now, { opened });
      expect(out.ok && out.value).toEqual({ note: "x" });
    }
  });
});

describe("a new record with prefilled values", () => {
  const list = (level?: string) => [f("name", "text", { sensitivity: level, reads: true }), f("ok", "checkbox", { sensitivity: level, required: true, reads: true })];
  it("sends a prefilled value, and a required tick that nobody pressed, as main does", () => {
    const given = { name: "Ada" };
    for (const level of ["personal", "restricted", undefined]) {
      const out = checkForm(list(level), initialDrafts(list(level), given), given, { create: true });
      expect(out.ok && out.value).toEqual({ name: "Ada", ok: false });
    }
    const edit = checkForm(list("personal"), initialDrafts(list("personal"), given), given, { opened: given });
    expect(edit.ok && edit.value).toEqual({});
  });
});

describe("a form that saves twice", () => {
  it("compares with what it saved, so a value that goes back to the first one still goes out", () => {
    const mail = f("mail", "text", { sensitivity: "personal", reads: true });
    const first = { id: "r", mail: "a" };
    const back = checkForm([mail], { mail: "a" }, { id: "r", mail: "b" }, { opened: { ...first, mail: "b" } });
    expect(back.ok && back.value).toEqual({ mail: "a" });
    const src = readFileSync(new URL("../../components/studio/StudioForm.tsx", import.meta.url), "utf8");
    expect(src).toContain("if (out.ok) setBase((prev) => prev && { ...prev, ...check.value });");
    expect(src.match(/\{ opened: base, create, locked \}/g)).toHaveLength(4);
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
    const named = pasteInto(typed, columns as never, `${idName(name, "l1")}\tz`, { uid, key: "name" });
    expect(named.ok && named.buf.rows[0].edits).toEqual({ note: "z" });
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
