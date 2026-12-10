// The mock door of the outside kit (ONE-6, task 5278).
//
// Mutations, each turns a case red:
//   - return the stored rows, not copies -> "a change to a read row changes no sample".
//   - accept any action in `read` -> "reads only the grammar of the real door".
//   - share one store between two doors -> "each door keeps its own rows".
import { describe, expect, it } from "vitest";

import { PREVIEW_KEPT, SAMPLE_REFUSAL } from "../sampleRows";
import { AI_BUDGET_SENTENCE, AI_BUSY_SENTENCE, AI_CREDITS_SENTENCE, AI_REFUSED_SENTENCE, CORE_ARGS_SENTENCE, NOT_DECLARED_SENTENCE } from "../realDoor";
import { AI_ARGS_REASON, AI_MODEL_REASON, AI_PROMPT_MAX, FILE_ARGS_REASON, FILE_EMPTY_REASON, FILE_NAME_REASON, FILE_SIZE_REASON } from "@/app/build/apps/lib/ccBridge";
import { MOCK_FILE_ARGS, MOCK_FILE_EMPTY, MOCK_FILE_FIELD, MOCK_FILE_MAX, MOCK_FILE_NAME, MOCK_FILE_NO_UPDATE, MOCK_FILE_SIZE, MOCK_FILE_TYPE, mockFilesOf } from "./mockDoor";
import { MOCK_AI_ARGS, MOCK_AI_BUDGET, MOCK_AI_BUSY, MOCK_AI_CREDITS, MOCK_AI_MODEL, MOCK_AI_PREFIX, MOCK_AI_PROMPT_MAX, MOCK_AI_REFUSED } from "./mockDoor";
import { createMockDoor, installMockDoor, MOCK_CORE_ARGS, MOCK_CORE_FIELDS, MOCK_MAX_LINES, mockBadLines, mockLinesOverCap, mockNewRecordLines, MOCK_BATCH_MAX, MOCK_BATCH_OP_REASON, MOCK_NO_LINES, MOCK_NOT_DECLARED, MOCK_BATCH_REASON, MOCK_CURSOR_REASON, MOCK_KEPT, MOCK_PAGE_REASON, MOCK_RECORDS_PAGE, MOCK_REFUSAL, type MockRow } from "./mockDoor";

const VISITS: MockRow[] = [
  { id: "v1", title: "Install the press", status: "Planned" },
  { id: "v2", title: "Calibrate the line", status: "Closed" },
];

