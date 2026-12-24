/**
 * SHARE-2c-2 fence: EVERY field type against EVERY write path. One rule: a sensitive key that the member did not touch
 * never goes out, and a key that they cleared goes out as a clear.
 *
 * The states of the stored value: `value`, `absent` (the key is not in the answer) and `mark` (`[restricted]`). Each runs
 * for a member who reads the field (the owner, `reads`) and for one who does not. The path `late` opens on the value,
 * and a later read hides it.
 *
 * The twin with no level must send what main sent before the slice. `fieldWrites.main.json` holds those bodies. This
 * file wrote it on main at 4eedf9b155, with `FIELD_WRITES_MAIN=1`.
 */
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { dataDrafts, dataEdit, updateEdit } from "@/app/workflows/lib/studioWrite";
import { type Draft, draftToValue, emptyDraft, valueToDraft } from "./blocks";
import * as board from "./boardModel";
import { createMover } from "./boardMove";
import { type FieldSpec, checkValue } from "./fieldCheck";
import { checkForm, initialDrafts } from "./formModel";
import { INLINE_TYPES, createEditor } from "./inlineEdit";
import { type RowAction, rowArgs } from "./rowAction";
import { buildSave, fromStored, setCell } from "./sheetModel";
import { pasteInto } from "./sheetPaste";

const MARK = "[restricted]";
const U1 = "11111111-1111-4111-8111-111111111111";
const U2 = "22222222-2222-4222-8222-222222222222";
/** Each type: more of its spec, the stored value and another value. */
const TYPES: Record<string, [Partial<FieldSpec>, unknown, unknown]> = {
  text: [{}, "Ada", "Bo"],
  textMany: [{ type: "text", many: true }, ["a", "b"], ["c"]],
  longText: [{}, "Long", "Short"],
  richText: [{}, "**a**", "b"],
  number: [{}, 12, 7],
  money: [{}, { minor: 1200, currency: "INR" }, { minor: 700, currency: "INR" }],
  date: [{}, "2026-11-01", "2026-12-02"],
  datetime: [{}, "2026-11-01T09:30:12.000Z", "2026-12-02T10:00:00.000Z"],
  checkbox: [{}, true, true],
  select: [{ options: ["Open", "Done"] }, "Open", "Done"],
  multiSelect: [{ options: ["Open", "Done"] }, ["Open"], ["Done"]],
  person: [{}, "a@example.com", "b@example.com"],
  relation: [{ to: "person" }, { id: U1 }, { id: U2 }],
  file: [{}, { id: U1 }, { id: U2 }],
  url: [{}, "https://a.example/", "https://b.example/"],
  email: [{}, "a@example.com", "b@example.com"],
  phone: [{}, "+911234567890", "+911234567891"],
  geo: [{}, { lat: 1, lng: 2 }, { lat: 3, lng: 4 }],
  rating: [{}, 3, 5],
  duration: [{}, 3600, 60],
  quantity: [{ units: ["mg"] }, { value: "5", unit: "mg" }, { value: "6", unit: "mg" }],
  percent: [{}, 1250, 500],
  barcode: [{ format: "code128" }, "ABC", "DEF"],
  autonumber: [{}, "A-1", "A-2"],
  coded: [{ system: "ICD-10" }, { system: "ICD-10", code: "A00" }, { system: "ICD-10", code: "B00" }],
};
const PATHS = ["edit", "late", "create", "prefill", "workflow", "workflowSet", "workflowAdd", "inline", "sheet", "paste", "row", "board"] as const;
type Path = (typeof PATHS)[number];
const STATES = ["value", "absent", "mark"] as const;
type State = (typeof STATES)[number];
const TOUCHES = ["none", "clear", "type"] as const;
type Touch = (typeof TOUCHES)[number];

const NOTE: FieldSpec = { key: "note", type: "text" };
const spec = (name: string, more: Partial<FieldSpec> = {}): FieldSpec => ({ key: "k", type: name as FieldSpec["type"], ...TYPES[name][0], ...more });
/** Does this path take the field? The rest has no control there: `formFields` drops an autonumber. */
const takes = (path: Path, f: FieldSpec): boolean =>
  ["inline", "sheet", "paste"].includes(path) ? INLINE_TYPES.has(f.type) && !f.many : path === "board" ? f.type === "select" : path === "row" || f.type !== "autonumber";
