/**
 * STU-G3a fence (sample data): the Preview of a draft reads SAMPLE rows and writes nothing.
 *
 * Mutation 1: make `makeDraftDoor().run` return `{ ok: true }`. "refuses every write" turns red.
 * Mutation 2: use `Math.random` or `Date.now` in `sampleRowsFor`. "is fixed" and "calls no network" turn red.
 * Mutation 3: drop a field type from `one()`. "gives a value for each of the 24 types" turns red.
 * Mutation 4: call `fetch` in `sampleRows.ts`. "calls no network" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { FIELD_TYPE_LIST } from "./blocks";
import type { FieldSpec } from "./fieldCheck";
import { validateRecord } from "./fieldCheck";
import { FRAME_SAMPLE_LABEL, SAMPLE_COUNT, SAMPLE_LABEL, PREVIEW_KEPT, SAMPLE_REFUSAL, listedObject, droppedSampleLines, liveLine, makeDraftDoor, makeRefusingDoor, makeTestDoor, sampleRowsFor } from "./sampleRows";

const all: FieldSpec[] = FIELD_TYPE_LIST.map((type) => ({
  key: `f_${type}`, type, ...(type === "select" || type === "multiSelect" ? { options: ["Open", "Done"] } : {}),
  ...(type === "relation" ? { to: "site" } : {}),
  ...(type === "quantity" ? { units: ["kg", "t"] } : {}),
  ...(type === "barcode" ? { format: "ean13" } : {}),
  ...(type === "coded" ? { system: "X-SYS" } : {}),
}));

describe("sampleRowsFor", () => {
  it("gives a value for each of the 24 types", () => {
    const [row] = sampleRowsFor(all, 1);
    for (const f of all) expect(row[f.key], f.type).not.toBeUndefined();
    expect(all).toHaveLength(24);
  });

  it("is fixed: the same fields give the same rows", () => {
    expect(sampleRowsFor(all)).toEqual(sampleRowsFor(all));
    expect(sampleRowsFor(all)).toHaveLength(SAMPLE_COUNT);
  });

  it("gives each row an id, and cycles the options of a select", () => {
    const rows = sampleRowsFor([{ key: "st", type: "select", options: ["Open", "Done"] }], 3);
    expect(rows.map((r) => r.id)).toEqual(["s1", "s2", "s3"]);
    expect(rows.map((r) => r.st)).toEqual(["Open", "Done", "Open"]);
  });

  it("makes a value that the field check accepts", () => {
    const [row] = sampleRowsFor(all, 1);
    const { id: _id, ...data } = row;
    void _id;
    expect(validateRecord(all, data).ok).toBe(true);
  });

  it("holds a list in a field of many values, and no row for no count", () => {
    expect(sampleRowsFor([{ key: "t", type: "text", many: true }], 1)[0].t).toEqual(["t 1"]);
    expect(sampleRowsFor([], 2)).toEqual([{ id: "s1" }, { id: "s2" }]);
    expect(sampleRowsFor(all, 0)).toEqual([]);
  });
});

describe("makeDraftDoor", () => {
  const door = makeDraftDoor("p1:h1", { visit: [{ key: "title", type: "text" }] });

  it("reads the sample rows of the object in a list action", async () => {
    expect(listedObject("object:visit.list")).toBe("visit");
    expect(listedObject("object:visit.create")).toBeNull();
    expect(await door.read({ action: "object:visit.list" })).toHaveLength(SAMPLE_COUNT);
    expect(await door.read({ action: "object:other.list" })).toEqual([]);
    expect(await door.read({ action: "nope" })).toEqual([]);
  });

  it("scopes its cache by the package and the draft hash", () => {
    expect(door.scope).toBe("sample:p1:h1");
  });

  it("refuses an action that is not a write of a known object, with a sentence", async () => {
    for (const a of ["object:other.create", "send:mail", "object:visit.list"]) {
      expect(await door.run(a, { id: "s1", data: { title: "x" } })).toEqual({ ok: false, message: SAMPLE_REFUSAL });
    }
    expect(SAMPLE_LABEL).toBe("Sample data. Changes stay in this session only.");
  });

  it("calls no network", () => {
    const src = readFileSync(new URL("./sampleRows.ts", import.meta.url), "utf8");
    expect(src).not.toMatch(/\bfetch\(|XMLHttpRequest|Math\.random|Date\.now/);
  });
});

describe("makeDraftDoor preview store (G4b)", () => {
  const objects = {
    visit: [
      { key: "title", type: "text", required: true },
      { key: "status", type: "select", options: ["Open", "Done"] },
    ] as FieldSpec[],
  };
  const list = { action: "object:visit.list" };

  it("creates a record that the next read shows", async () => {
    const door = makeDraftDoor("p:h", objects);
    expect((await door.run("object:visit.create", { data: { title: "New", status: "Open" } })).ok).toBe(true);
    const rows = await door.read(list);
    expect(rows).toHaveLength(SAMPLE_COUNT + 1);
    expect(rows[rows.length - 1]).toMatchObject({ id: `s${SAMPLE_COUNT + 1}`, title: "New" });
  });

  it("updates a record, and a patch joins the stored record (a Board move)", async () => {
    const door = makeDraftDoor("p:h", objects);
    const before = (await door.read(list))[0];
    const r = await door.run("object:visit.update", { id: "s1", data: { status: before.status === "Open" ? "Done" : "Open" } });
    expect(r).toMatchObject({ ok: true, message: PREVIEW_KEPT, data: { record: { id: "s1" } } });
    const after = (await door.read(list))[0];
    expect(after.status).not.toBe(before.status);
    expect(after.title).toBe(before.title);
    await door.run("object:visit.update", { id: "s1", data: { title: "Edited" } });
    expect((await door.read(list))[0].title).toBe("Edited");
  });

  it("deletes a record, and says so for a record that is gone", async () => {
    const door = makeDraftDoor("p:h", objects);
    expect((await door.run("object:visit.delete", { id: "s2" })).ok).toBe(true);
    const rows = await door.read(list);
    expect(rows).toHaveLength(SAMPLE_COUNT - 1);
    expect(rows.some((r) => r.id === "s2")).toBe(false);
    expect(await door.run("object:visit.delete", { id: "s2" })).toEqual({ ok: false, message: "That record is gone." });
    expect((await door.run("object:visit.update", { id: "nope", data: { title: "x" } })).ok).toBe(false);
  });

  it("refuses an invalid record with the validator's sentence, and keeps the rows", async () => {
    const door = makeDraftDoor("p:h", objects);
    const before = await door.read(list);
    const bad = await door.run("object:visit.create", { data: { status: "Open" } });
    expect(bad.ok).toBe(false);
    const check = validateRecord(objects.visit, { status: "Open" });
    expect(check.ok).toBe(false);
    if (!check.ok) expect(bad.message).toBe(check.problems[0].message);
    const unknown = await door.run("object:visit.update", { id: "s1", data: { status: "Nope" } });
    expect(unknown.ok).toBe(false);
    expect(await door.read(list)).toEqual(before);
  });

  it("keeps the store inside one door instance", async () => {
    const a = makeDraftDoor("p:h", objects);
    const b = makeDraftDoor("p:h", objects);
    await a.run("object:visit.delete", { id: "s1" });
    expect(await a.read(list)).toHaveLength(SAMPLE_COUNT - 1);
    expect(await b.read(list)).toHaveLength(SAMPLE_COUNT);
  });

  it("returns copies, so a caller cannot change the store", async () => {
    const door = makeDraftDoor("p:h", objects);
    (await door.read(list))[0].title = "Changed";
    expect((await door.read(list))[0].title).not.toBe("Changed");
  });

  it("uses no browser storage", () => {
    const src = readFileSync(new URL("./sampleRows.ts", import.meta.url), "utf8");
    expect(src).not.toMatch(/localStorage|sessionStorage|indexedDB/);
  });
});

describe("the live line of the app pane (STU-I11b)", () => {
  it("names the server and says that nothing is sent, beside the sample line", () => {
    expect(liveLine("github")).toBe("Live data from github. Nothing is sent.");
    expect(FRAME_SAMPLE_LABEL).toBe("Sample data. Nothing is saved.");
  });
});

// STU-CF-R3 (task 5554). Believable sample data, and the app's own rows.
// Mutation: fix the dates (`2026-11-..`) again -> "spreads the dates around today" turns red.
// Mutation: link a relation to `sample-<to>-<n>` again -> "links a relation to a real sample row" turns red.
// Mutation: drop `validateRecord` for an own row -> "drops an own row that fails" turns red.
describe("STU-CF-R3: believable sample rows", () => {
  const TODAY = new Date("2026-12-08T10:00:00Z");
  const days = (iso: string) => Math.round((Date.parse(iso) - Date.parse("2026-12-08")) / 86_400_000);

  it("spreads the dates around today: about 10 days back to 14 days ahead, and fixed for a day", () => {
    const f: FieldSpec[] = [{ key: "when", type: "date" }, { key: "at", type: "datetime" }];
    const rows = sampleRowsFor(f, 5, { codeFirst: true, today: TODAY });
    expect(rows.map((r) => days(String(r.when)))).toEqual([-10, -4, 2, 8, 14]);
    expect(String(rows[0].at)).toBe("2026-11-28T09:30:00Z");
    expect(sampleRowsFor(f, 5, { codeFirst: true, today: TODAY })).toEqual(rows);
    for (const r of rows) expect(validateRecord(f, { when: r.when, at: r.at }).ok).toBe(true);
  });

  it("puts a due date after the day of the row", () => {
    const rows = sampleRowsFor([{ key: "when", type: "date" }, { key: "due_date", type: "date" }], 5, { codeFirst: true, today: TODAY });
    for (const r of rows) expect(days(String(r.due_date))).toBe(days(String(r.when)) + 4);
  });

  it("links a relation to a real sample row of an object of the app", () => {
    const rows = sampleRowsFor([{ key: "customer", type: "relation", to: "customer" }], 5, { codeFirst: true, today: TODAY, objects: ["customer"] });
    expect(rows.map((r) => r.customer)).toEqual([{ id: "s1" }, { id: "s2" }, { id: "s3" }, { id: "s4" }, { id: "s5" }]);
    const ids = new Set(sampleRowsFor([{ key: "name", type: "text" }], 5).map((r) => r.id));
    for (const r of rows) expect(ids.has((r.customer as { id: string }).id)).toBe(true);
    // A core target (task, person) keeps the id of its sample picker.
    expect(sampleRowsFor([{ key: "p", type: "relation", to: "project" }], 1)[0].p).toEqual({ id: "sample-project-1" });
  });

  it("links a relation to its own object at the previous row, so no row links to itself", () => {
    const f: FieldSpec[] = [{ key: "parent", type: "relation", to: "task" }];
    const rows = sampleRowsFor(f, 5, { codeFirst: true, today: TODAY, objects: ["task"], self: "task" });
    expect(rows.map((r) => r.parent)).toEqual([null, { id: "s1" }, { id: "s2" }, { id: "s3" }, { id: "s4" }]);
    for (const r of rows) expect((r.parent as { id: string } | null)?.id).not.toBe(r.id);
  });

  it("gives common field names short realistic values", () => {
    const f: FieldSpec[] = ["name", "title", "customer", "company", "email", "phone", "city", "address", "subject", "description", "notes", "owner", "assignee"]
      .map((key) => ({ key, type: "text" as const }));
    const [row] = sampleRowsFor(f, 1, { codeFirst: true, today: TODAY });
    expect(row.name).toBe("Asha Nair");
    expect(row.company).toBe("Kulkarni Textiles");
    expect(row.city).toBe("Pune");
    expect(String(row.email)).toMatch(/^[a-z]+@example\.in$/);
    expect(String(row.phone)).toMatch(/^\+91\d{10}$/);
    for (const k of Object.keys(row)) if (k !== "id") expect(String(row[k]), k).not.toMatch(/ 1$/);
    // A thing's name is not a person, and an unknown key keeps its label and number.
    const other = sampleRowsFor([{ key: "product_name", type: "text", label: "Product name" }, { key: "weird", type: "text", label: "Weird" }], 2, { codeFirst: true });
    expect(other.map((r) => r.product_name)).toEqual(["Product name 1", "Product name 2"]);
    expect(other[1].weird).toBe("Weird 2");
  });

  it("uses the own rows by slot, and drops an own row that fails the field check", () => {
    const f: FieldSpec[] = [{ key: "title", type: "text", required: true }, { key: "n", type: "number" }];
    const err = vi.spyOn(console, "error").mockImplementation(() => {});
    const rows = sampleRowsFor(f, 5, { codeFirst: true, today: TODAY, self: "job", own: [{ title: "Mine one", n: 7 }, { n: 1 }, { title: "Mine three", extra: 1 }, { title: "Mine four" }] });
    // STU-CF-R4: each dropped row is named in a console.error, with its reason.
    expect(err).toHaveBeenCalledTimes(2);
    expect(String(err.mock.calls[0][0])).toContain("Sample row 2 of job is dropped");
    expect(String(err.mock.calls[0][0])).toContain("title: This field is required.");
    err.mockRestore();
    expect(rows).toHaveLength(5);
    expect(rows[0]).toEqual({ id: "s1", title: "Mine one", n: 7 });
    expect(rows[1].title).not.toBeUndefined();
    expect(rows[2].title).not.toBe("Mine three");
    expect(rows[3]).toEqual({ id: "s4", title: "Mine four" });
    expect(rows.map((r) => r.id)).toEqual(["s1", "s2", "s3", "s4", "s5"]);
  });

  // STU-CF-R4 (task 5554). The author check reads these lines as errors, so a swapped row fails it.
  it("lists the own rows that the preview drops, and treats a required file field as no fault", () => {
    const fields = { job: [{ key: "title", type: "text" as const, required: true }, { key: "receipt", type: "file" as const, required: true }, { key: "phone", type: "phone" as const }] };
    const lines = droppedSampleLines(fields, { job: [{ title: "A", phone: "+919876543210" }, { title: "B", phone: "+91 98765 43210" }] });
    expect(lines).toHaveLength(1);
    expect(lines[0]).toContain("Sample row 2 of job is dropped");
    expect(lines[0]).toContain("phone:");
    expect(lines[0]).not.toContain("98765");
    expect(droppedSampleLines(fields, undefined)).toEqual([]);
    // An empty text in a field that is not required is checked, as the store does, and it passes.
    expect(droppedSampleLines({ job: [{ key: "title", type: "text" as const }] }, { job: [{ title: "" }] })).toEqual([]);
  });

  it("shows up to 8 own rows, and the doors serve them first", async () => {
    const own = Array.from({ length: 9 }, (_, i) => ({ title: `Own ${i + 1}` }));
    const fields = { job: [{ key: "title", type: "text" as const }] };
    const door = makeDraftDoor("p", fields, { codeFirst: true, samples: { job: own }, today: TODAY });
    const rows = await door.read({ action: "object:job.list" });
    expect(rows.map((r) => r.title)).toEqual(own.slice(0, 8).map((r) => r.title));
    const refusing = makeRefusingDoor("p", fields, { codeFirst: true, samples: { job: own.slice(0, 2) }, today: TODAY });
    expect((await refusing.read({ action: "object:job.get", args: { id: "s2" } }))[0].title).toBe("Own 2");
  });
});

describe("STU-CF-R3: the preview doors take the server body shape and vet actions", () => {
  const fields = { job: [{ key: "title", type: "text" as const, required: true }] };
  it("makeDraftDoor takes a bare row, and {id, ...fields} for an update", async () => {
    const door = makeDraftDoor("p", fields, { codeFirst: true });
    expect((await door.run("object:job.create", { title: "Bare" })).ok).toBe(true);
    let rows = await door.read({ action: "object:job.list" });
    expect(rows.at(-1)).toMatchObject({ title: "Bare" });
    expect((await door.run("object:job.update", { id: "s1", title: "Flat" })).ok).toBe(true);
    rows = await door.read({ action: "object:job.list" });
    expect(rows[0]).toMatchObject({ id: "s1", title: "Flat" });
    expect((await door.run("object:job.delete", { id: "s1" })).ok).toBe(true);
  });
  it("vet names an unknown action and an undeclared object, and lets a declared one pass", () => {
    const door = makeRefusingDoor("p", fields, { codeFirst: true, actions: ["close_job"] });
    expect(door.vet!("job_list")).toContain('Unknown action "job_list". Read rows with door.read({action: "object:job.list"}).');
    expect(door.vet!("object:ghost.list")).toContain('The app has no object "ghost"');
    for (const ok of ["object:job.list", "object:job.aggregate", "close_job", "integration:x.y", "workflow:w"]) expect(door.vet!(ok), ok).toBeNull();
  });
});

// STU-LAND (task 5554). The preview doors are in every Studio org. Off the code-first fact the rows and the doors are
// main's. Mutation: give the off arm the realistic rows, `me`, `vet` or the write body of the fact -> red.
describe("off the code-first fact, the rows and the doors are main's", () => {
  const TODAY = new Date("2026-12-08T10:00:00Z");
  it("gives main's values, whatever the other options say", () => {
    const f: FieldSpec[] = [
      { key: "name", type: "text", label: "Name" }, { key: "when", type: "date" }, { key: "amount", type: "money" },
      { key: "mail", type: "email" }, { key: "phone", type: "phone" }, { key: "parent", type: "relation", to: "task" },
    ];
    const rows = sampleRowsFor(f, 2, { today: TODAY, objects: ["task"], self: "task", own: [{ name: "Mine" }] });
    expect(rows).toEqual([
      { id: "s1", name: "Name 1", when: "2026-11-02", amount: { minor: 125000, currency: "INR" }, mail: "contact1@example.com", phone: "+919876543211", parent: { id: "sample-task-1" } },
      { id: "s2", name: "Name 2", when: "2026-11-04", amount: { minor: 250000, currency: "INR" }, mail: "contact2@example.com", phone: "+919876543212", parent: { id: "sample-task-2" } },
    ]);
  });
  it("makes doors with no sample viewer and no vet, and a write takes its arguments as they came", async () => {
    const fields = { job: [{ key: "title", type: "text" as const, required: true }] };
    for (const door of [makeDraftDoor("p", fields, { actions: ["x"] }), makeRefusingDoor("p", fields, { actions: ["x"] })]) {
      expect(door.me).toBeUndefined();
      expect(door.vet).toBeUndefined();
    }
    // Main's draft door reads `args.data` of a create. A bare row has none, so the field check refuses it.
    const door = makeDraftDoor("p", fields);
    expect((await door.run("object:job.create", { title: "Bare" })).ok).toBe(false);
    expect((await door.run("object:job.create", { data: { title: "Wrapped" } })).ok).toBe(true);
  });
});

// STU-FILE Q8 (task 5776). No sample row of the frame holds a file value: a fake id names no file, and a screen
// would show it as a file. Mutation (2026-12-09): give `one()` its fake UUID back -> this test turns red.
describe("a sample row holds no file (STU-FILE Q8)", () => {
  it("gives a file field null, and a many file field an empty list", () => {
    const rows = sampleRowsFor([
      { key: "title", type: "text", label: "Title", required: true },
      { key: "receipt", type: "file", label: "Receipt", required: true },
      { key: "photos", type: "file", label: "Photos", many: true },
    ], 5, { codeFirst: true });
    expect(rows).toHaveLength(5);
    for (const row of rows) {
      expect(row.receipt).toBeNull();
      expect(row.photos).toEqual([]);
    }
  });
});

describe("task 6658: a write in the draft answers as the live door does", () => {
  // Round 5 rebuild: the live door answers a create with {ok, data: {record: {id, data, ...}}}. A screen that reads
  // res.data.record.id must work in the draft too. Mutation: drop `data` from the answer of writeOn -> red.
  const objects: Record<string, FieldSpec[]> = { customer: [{ key: "name", type: "text" }] };
  for (const [name, make] of [["draft", makeDraftDoor], ["test", makeTestDoor]] as const) {
    it(`the ${name} door gives the new record of a create, the record of an update, and the id of a delete`, async () => {
      const door = make("p:h", objects, { codeFirst: true });
      const made = await door.run("object:customer.create", { data: { name: "Acme" } });
      expect(made.ok).toBe(true);
      const rec = (made.data as { record: { id: string; data: Record<string, unknown> } }).record;
      expect(rec.data.name).toBe("Acme");
      const listed = await door.read({ action: "object:customer.list" });
      expect(listed.some((r) => r.id === rec.id)).toBe(true);
      const changed = await door.run("object:customer.update", { id: rec.id, data: { name: "Acme Ltd" } });
      expect((changed.data as { record: { id: string } }).record.id).toBe(rec.id);
      const gone = await door.run("object:customer.delete", { id: rec.id });
      expect(gone.data).toEqual({ deleted: true, id: rec.id });
    });
  }
});

describe("task 6681: a history read in a draft answers as the live door does", () => {
  // Round 5: the draft doors gave no row for object:<o>.history, and live gives ONE row {history, next}, so a screen
  // that put the rows in a panel drew in the draft and crashed live. Mutation: drop the history arm of a door -> red.
  const objects: Record<string, FieldSpec[]> = { request: [{ key: "title", type: "text" }] };
  for (const [name, door] of [
    ["refusing", makeRefusingDoor("p:h", objects, { codeFirst: true })],
    ["draft", makeDraftDoor("p:h", objects, { codeFirst: true })],
    ["test", makeTestDoor("p:h", objects, { codeFirst: true })],
  ] as const) {
    it(`the ${name} door gives one row with a history list and a next`, async () => {
      const rows = await door.read({ action: "object:request.history", args: { id: "s1" } });
      expect(rows).toHaveLength(1);
      expect(Array.isArray(rows[0].history)).toBe(true);
      expect(rows[0]).toHaveProperty("next", null);
      // The change holds {field: {new}}, as a create does live (review of PR 4918).
      const change = (rows[0].history as { changes: Record<string, { new: unknown }> }[])[0];
      expect(Object.values(change.changes)[0]).toHaveProperty("new");
      expect(await door.read({ action: "object:nothing.history", args: { id: "s1" } })).toEqual([]);
    });
  }
});

describe("task 6674: a create drops a blank text of an optional field, as the store does", () => {
  // Round 5: a customer with no phone could not be saved. Mutation: drop the dropBlankTexts call of writeOn -> red.
  const objects: Record<string, FieldSpec[]> = {
    customer: [{ key: "name", type: "text", required: true }, { key: "phone", type: "phone" }, { key: "email", type: "email" }],
  };
  it("saves a customer with a blank phone and email, and still refuses a blank name", async () => {
    const door = makeDraftDoor("p:h", objects, { codeFirst: true });
    const made = await door.run("object:customer.create", { data: { name: "Acme", phone: "", email: "  " } });
    expect(made.ok).toBe(true);
    const refused = await door.run("object:customer.create", { data: { name: "", phone: "" } });
    expect(refused.ok).toBe(false);
  });
});

describe("task 6685: an update drops a resent blank that the field cannot hold, as the store does", () => {
  // Round 5 rescore: quote-builder resent email "" on each edit, and every edit was refused. Mutation: drop the
  // dropUnsaveableBlanks call of writeOn -> red.
  const objects: Record<string, FieldSpec[]> = {
    customer: [{ key: "name", type: "text", required: true }, { key: "email", type: "email" }, { key: "note", type: "text" }],
  };
  it("saves an edit that resends a blank email, keeps the stored email, and still clears a blanked note", async () => {
    const door = makeDraftDoor("p:h", objects, { codeFirst: true });
    const made = await door.run("object:customer.create", { data: { name: "Acme", email: "a@x.test", note: "hi" } });
    const id = (made.data as { record: { id: string } }).record.id;
    const edit = await door.run("object:customer.update", { id, data: { name: "Acme Ltd", email: "", note: "" } });
    expect(edit.ok).toBe(true);
    const row = (await door.read({ action: "object:customer.list" })).find((r) => r.id === id);
    expect(row?.name).toBe("Acme Ltd");
    expect(row?.email).toBe("a@x.test");
    expect(row?.note ?? "").toBe("");
  });
});

