// The modules that a company makes, on the screen (CRX-1b, task 2734).
//
// Spec: `project-docs/specs/crm_conversational.md` CRM-M10, "CRX-1b build notes".
// The runner has no DOM, so each part is a pure rule or a string render. One
// `describe` for each of the five things a person must be able to do.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { buildLanes, parseBoard } from "@/lib/studio/boardModel";
import { createMover } from "@/lib/studio/boardMove";
import {
  MODULE_SORTS,
  moduleFieldRows,
  moduleRailRows,
  type CrmModule,
  type ModuleFieldDef,
  type ModuleRecord,
  type ModuleRecordPage,
} from "../lib/modules";
import {
  BASE_LABELS,
  DEFAULT_STAGES,
  FIELD_TYPE_CHOICES,
  MOVE_ACTION,
  NO_TAKING_AWAY,
  OWN_COLUMNS,
  OWN_SORTS,
  addStage,
  blankField,
  boardData,
  boardRow,
  emptyModuleDraft,
  emptyRecordDraft,
  emptyWords,
  isOwn,
  makeModuleOffered,
  moduleBody,
  moduleProblem,
  moveDoor,
  ownListQuery,
  ownListRow,
  recordBody,
  recordMenuItems,
  recordProblem,
  refusalPlace,
  stageDef,
  stageOptions,
  takeStages,
} from "../lib/ownModules";
import type { FieldDef } from "../lib/fields";
import CrmRail from "./CrmRail";
import { NewModuleForm } from "./NewModuleDialog";

const noop = () => undefined;
const src = (file: string) => readFileSync(new URL(file, import.meta.url), "utf-8");

const OWN: CrmModule = { api_name: "m_event_sign_ups", label: "Event sign-ups", singular_label: "Event sign-ups", count: 0, own: true };
const ZOHO: CrmModule = { api_name: "Products", label: "Products", singular_label: "Product", count: 3 };

const DEFS: FieldDef[] = [
  { key: "stage", label: "Stage", type: "select", options: ["New", "In progress", "Done"], position: 1, visible: true, source: "native", api_name: null, required: true },
  { key: "contact", label: "Contact", type: "lookup", options: null, position: 2, visible: true, source: "native", api_name: null, lookup_target: "contacts" },
  { key: "company_size", label: "Company size", type: "number", options: null, position: 3, visible: true, source: "native", api_name: null },
];

function record(id: string, stage: string | null, name = "Asha"): ModuleRecord {
  return {
    id, module: OWN.api_name, name, owner_email: "vj@example.com", fields: stage ? { stage } : {},
    ext_source: null, ext_id: null, ext_url: null, ext_created_at: "2026-12-10T10:00:00Z", ext_modified_at: null,
  };
}

// ── 1. Make a module ────────────────────────────────────────────────────────