describe("the mock door", () => {
  it("lists and gets rows of an object", async () => {
    const door = createMockDoor({ visit: VISITS });
    expect(await door.read({ action: "object:visit.list" })).toEqual(VISITS);
    expect(await door.read({ action: "object:visit.get", args: { id: "v2" } })).toEqual([VISITS[1]]);
    expect(await door.read({ action: "object:customer.list" })).toEqual([]);
  });

  it("reads only the grammar of the real door", async () => {
    const door = createMockDoor({ visit: VISITS });
    for (const action of ["visit.list", "object:Visit.list", "object:visit.list;drop", "", "https://x.test"]) {
      expect(await door.read({ action })).toEqual([]);
    }
  });

  it("a change to a read row changes no sample", async () => {
    const door = createMockDoor({ visit: VISITS });
    const [row] = await door.read({ action: "object:visit.list" });
    row.title = "Changed";
    expect((await door.read({ action: "object:visit.list" }))[0].title).toBe("Install the press");
    expect(VISITS[0].title).toBe("Install the press");
  });

  it("creates, updates and deletes in memory, with the args of the real door", async () => {
    const door = createMockDoor({ visit: VISITS });
    expect(await door.run("object:visit.create", { data: { title: "New" } })).toEqual({ ok: true, message: MOCK_KEPT });
    expect(await door.run("object:visit.update", { id: "v1", data: { status: "Closed", title: null } })).toEqual({
      ok: true, message: MOCK_KEPT,
    });
    expect(await door.read({ action: "object:visit.get", args: { id: "v1" } })).toEqual([{ id: "v1", status: "Closed" }]);
    expect((await door.run("object:visit.delete", { id: "v2" })).ok).toBe(true);
    const rows = await door.read({ action: "object:visit.list" });
    expect(rows).toEqual([{ id: "v1", status: "Closed" }, { id: "s3", title: "New" }]);
  });

  it("takes a flat write as the real door does (STU-CF-R3), and refuses a gone record and an unknown action", async () => {
    const door = createMockDoor({ visit: VISITS });
    expect((await door.run("object:visit.create", { title: "Flat" })).ok).toBe(true);
    expect((await door.run("object:visit.update", { id: "v1", status: "Closed" })).ok).toBe(true);
    expect((await door.read({ action: "object:visit.get", args: { id: "v1" } }))[0]).toMatchObject({ status: "Closed" });
    expect(await door.run("object:visit.update", { id: "nope", data: {} })).toEqual({ ok: false, message: "That record is gone." });
    expect(await door.run("object:visit.delete", { id: "nope" })).toEqual({ ok: false, message: "That record is gone." });
    expect(await door.run("object:customer.create", { data: {} })).toEqual({ ok: false, message: MOCK_REFUSAL });
    expect(await door.run("fetch", {})).toEqual({ ok: false, message: MOCK_REFUSAL });
  });

  it("speaks the words of the sample door of the preview", () => {
    expect(MOCK_KEPT).toBe(PREVIEW_KEPT);
    expect(MOCK_REFUSAL).toBe(SAMPLE_REFUSAL);
  });

  it("each door keeps its own rows", async () => {
    const one = createMockDoor({ visit: VISITS });
    const two = createMockDoor({ visit: VISITS });
    expect((await one.run("object:visit.delete", { id: "v1" })).ok).toBe(true);
    expect(await two.read({ action: "object:visit.list" })).toHaveLength(2);
  });

  it("installs itself on window.cc", async () => {
    const target: { cc?: unknown } = {};
    const door = installMockDoor({ visit: VISITS }, target);
    const cc = target.cc as Record<string, unknown>;
    expect(cc.door).toBe(door);
    expect(Object.keys(cc).sort()).toEqual(["ai", "data", "door", "files", "me", "records"]);
  });

  it("answers the reads of the screen SDK from the rows (STU-CF-R3)", async () => {
    const target: { cc?: unknown } = {};
    installMockDoor({ visit: VISITS }, target, { records: { deals: [{ id: "d1", name: "Turbine" }] } });
    type Sdk = {
      me(): Promise<Record<string, unknown>>;
      data(o: string): { list(q?: object): Promise<{ rows: unknown[]; total: number; next: string | null }>; get(id: string): Promise<unknown> };
      records: Record<string, { list(): Promise<{ result: { rows: unknown[] } }>; get?(id: string): Promise<{ result: unknown }> }>;
    };
    const cc = target.cc as Sdk;
    expect(Object.keys(await cc.me()).sort()).toEqual(["email", "name", "org_name", "role"]);
    const first = await cc.data("visit").list({ limit: 1 });
    expect(first.rows).toHaveLength(1);
    expect(first.total).toBe(VISITS.length);
    // The cursor is opaque, as the real one: never the offset as text.
    expect(first.next).not.toBeNull();
    expect(first.next).not.toMatch(/^[0-9]+$/);
    const second = await cc.data("visit").list({ limit: 1, cursor: first.next });
    expect(second.rows[0]).not.toEqual(first.rows[0]);
    // A cursor that the mock did not make is refused, not read from the start.
    await expect(cc.data("visit").list({ limit: 1, cursor: "1" })).rejects.toThrow(MOCK_CURSOR_REASON);
    expect(await cc.data("visit").get("nope")).toBeNull();
    expect((await cc.records.deals.list()).result.rows).toEqual([{ id: "d1", name: "Turbine" }]);
    expect((await cc.records.deals.get!("d1")).result).toEqual({ id: "d1", name: "Turbine" });
    expect(cc.records.calendar.get).toBeUndefined();
  });

  it("pages a cc.records list in pages of at most 50 rows, with its total (STU-CF-R3)", async () => {
    const target: { cc?: unknown } = {};
    const deals = Array.from({ length: 120 }, (_, i) => ({ id: `d${i + 1}` }));
    installMockDoor({}, target, { records: { deals } });
    type Page = { result: { rows: { id: string }[]; total: number }; truncated: boolean };
    const list = (target.cc as { records: { deals: { list(a?: object): Promise<Page> } } }).records.deals.list;
    const first = await list();
    expect(first.result.rows).toHaveLength(MOCK_RECORDS_PAGE);
    expect(first.result.total).toBe(120);
    expect(first.truncated).toBe(false);
    // A page size of 100 is cut to 50, so page 2 holds rows 51 to 100.
    const second = await list({ page_size: 100, page: 2 });
    expect(second.result.rows.map((r) => r.id)).toEqual(deals.slice(50, 100).map((d) => d.id));
    expect(second.truncated).toBe(true);
    const seen = new Set<string>();
    for (const page of [1, 2, 3]) for (const r of (await list({ page_size: 100, page })).result.rows) seen.add(r.id);
    expect(seen.size).toBe(120);
    await expect(list({ page_size: "+100" })).rejects.toThrow(MOCK_PAGE_REASON);
  });

  it("imports only ./writeBody, which the kit ships beside it", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(new URL("./mockDoor.ts", import.meta.url), "utf-8");
    expect(src.match(/^import .*$/gm)).toEqual(['import { writeBody } from "./writeBody";']);
    const body = readFileSync(new URL("./writeBody.ts", import.meta.url), "utf-8");
    expect(body).not.toMatch(/^import /m);
    expect(src).not.toMatch(/\bfetch\(/);
  });
});