/** The states that a path knows. A new record has no stored value, and `late` opens on the value. */
const statesOf = (path: Path): readonly State[] => (["create", "workflow", "workflowAdd"].includes(path) ? ["absent"] : ["late", "workflowSet", "prefill"].includes(path) ? ["value"] : STATES);

/** What goes out: the body, "refused", or null when nothing is sent. */
async function send(path: Path, f: FieldSpec, state: State, touch: Touch): Promise<unknown> {
  const [, stored, other] = TYPES[f.many ? "textMany" : f.type];
  const row = { id: "r1", note: "x", ...(state === "value" ? { k: stored } : state === "mark" ? { k: MARK } : {}) } as Record<string, unknown> & { id: string };
  const plain = { ...f, sensitivity: undefined, reads: undefined };
  const typed = valueToDraft(plain, other);
  const blank: Draft = emptyDraft(f);
  const drafted = (start: Record<string, Draft>) => (touch === "none" ? start : { ...start, k: touch === "clear" ? blank : typed });
  const said = (r: { ok: boolean; value?: unknown; patch?: { data: unknown } }) => (r.ok ? r.value ?? r.patch?.data : "refused");
  const run = vi.fn(async () => ({ ok: true as const }));
  const door = { scope: "t", read: async () => [], run } as never;
  const calls = () => (run.mock.calls as unknown as [string, { data: unknown }][])[0]?.[1].data ?? null;
  switch (path) {
    case "edit": return said(checkForm([f, NOTE], drafted(initialDrafts([f, NOTE], row)), row, { opened: row }));
    case "late": return said(checkForm([f, NOTE], drafted(initialDrafts([f, NOTE], row)), { id: "r1", note: "x" }, { opened: row }));
    case "prefill": {
      const { id: _id, ...given } = row;
      void _id;
      return said(checkForm([f, NOTE], drafted(initialDrafts([f, NOTE], given)), given, { create: true }));
    }
    case "create": return said(checkForm([f, NOTE], drafted(initialDrafts([f, NOTE]))));
    case "workflow": return said(dataEdit([f, NOTE], drafted(dataDrafts([f, NOTE], {}))));
    case "workflowSet": return said(dataEdit([f, NOTE], drafted(dataDrafts([f, NOTE], { k: stored }))));
    case "workflowAdd": return said(updateEdit([f, NOTE], ["k"], drafted(dataDrafts([f, NOTE], {}))));
    case "inline": {
      if (f.type === "checkbox" && touch === "none") return null;
      const ed = createEditor(door, "object:person.update", [f, NOTE]);
      await ed.commit("r1", "k", drafted({ k: valueToDraft(f, row.k) }).k, row.k);
      return ed.getState().alert ? "refused" : calls();
    }
    case "sheet":
    case "paste": {
      const buf = fromStored([row]);
      const uid = buf.rows[0].uid;
      let next = buf;
      if (path === "sheet" && !(f.type === "checkbox" && touch === "none")) {
        const out = setCell(buf, uid, f, drafted({ k: valueToDraft(f, row.k) }).k);
        if (out.error) return "refused";
        next = out.buf;
      } else if (path === "paste") {
        const words = touch === "clear" ? "" : touch === "type" ? String(other) : state === "value" ? String(stored) : state === "mark" ? "Restricted" : f.reads ? "" : "Hidden";
        const out = pasteInto(buf, [f, NOTE].map((field) => ({ field, editable: true })), `${words}\ty`, { uid, key: "k" });
        if (!out.ok) return "refused";
        next = out.buf;
      }
      const save = buildSave(next, { recordId: "p", linesKey: "l", canWrite: true });
      return save.ok ? (save.body.args.data.l[0] as { data: unknown }).data : null;
    }
    case "row": return rowArgs({ action: "a", label: "Do", args: { k: "k" }, sensitive: f.sensitivity ? ["k"] : [] } as unknown as RowAction, row);
    case "board": {
      const p = board.parseBoard({ fields: [NOTE, f], groupBy: "k" });
      if (!p.ok) return p.reason;
      if (touch === "none") return null;
      const lane = { value: touch === "clear" ? null : String(other), title: "To" };
      // `moveOf` is not on main, where a drop has no guard.
      const move = board.moveOf ? board.moveOf(p.config, row, lane) : { from: board.optionOf(p.config, row), to: lane.value, title: "To" };
      if (move) await createMover(door, "object:person.update", "k").move("r1", move.from, move.to, move.title);
      return calls();
    }
  }
}