describe("1. make a module", () => {
  it("starts with New, In progress and Done, and says that stages and fields stay", () => {
    expect(emptyModuleDraft().stages).toEqual([...DEFAULT_STAGES]);
    expect([...DEFAULT_STAGES]).toEqual(["New", "In progress", "Done"]);
    const html = renderToStaticMarkup(createElement(NewModuleForm, { saving: false, onCancel: noop, onCreate: async () => null }));
    expect(html).toContain(NO_TAKING_AWAY);
    expect(html).toContain("Create module");
    expect(html).toContain(">New<");
    // The sentence lives in one constant, so a second builder changes one line.
    expect(src("./NewModuleDialog.tsx")).not.toContain("cannot be taken away");
  });

  it("offers New module to an admin of a Native CRM on the flag, and to no one else", () => {
    expect(makeModuleOffered({ mode: "native", flag: true, isAdmin: true })).toBe(true);
    expect(makeModuleOffered({ mode: "native", flag: false, isAdmin: true })).toBe(false);
    expect(makeModuleOffered({ mode: "native", flag: true, isAdmin: false })).toBe(false);
    expect(makeModuleOffered({ mode: "mirror", flag: true, isAdmin: true })).toBe(false);
    expect(makeModuleOffered({ mode: null, flag: true, isAdmin: true })).toBe(false);
  });

  it("draws the New module row in the group More modules, and nothing with the flag off", () => {
    const on = renderToStaticMarkup(
      createElement(CrmRail, { tab: "deals", onSelect: noop, modules: { modules: [], active: null, onSelect: noop, make: { onNew: noop } } }),
    );
    expect(on).toContain("More modules");
    expect(on).toContain(">New module<");
    // The group opens by itself when it holds no module, so the first admin finds the row.
    const off = renderToStaticMarkup(
      createElement(CrmRail, { tab: "deals", onSelect: noop, modules: { modules: [], active: null, onSelect: noop, make: null } }),
    );
    expect(off).not.toContain("More modules");
    expect(off).not.toContain("New module");
  });

  it("keeps the row of a module with no record in the rail, marked as the company's own", () => {
    const rows = moduleRailRows([ZOHO, OWN]);
    expect(rows.map((r) => r.label)).toEqual(["Products", "Event sign-ups"]);
    expect(rows[1]?.own).toBe(true);
    const html = renderToStaticMarkup(
      createElement(CrmRail, { tab: "module", onSelect: noop, modules: { modules: [ZOHO, OWN], active: OWN.api_name, onSelect: noop, make: { onNew: noop } } }),
    );
    expect(html).toContain(">Event sign-ups<");
    expect(html).toContain(">New module<");
  });

  it("stops Create with the words of the server's limits", () => {
    const d = emptyModuleDraft();
    expect(moduleProblem(d)).toEqual({ where: "name", message: "Give the module a name." });
    expect(moduleProblem({ ...d, name: "x".repeat(41) })?.where).toBe("name");
    expect(moduleProblem({ ...d, name: "Sign-ups", stages: [] })?.where).toBe("stages");
    const f = blankField();
    expect(moduleProblem({ ...d, name: "Sign-ups", fields: [{ ...f, label: "" }] })?.where).toBe(f.key);
    for (const base of BASE_LABELS) {
      expect(moduleProblem({ ...d, name: "S", fields: [{ ...f, label: base.toLowerCase() }] })?.where).toBe(f.key);
    }
    const g = blankField();
    expect(moduleProblem({ ...d, name: "S", fields: [{ ...f, label: "City" }, { ...g, label: " city " }] })?.where).toBe(g.key);
    expect(moduleProblem({ ...d, name: "Event sign-ups", fields: [{ ...f, label: "City" }] })).toBeNull();
  });

  it("takes a stage as a chip on Enter or a comma, and counts the stage still in the box", () => {
    let d = emptyModuleDraft();
    d = takeStages(d, "Won,");
    expect(d.stages).toEqual([...DEFAULT_STAGES, "Won"]);
    expect(addStage(d, "won").stages).toEqual(d.stages); // a repeat adds nothing
    const typed = { ...d, name: "S", stageText: "Lost" };
    expect(moduleBody(typed).stages).toEqual([...DEFAULT_STAGES, "Won", "Lost"]);
  });

  it("offers plain words for the types, and no dropdown", () => {
    const types = FIELD_TYPE_CHOICES.map((c) => c.type);
    expect(types).not.toContain("select");
    expect(types).not.toContain("multiSelect");
    expect(FIELD_TYPE_CHOICES.map((c) => c.label)).toContain("Yes or no");
    const body = moduleBody({ ...emptyModuleDraft(), name: "  Event   sign-ups ", fields: [{ ...blankField(), label: "Company size", type: "number" }] });
    expect(body).toEqual({ name: "Event sign-ups", stages: [...DEFAULT_STAGES], fields: [{ label: "Company size", type: "number" }] });
  });

  it("shows a refusal of the server beside the part that it names", () => {
    const f = { ...blankField(), label: "City" };
    const d = { ...emptyModuleDraft(), name: "S", fields: [f] };
    expect(refusalPlace(d, "name")).toBe("name");
    expect(refusalPlace(d, "stages")).toBe("stages");
    expect(refusalPlace(d, "city")).toBe(f.key);
    expect(refusalPlace(d, null)).toBe("form");
  });
});

// ── 2. The list, sort and search ────────────────────────────────────────────