// STU-CF-R3 A2. The writes of `cc.data(o)` on the mock: the same cap of 50, all or none.
// Mutation: apply a batch on the live rows -> "a refused batch changes no row" turns red.
describe("the mock writes of the screen SDK (STU-CF-R3 A2)", () => {
  type Data = Record<string, (...a: unknown[]) => Promise<Record<string, unknown>>>;
  const setup = () => {
    const target: { cc?: unknown } = {};
    installMockDoor({ visit: VISITS }, target);
    const cc = target.cc as { data(o: string): Data };
    return cc.data("visit");
  };

  it("creates, updates and removes at once, with the id", async () => {
    const visit = setup();
    expect(await visit.create({ title: "New" })).toEqual({ ok: true, id: "s3", direct: true });
    expect(await visit.update("v1", { status: "Closed" })).toEqual({ ok: true, id: "v1", direct: true });
    expect(await visit.remove("v2")).toEqual({ ok: true, id: "v2", direct: true });
    const page = await visit.list() as { rows: MockRow[] };
    expect(page.rows).toEqual([{ id: "v1", title: "Install the press", status: "Closed" }, { id: "s3", title: "New" }]);
    await expect(visit.update("nope", {})).rejects.toMatchObject({ code: "door_refused", reason: "That record is gone." });
  });

  it("runs a batch all or none, and a refusal names its index", async () => {
    const visit = setup();
    const out = await visit.batch([{ op: "update", id: "v1", values: { status: "Done" } }, { op: "create", values: { title: "B" } }]);
    expect(out).toEqual({ ok: true, writes: [{ object: "visit", op: "update", id: "v1" }, { object: "visit", op: "create", id: "s3" }] });
    const before = await visit.list();
    await expect(visit.batch([{ op: "remove", id: "v1" }, { op: "update", id: "nope", values: {} }]))
      .rejects.toMatchObject({ code: "door_refused", index: 1 });
    expect(await visit.list()).toEqual(before);
  });

  it("a refused batch changes no row, and 51 writes are refused", async () => {
    const visit = setup();
    const many = Array.from({ length: MOCK_BATCH_MAX + 1 }, () => ({ op: "update", id: "v1", values: { status: "X" } }));
    await expect(visit.batch(many)).rejects.toMatchObject({ reason: MOCK_BATCH_REASON });
    await expect(visit.batch([{ op: "drop", id: "v1" }])).rejects.toMatchObject({ index: 0 });
    expect((await visit.get("v1"))?.status).toBe("Planned");
    expect(MOCK_BATCH_MAX).toBe(50);
    expect((await visit.batch(many.slice(1))).ok).toBe(true);
  });
});