const cases = (paths: readonly Path[]) => Object.keys(TYPES).flatMap((name) => paths
  .map((path) => ({ name, path }))
  .filter(({ path }) => takes(path, spec(name))));
const fields = (name: string, more: Partial<FieldSpec>) => ({ ...spec(name, more), type: (TYPES[name][0].type ?? name) as FieldSpec["type"] });
const has = (out: unknown) => !!out && typeof out === "object" && Object.hasOwn(out, "k");
const MEMBERS = [["personal", true], ["personal", false], ["restricted", true], ["restricted", false]] as const;

describe("a sensitive field, for each type and each write path", () => {
  it.each(cases(PATHS))("$name, $path", async ({ name, path }) => {
    for (const [sensitivity, reads] of MEMBERS) for (const required of [false, true]) for (const state of statesOf(path)) {
      const f = fields(name, { sensitivity, required, ...(reads ? { reads: true } : {}) });
      const at = `${sensitivity} reads=${reads} required=${required} ${state}`;
      const tick = f.type === "checkbox";
      const shown = state === "value";
      const none = await send(path, f, state, "none");
      const clear = await send(path, f, state, "clear");
      const typed = await send(path, f, state, "type");
      if (path === "row") {
        // A row argument is a bound value and no edit: it goes when the member sees it.
        expect(has(none), at).toBe(shown);
        continue;
      }
      // 1. Not touched: never a key. A step of a workflow holds its own data, so a set key stays there.
      const isNew = ["create", "workflow", "workflowAdd"].includes(path);
      // An unchanged file never goes out, as on main. No file field takes a level.
      if (path === "workflowSet" || path === "prefill") expect(has(none), at).toBe(path === "workflowSet" || f.type !== "file");
      else if (path === "workflowAdd") expect(tick ? none : none === "refused", at).toEqual(tick ? { k: false } : true);
      else if (isNew && required) expect(tick ? (none as { k: unknown }).k : none, at).toBe(tick ? false : "refused");
      // A required field that the member knows to be empty gets the normal refusal, and nothing goes out.
      else if (none === "refused") expect([["edit", "inline", "sheet"].includes(path), state, required, reads, tick], at).toEqual([true, "absent", true, true, false]);
      else expect(has(none), at).toBe(false);
      // 2. Typed: the value goes out, on each path.
      if (path === "board" && state !== "value" && !(reads && state === "absent")) expect(typed, at).toBeNull();
      // "Yes" over a "Yes" is no change.
      else if (tick && shown && path !== "workflowSet" && path !== "prefill") expect(has(typed), at).toBe(false);
      else {
        const want = checkValue(f, draftToValue(f, valueToDraft({ ...f, sensitivity: undefined }, TYPES[name][2])));
        expect((typed as { k: unknown }).k, at).toEqual(want.ok ? want.value : "no sample");
      }
      // 3. Cleared: a value that the member saw goes out as a clear, and a required one is refused.
      if (path === "board" || path.startsWith("workflow") || path === "create") continue;
      if (tick) {
        // A press to "No" is an edit. Blank text of a paste over no value is none.
        expect(has(clear) ? (clear as { k: unknown }).k : undefined, at).toBe(path === "paste" && !shown ? undefined : false);
      } else if (shown) expect(required ? clear : (clear as { k: unknown }).k, at).toBe(required ? "refused" : null);
      else if (clear !== "refused") expect(has(clear), at).toBe(false);
      else expect([required, reads, state], at).toEqual([true, true, "absent"]);
    }
  });
});

describe("a field with no level", () => {
  const file = new URL("./fieldWrites.main.json", import.meta.url);
  it("sends the body of main, for each type, path, state and touch", async () => {
    const out: Record<string, unknown> = {};
    for (const { name, path } of cases(PATHS)) {
      for (const state of statesOf(path)) for (const required of [false, true]) for (const touch of TOUCHES) {
        out[`${name} ${path} ${state} ${required ? "required " : ""}${touch}`] = (await send(path, fields(name, { required }), state, touch)) ?? null;
      }
    }
    if (process.env.FIELD_WRITES_MAIN) writeFileSync(file, `${JSON.stringify(out, null, 0).replaceAll('},"', '},\n"').replaceAll('null,"', 'null,\n"')}\n`);
    expect(existsSync(file)).toBe(true);
    expect(JSON.parse(JSON.stringify(out))).toEqual(JSON.parse(readFileSync(file, "utf8")));
    expect(Object.keys(out).length).toBeGreaterThan(1_000);
  });
});