describe("2. the list of a module of the company", () => {
  it("asks only for sorts that the server takes", () => {
    // The mirrored list sorts by owner and by the modified date. The server gives 422 for both on a module of the company.
    expect(MODULE_SORTS).toContain("owner_email");
    for (const column of OWN_COLUMNS) if (column.sort) expect(OWN_SORTS).toContain(column.sort);
    expect(OWN_SORTS).not.toContain("owner_email");
    expect(OWN_SORTS).not.toContain("ext_modified_at");
    const q = ownListQuery({ q: " asha ", sort: "ext_modified_at", dir: "asc", owner: "vj@example.com", custom: { stage: ["New", "Done"] } });
    expect(q).toMatchObject({ q: "asha", owner: "vj@example.com", "custom.stage.in": "New,Done" });
    expect(q.sort).toBeUndefined(); // the server's default is the newest first
    expect(ownListQuery({ q: "", sort: "name", dir: "asc" })).toMatchObject({ sort: "name", dir: "asc" });
    expect(ownListQuery({ q: "", sort: null, dir: "desc" }, 2, 100)).toMatchObject({ page: 2, page_size: 100 });
  });

  it("draws the stage and the added date as plain text columns", () => {
    const row = ownListRow(record("r1", "In progress"));
    expect(row.stage_name).toBe("In progress");
    expect(String(row.added)).toMatch(/Dec/);
    expect(OWN_COLUMNS.map((c) => c.key)).toContain("stage_name");
  });

  it("knows a module of the company by its flag and not by its name", () => {
    expect(isOwn([ZOHO, OWN], OWN.api_name)).toBe(true);
    expect(isOwn([ZOHO, OWN], "Products")).toBe(false);
    expect(isOwn([{ ...OWN, own: undefined }], OWN.api_name)).toBe(false);
    expect(isOwn(null, OWN.api_name)).toBe(false);
  });

  it("reads the list again when the module turns out to be the company's own", () => {
    // The modules arrive after the first read. A key without `own` kept the rows of the first read, with no stage.
    expect(src("./ModuleList.tsx")).toContain('${own ? "own" : "zoho"}');
  });

  it("keeps the dates and the other filters out of the bar", () => {
    const bar = src("./ModuleList.tsx");
    expect(bar).toContain("dates={!own}");
    expect(bar).toContain('d.key === "stage"');
    expect(src("./FilterBar.tsx")).toContain('field.kind !== "range"');
  });
});

// ── 2b. Add a record, open it, edit it ──────────────────────────────────────

describe("2b. add a record", () => {
  it("starts at the first stage, with the owner who adds it", () => {
    const d = emptyRecordDraft(DEFS, "vj@example.com");
    expect(d).toEqual({ name: "", owner: "vj@example.com", values: { stage: "New" } });
  });

  it("needs a name and checks each field", () => {
    expect(recordProblem(DEFS, emptyRecordDraft(DEFS))).toEqual({ where: "name", message: "Give the record a name." });
    const bad = { ...emptyRecordDraft(DEFS), name: "Asha", values: { stage: "New", company_size: "ten" } };
    expect(recordProblem(DEFS, bad)?.where).toBe("company_size");
    const ok = { ...bad, values: { stage: "New", company_size: 10, contact: { id: "0b6f6f7e-5c1a-4d6e-9d0e-3a1f6a2b9c11", name: "Asha K" } } };
    expect(recordProblem(DEFS, ok)).toBeNull();
  });

  it("sends the name, the owner, and only the fields that hold a value", () => {
    const d = { name: " Asha ", owner: "vj@example.com", values: { stage: "New", company_size: 10, contact: { id: "0b6f6f7e-5c1a-4d6e-9d0e-3a1f6a2b9c11", name: "Asha K" }, city: "" } };
    expect(recordBody(DEFS, d)).toEqual({
      name: "Asha", owner_email: "vj@example.com", fields: { stage: "New", contact: { id: "0b6f6f7e-5c1a-4d6e-9d0e-3a1f6a2b9c11", name: "Asha K" }, company_size: 10 },
    });
    expect(recordBody(DEFS, { name: "A", owner: null, values: {} })).toEqual({ name: "A", fields: {} });
  });

  it("opens the New dialog from the list, the app bar and the empty state", () => {
    const page = src("../page.tsx");
    expect(page).toContain("setMakingRecord(true)");
    expect(page).toContain("<NewModuleRecordDialog");
    expect(src("./ModuleList.tsx")).toContain("onNew");
  });

  it("edits the stage, the owner and the contact on the record page, which an imported module also uses", () => {
    const sheet = src("./ModuleRecordSheet.tsx");
    expect(sheet).toContain("ownerDef(");
    expect(sheet).toContain("moduleEditable(def)");
    expect(sheet).toContain("RECORD_GONE");
  });

  it("shows each field of a module of the company on the record, so an empty one can be filled", () => {
    const page = (own: boolean): ModuleRecordPage => ({
      module: { ...OWN, own },
      record: record("r1", "New"),
      field_defs: DEFS as ModuleFieldDef[],
      links: {},
    });
    expect(moduleFieldRows(page(true)).map((r) => r.key)).toEqual(["stage", "contact", "company_size"]);
    // An imported module still shows only the fields that its record carries.
    expect(moduleFieldRows(page(false)).map((r) => r.key)).toEqual(["stage"]);
  });

  it("holds the place of Delete in the record menu, and draws no menu until it exists", () => {
    expect(recordMenuItems({})).toEqual([]);
    const run = vi.fn();
    const items = recordMenuItems({ onDelete: run });
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ id: "delete", danger: true });
    expect(src("./OwnRecordMenu.tsx")).toContain("lines.length === 0) return null");
  });
});