// STU-CF-R3 A2 fix round. Mutations, each turns a case red:
//   - drop the shape check of an op -> "an op of the wrong shape is refused as the bridge refuses it".
//   - drop `manifestRefusal` -> "with a manifest, an undeclared verb and a lines field are refused".
describe("the mock writes follow the door (STU-CF-R3 A2 fix round)", () => {
  type Data = Record<string, (...a: unknown[]) => Promise<Record<string, unknown>>>;
  const MANIFEST = {
    objects: [{ name: "visit", fields: [{ key: "title" }, { key: "items", lines: { object: "item", via: "visit" } }] }],
    actions: [
      { id: "change", uses: "object:visit.update" },
      { id: "close", uses: "object:visit.create", set: { status: "Closed" } },
    ],
  };
  const setup = (manifest?: typeof MANIFEST) => {
    const target: { cc?: unknown } = {};
    installMockDoor({ visit: VISITS }, target, manifest ? { manifest } : {});
    return (target.cc as { data(o: string): Data }).data("visit");
  };

  it("an op of the wrong shape is refused as the bridge refuses it", async () => {
    const visit = setup();
    for (const bad of [{ op: "remove", id: "v1", values: {} }, { op: "create", id: "x", values: {} }, { op: "update", id: "v1", values: {}, org: "x" }, { op: "update", values: {} }]) {
      await expect(visit.batch([{ op: "update", id: "v1", values: { status: "X" } }, bad])).rejects.toMatchObject({ reason: MOCK_BATCH_OP_REASON, index: 1 });
    }
    await expect(visit.update("v1", ["x"] as unknown as Record<string, unknown>)).rejects.toMatchObject({ reason: MOCK_BATCH_OP_REASON });
    expect((await visit.get("v1"))?.status).toBe("Planned");
  });

  it("with a manifest, an undeclared verb and a lines field are refused", async () => {
    const visit = setup(MANIFEST);
    expect(MOCK_NOT_DECLARED).toBe(NOT_DECLARED_SENTENCE);
    // `close` is a set-action, so a create has no plain action.
    await expect(visit.create({ title: "New" })).rejects.toMatchObject({ code: "door_refused", reason: MOCK_NOT_DECLARED });
    await expect(visit.batch([{ op: "update", id: "v1", values: {} }, { op: "remove", id: "v2" }])).rejects.toMatchObject({ reason: MOCK_NOT_DECLARED, index: 1 });
    await expect(visit.update("v1", { items: [{ data: {} }] })).rejects.toMatchObject({ reason: MOCK_NO_LINES });
    expect(MOCK_NO_LINES).toContain("cc.door.run(");
    expect((await visit.update("v1", { title: "Ok" })).ok).toBe(true);
    // With no manifest, the mock runs each write.
    expect((await setup().create({ items: [] })).ok).toBe(true);
  });
});

// The A2 review, P3 (task 5549). Mutations, each turns a case red:
//   - read `set: null` as a set -> "a set of null is a plain action".
//   - refuse an empty lines list -> "an empty lines list makes no line and is dropped".
describe("the mock follows the lines and the set of the door (STU-CF-R3 A2 review)", () => {
  type Data = Record<string, (...a: unknown[]) => Promise<Record<string, unknown>>>;
  const MANIFEST = {
    objects: [{ name: "visit", fields: [{ key: "title" }, { key: "items", lines: { object: "item", via: "visit" } }] }],
    actions: [
      { id: "change", uses: "object:visit.update", set: null },
      { id: "add", uses: "object:visit.create" },
    ],
  };
  const setup = () => {
    const target: { cc?: unknown } = {};
    installMockDoor({ visit: VISITS }, target, { manifest: MANIFEST });
    return (target.cc as { data(o: string): Data }).data("visit");
  };

  it("a set of null is a plain action", async () => {
    expect((await setup().update("v1", { title: "Ok" })).ok).toBe(true);
  });

  it("an empty lines list makes no line and is dropped", async () => {
    const visit = setup();
    expect((await visit.update("v1", { title: "Kept", items: [] })).ok).toBe(true);
    const row = await visit.get("v1");
    expect(row).toMatchObject({ title: "Kept" });
    expect(row).not.toHaveProperty("items");
    const made = await visit.create({ title: "New", items: [] });
    expect(await visit.get(made.id)).toEqual({ id: made.id, title: "New" });
    const out = await visit.batch([{ op: "update", id: "v2", values: { items: [] } }]);
    expect(out.ok).toBe(true);
  });

  it("refuses a lines value as the door does, in its order", async () => {
    const visit = setup();
    await expect(visit.update("v1", { items: "x" })).rejects.toMatchObject({ reason: mockBadLines("items") });
    await expect(visit.update("v1", { items: [{ id: "l1" }] })).rejects.toMatchObject({ reason: mockBadLines("items") });
    await expect(visit.update("v1", { items: [{ data: {}, x: 1 }] })).rejects.toMatchObject({ reason: mockBadLines("items") });
    await expect(visit.create({ items: [{ id: "l1", data: {} }] })).rejects.toMatchObject({ reason: mockNewRecordLines("items") });
    const many = Array.from({ length: MOCK_MAX_LINES + 1 }, () => ({ data: {} }));
    await expect(visit.update("v1", { items: many })).rejects.toMatchObject({ reason: mockLinesOverCap(MOCK_MAX_LINES + 1) });
    await expect(visit.update("v1", { items: [{ data: {} }] })).rejects.toMatchObject({ reason: MOCK_NO_LINES });
    expect(MOCK_MAX_LINES).toBe(49);
    expect((await visit.get("v1"))?.title).toBe("Install the press");
  });
});

// STU-CF-R3 B2 (task 5549). Mutations, each turns a case red:
//   - take any key -> "a core write takes only the fields of its list".
//   - give the calendar a create -> "the core writes are the writes of B2".
describe("the mock core writes (STU-CF-R3 B2)", () => {
  type Rec = Record<string, ((...a: unknown[]) => Promise<Record<string, unknown>>) | undefined>;
  const DEALS = [{ id: "d1", name: "Turbine", next_step: "Visit" }];
  const setup = (manifest?: object) => {
    const target: { cc?: unknown } = {};
    const records = { deals: DEALS, tasks: [{ id: "t1", title: "Ring" }], calendar: [] };
    installMockDoor({}, target, { records, ...(manifest ? { manifest } : {}) });
    return (target.cc as { records: Record<string, Rec> }).records;
  };

  it("updates a deal and creates a task at once, and a later read shows it", async () => {
    const records = setup();
    // A null changes nothing: the door drops it.
    const out = await records.deals.update!("d1", { next_step: "Call", name: null });
    expect(out).toEqual({ ok: true, id: "d1", record: { id: "d1", name: "Turbine", next_step: "Call" } });
    expect((await records.deals.get!("d1")).result).toEqual({ id: "d1", name: "Turbine", next_step: "Call" });
    const made = await records.tasks.create!({ project_id: "p1", title: "Send the quote" });
    expect(made.ok).toBe(true);
    expect(((await records.tasks.list!()).result as { rows: unknown[] }).rows).toHaveLength(2);
    // The sample rows do not change.
    expect(DEALS[0].next_step).toBe("Visit");
    await expect(records.deals.update!("nope", {})).rejects.toMatchObject({ code: "door_refused" });
  });

  it("the core writes are the writes of B2", () => {
    const records = setup();
    expect(Object.keys(records.deals).sort()).toEqual(["get", "list", "update"]);
    expect(Object.keys(records.tasks).sort()).toEqual(["create", "get", "list", "update"]);
    expect(Object.keys(records.calendar)).toEqual(["list"]);
  });

  it("a core write takes only the fields of its list", async () => {
    expect(MOCK_CORE_ARGS).toBe(CORE_ARGS_SENTENCE);
    const records = setup();
    for (const key of ["organization_id", "owner_email", "owner", "created_by", "assignees", "check_text", "company_id", "custom", "Organization_ID"]) {
      await expect(records.deals.update!("d1", { [key]: "x" })).rejects.toMatchObject({ code: "door_refused", reason: MOCK_CORE_ARGS });
      await expect(records.tasks.create!({ project_id: "p1", title: "x", [key]: "x" })).rejects.toMatchObject({ reason: MOCK_CORE_ARGS });
    }
    // A task create names its project.
    await expect(records.tasks.create!({ title: "x" })).rejects.toMatchObject({ reason: MOCK_CORE_ARGS });
    expect(MOCK_CORE_FIELDS["tasks.create"]).toContain("project_id");
    expect(MOCK_CORE_FIELDS["tasks.update"]).not.toContain("project_id");
  });

  it("with a manifest, an undeclared core write is refused", async () => {
    const records = setup({ actions: [{ id: "deal_edit", uses: "core:crm.deals.update", set: null }] });
    expect((await records.deals.update!("d1", { next_step: "Call" })).ok).toBe(true);
    await expect(records.tasks.create!({ project_id: "p1", title: "x" })).rejects.toMatchObject({ reason: MOCK_NOT_DECLARED });
  });
});