// ── 3. The board ────────────────────────────────────────────────────────────

describe("3. the board by stage", () => {
  const stages = stageOptions(stageDef(DEFS));
  const parsed = parseBoard(boardData(stages, "?mrec=m_event_sign_ups:"));
  it("makes one lane for each stage, and puts each card in its lane", () => {
    expect(stages).toEqual(["New", "In progress", "Done"]);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    expect(parsed.config.update).toBe(MOVE_ACTION);
    expect(parsed.config.phone).toBe("switch"); // a phone shows one lane and the "Move to" menu
    const lanes = buildLanes(parsed.config, [record("a", "New"), record("b", "Done"), record("c", "Done")].map(boardRow));
    expect(lanes.map((l) => [l.title, l.total])).toEqual([["New", 1], ["In progress", 0], ["Done", 2]]);
  });

  it("moves a card with one PATCH of the stage, and keeps the lane when it is accepted", async () => {
    if (!parsed.ok) throw new Error("board");
    const patch = vi.fn(async () => ({}));
    const onMoved = vi.fn();
    const door = moveDoor({ module: OWN.api_name, patch, onMoved, words: () => "x" });
    const mover = createMover(door, MOVE_ACTION, "stage");
    await mover.move("a", "New", "Done", "Done");
    expect(patch).toHaveBeenCalledWith(OWN.api_name, "a", { fields: { stage: "Done" } });
    expect(onMoved).toHaveBeenCalledTimes(1);
    expect(mover.getState().placed).toEqual({ a: "Done" });
    expect(mover.getState().alert).toBeNull();
  });

  it("puts the card back and says why when the server refuses", async () => {
    const door = moveDoor({
      module: OWN.api_name,
      patch: async () => { throw new Error("no"); },
      onMoved: noop,
      words: () => "The CRM is busy. Try again in a moment.",
    });
    const mover = createMover(door, MOVE_ACTION, "stage");
    await mover.move("a", "New", "Done", "Done");
    expect(mover.getState().placed).toEqual({});
    expect(mover.getState().alert).toContain("busy");
  });

  it("refuses an action that is not the move", async () => {
    const door = moveDoor({ module: "m", patch: vi.fn(), onMoved: noop, words: () => "x" });
    expect((await door.run("object:x.delete", { id: "a" })).ok).toBe(false);
  });

  it("uses the Studio Board, with no second board", () => {
    const board = src("./OwnModuleBoard.tsx");
    expect(board).toContain('from "@/components/studio/StudioBoard"');
    // A board with more stages than the width holds says so, with the cue of the Studio layouts.
    expect(board).toContain("<ScrollCue>");
    expect(src("./ModuleList.tsx")).toContain("<OwnModuleBoard");
  });
});

// ── 4. Empty states ─────────────────────────────────────────────────────────

describe("4. empty states that help", () => {
  it("says what is empty and gives the next step", () => {
    expect(emptyWords("Event sign-ups", false)).toEqual({
      title: "No records yet.",
      hint: "Add one, or let a web form fill this in.",
    });
    expect(emptyWords("Event sign-ups", true).title).toBe("No event sign-ups match.");
  });
});