// STU-CF-R3 C. Mutation: let the mock take a `model` key -> "refuses a model, a tier and a bad shape" turns red.
describe("the mock AI (STU-CF-R3 C)", () => {
  type Ai = { complete: (...a: unknown[]) => Promise<{ text: string; usage: { tokens_in: number; tokens_out: number } }> };
  const install = (opts: Parameters<typeof installMockDoor>[2] = {}) => {
    const target: { cc?: unknown } = {};
    installMockDoor({ visit: VISITS }, target, opts);
    return (target.cc as { ai: Ai }).ai;
  };

  it("answers a fixed sample text, the same for the same prompt, with no network", async () => {
    const ai = install();
    const one = await ai.complete({ prompt: "Sum up the visits", data: VISITS });
    expect(one.text).toBe(`${MOCK_AI_PREFIX}Sum up the visits`);
    expect(await ai.complete({ prompt: "Sum up the visits", data: VISITS })).toEqual(one);
    expect(one.usage.tokens_in).toBeGreaterThan(0);
    expect(one.usage.tokens_out).toBe(Math.ceil(one.text.length / 4));
  });

  it("refuses a model, a tier and a bad shape as the bridge does", async () => {
    const ai = install();
    await expect(ai.complete({ prompt: "x", model: "gpt-4o" })).rejects.toMatchObject({ code: "door_refused", reason: MOCK_AI_MODEL });
    await expect(ai.complete({ prompt: "x", tier: "tier-powerful" })).rejects.toMatchObject({ reason: MOCK_AI_MODEL });
    for (const args of [[], ["x"], [{}], [{ prompt: " " }], [{ prompt: "x".repeat(MOCK_AI_PROMPT_MAX + 1) }],
      [{ prompt: "x", tools: [] }], [{ prompt: "x", max_tokens: 0 }], [{ prompt: "x" }, {}]]) {
      await expect(ai.complete(...args)).rejects.toMatchObject({ reason: MOCK_AI_ARGS });
    }
  });

  it("gives the credits, the cap and the AI refusals on request", async () => {
    await expect(install({ ai: "credits" }).complete({ prompt: "x" })).rejects.toMatchObject({ reason: MOCK_AI_CREDITS });
    await expect(install({ ai: "budget" }).complete({ prompt: "x" })).rejects.toMatchObject({ reason: MOCK_AI_BUDGET });
    await expect(install({ ai: "busy" }).complete({ prompt: "x" })).rejects.toMatchObject({ reason: MOCK_AI_BUSY });
    await expect(install({ ai: "refused" }).complete({ prompt: "x" })).rejects.toMatchObject({ reason: MOCK_AI_REFUSED });
  });

  it("says the sentences of the bridge and the real door", () => {
    expect(MOCK_AI_MODEL).toBe(AI_MODEL_REASON);
    expect(MOCK_AI_ARGS).toBe(AI_ARGS_REASON);
    expect(MOCK_AI_PROMPT_MAX).toBe(AI_PROMPT_MAX);
    expect(MOCK_AI_CREDITS).toBe(AI_CREDITS_SENTENCE);
    expect(MOCK_AI_BUDGET).toBe(AI_BUDGET_SENTENCE);
    expect(MOCK_AI_BUSY).toBe(AI_BUSY_SENTENCE);
    expect(MOCK_AI_REFUSED).toBe(AI_REFUSED_SENTENCE);
  });
});

// STU-CF-R3 D. Mutation: drop `mockSniff` -> "an exe named png is refused by its first bytes" turns red.
describe("the mock files (STU-CF-R3 D)", () => {
  type Files = { upload: (...a: unknown[]) => Promise<{ ok: boolean; file: { id: string; name: string; mime: string; size_bytes: number } }> };
  const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1]);
  const PDF = new TextEncoder().encode("%PDF-1.7 x");
  const EXE = new Uint8Array([0x4d, 0x5a, 0x90, 0, 3]);
  const install = (opts: Parameters<typeof installMockDoor>[2] = {}) => {
    const target: { cc?: unknown } = {};
    const door = installMockDoor({ visit: VISITS }, target, opts);
    const cc = target.cc as { files: Files; data(o: string): { get(id: string): Promise<MockRow | null> } };
    return { door, files: cc.files, visit: cc.data("visit") };
  };

  it("keeps the meta of a file, sets the field, and a second file replaces the first", async () => {
    const { door, files, visit } = install();
    const one = await files.upload("visit", "v1", "photo", { name: "a.png", bytes: PNG.buffer });
    expect(one).toEqual({ ok: true, file: { id: "f1", name: "a.png", mime: "image/png", size_bytes: PNG.length } });
    expect((await visit.get("v1"))?.photo).toEqual({ id: "f1" });
    const two = await files.upload("visit", "v1", "photo", new Blob([PDF]));
    expect(two.file).toEqual({ id: "f2", name: "file", mime: "application/pdf", size_bytes: PDF.length });
    expect(mockFilesOf(door).map((f) => [f.id, f.record, f.field])).toEqual([["f2", "v1", "photo"]]);
    expect(Object.keys(mockFilesOf(door)[0]).sort()).toEqual(["field", "id", "mime", "name", "object", "record", "size_bytes"]);
  });

  it("an exe named png is refused by its first bytes, and the record keeps its field", async () => {
    const { door, files, visit } = install();
    await expect(files.upload("visit", "v1", "photo", { name: "photo.png", bytes: EXE.buffer }))
      .rejects.toMatchObject({ code: "door_refused", reason: MOCK_FILE_TYPE });
    expect((await visit.get("v1"))?.photo).toBeUndefined();
    expect(mockFilesOf(door)).toEqual([]);
  });

  it("refuses an empty file, a bad name, a large file, a bad shape and a gone record", async () => {
    const { files } = install();
    await expect(files.upload("visit", "v1", "photo", { name: "a.png", bytes: new ArrayBuffer(0) })).rejects.toMatchObject({ reason: MOCK_FILE_EMPTY });
    await expect(files.upload("visit", "v1", "photo", { name: "a/b.png", bytes: PNG.buffer })).rejects.toMatchObject({ reason: MOCK_FILE_NAME });
    await expect(files.upload("visit", "v1", "photo", { name: "x".repeat(256), bytes: PNG.buffer })).rejects.toMatchObject({ reason: MOCK_FILE_NAME });
    await expect(files.upload("visit", "v1", "photo", { name: "a.png", bytes: new ArrayBuffer(MOCK_FILE_MAX + 1) })).rejects.toMatchObject({ reason: MOCK_FILE_SIZE });
    await expect(files.upload("visit", "v1", "photo", "a.png")).rejects.toMatchObject({ reason: MOCK_FILE_ARGS });
    await expect(files.upload("visit", "v1", "photo")).rejects.toMatchObject({ reason: MOCK_FILE_ARGS });
    await expect(files.upload("visit", "nope", "photo", { name: "a.png", bytes: PNG.buffer })).rejects.toMatchObject({ reason: "That record is gone." });
  });

  it("with a manifest, a field that is not one file field and an undeclared update are refused", async () => {
    const manifest = {
      objects: [{ name: "visit", fields: [{ key: "photo", type: "file" }, { key: "title", type: "text" }, { key: "docs", type: "file", many: true }] }],
      actions: [{ id: "edit_visit", uses: "object:visit.update" }],
    };
    const { files } = install({ manifest });
    expect((await files.upload("visit", "v1", "photo", { name: "a.png", bytes: PNG.buffer })).ok).toBe(true);
    for (const field of ["title", "docs", "nope"]) {
      await expect(files.upload("visit", "v1", field, { name: "a.png", bytes: PNG.buffer })).rejects.toMatchObject({ reason: MOCK_FILE_FIELD });
    }
    const bare = install({ manifest: { ...manifest, actions: [{ id: "x", uses: "object:visit.update", set: { status: "Done" } }] } });
    await expect(bare.files.upload("visit", "v1", "photo", { name: "a.png", bytes: PNG.buffer })).rejects.toMatchObject({ reason: MOCK_FILE_NO_UPDATE });
  });

  it("says the sentences of the bridge", () => {
    expect(MOCK_FILE_ARGS).toBe(FILE_ARGS_REASON);
    expect(MOCK_FILE_NAME).toBe(FILE_NAME_REASON);
    expect(MOCK_FILE_SIZE).toBe(FILE_SIZE_REASON);
    expect(MOCK_FILE_EMPTY).toBe(FILE_EMPTY_REASON);
  });
});
