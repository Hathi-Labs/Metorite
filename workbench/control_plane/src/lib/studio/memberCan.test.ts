/**
 * SHARE-1f-2 fence (task 6600): a shared app draws what the member may do, from `package.can` of the gateway.
 *
 * One part for each block that writes, then the frame of a code screen, then the source fence. Each part has the
 * owner, a member with a write role, a member with no role, and the flag off (no `can`).
 *
 * Mutation 1: answer `who.owner` from `mayWrite`. Each "a member with the role" test turns red.
 * Mutation 2: drop `!f.closed` from `isInlineEditable`. "no cell edits and no paste fills a closed field" turns red.
 * Mutation 3: drop `locked` from the `checkForm` call of StudioForm. "the form leaves a closed field out" turns red.
 * Mutation 4: drop the closed test from `objectBoardBlock`. "a closed lane field gives no drag" turns red.
 * Mutation 5: read `ctx.owner` in the table case of `mapView`, or add a file with `!ctx.owner`. The source fence turns red.
 * Mutation 6: count the cards of a viewer in `door.changes`. "counts no card" turns red.
 * Mutation 7: answer `false` for each viewer in `readsFor`. "an empty sensitive field" turns red.
 */
import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  NO_CARD_REASON, NO_DELETE_REASON, PRESS_AGAIN_REASON, SCREEN_CALL_LIMITS, SECOND_WRITE_REASON, OLD_SCREEN_REASON, closedKeyReason, screenDispatcher,
} from "@/app/build/apps/lib/ccBridge";
import StudioForm from "@/components/studio/StudioForm";
import { rowSubject } from "@/components/studio/StudioTable";

import { displayValue, parseFields } from "./blocks";
import { bulkActionsFor } from "./bulkAction";
import type { StudioDataDoor } from "./dataDoor";
import { APP_UPDATE_SENTENCE, CORE_CLOSED_SENTENCE, NO_RECORDS_SENTENCE, NO_ROLE_SENTENCE } from "./doorWords";
import { newButtons, recordButtons } from "./dialogModel";
import { CORE_WRITES } from "./doorVet";
import { withheldWord } from "./fieldLevel";
import { blurProblem, checkForm, initialDrafts, leaveOut } from "./formModel";
import { createEditor } from "./inlineEdit";
import { type MemberCan, type Rights, ROLE_SENTENCE, asOpened, linesOf, mayAddLine, mayRead, mayRun, mayWrite, parseCan, readOnlyWords, wordsFor, writesAny } from "./memberCan";
import { fieldSpecs, previewControls, readableDetail, recordName } from "./packagePreview";
import { railFor, visibleRail } from "./railModel";
import { type DeclaredAction, NOT_DECLARED_SENTENCE, READ_ONLY_SENTENCE, type ObjectRow, getLivePackage, uploadRefusal } from "./realDoor";
import { isMemberReason } from "./screenMemberWords";
import { rowActionsFor, rowArgs } from "./rowAction";
import { EMPTY_BUFFER, addRow, sheetColumns } from "./sheetModel";
import { NO_NEW_LINES, pasteInto } from "./sheetPaste";
import { mapView } from "./viewBlocks";

const f = (key: string, type = "text", more: object = {}) => ({
  key, type, label: null, required: false, many: false, options: null, to: null, hot: false, ...more,
});
const JOB = {
  id: "o1", name: "job", label: "Job", rules: [{ kind: "hierarchy", field: "parent" }],
  fields: [
    f("title"), f("status", "select", { options: ["open", "done"] }), f("phone", "text", { sensitivity: "personal" }),
    f("salary", "number", { sensitivity: "restricted" }), f("cost", "number", { required: true }), f("parent", "relation", { to: "job" }),
    f("lines", "relation", { to: "line", lines: "job" }),
  ],
} as unknown as ObjectRow;
const LINE = { id: "o2", name: "line", label: "Line", rules: [], fields: [f("job", "relation", { to: "job" }), f("text"), f("price", "number")] } as unknown as ObjectRow;
const VERBS = ["list", "get", "tree", "create", "update", "delete"];
const ACTIONS: DeclaredAction[] = [
  ...["job", "line"].flatMap((o) => VERBS.map((v) => ({ id: `${o}_${v}`, uses: `object:${o}.${v}` }))),
  { id: "job_done", uses: "object:job.update", set: { status: "done" } },
  { id: "job_free", uses: "object:job.update", set: { cost: 0 } },
  { id: "job_pdf", uses: "object:job.render" }, { id: "post", uses: "logic:poster" },
];
/** The answer of the gateway for a member with a write role: `cost` and `price` are closed. */
const RAW = {
  job: { verbs: ["list", "get", "create", "update", "delete"], closed: ["cost"], unread: ["salary"] },
  line: { verbs: ["list", "get", "create", "update"], closed: ["price"], unread: [] },
};
const NO_ROLE = { job: { verbs: ["list", "get"], closed: [], unread: [] }, line: { verbs: [], closed: [], unread: ["job", "text", "price"] } };

/** The page of a member: the controls and the objects, as `page.tsx` and `AppFrame.tsx` build them. */
function page(raw: unknown, access: "owner" | "viewer" = "viewer") {
  const can = parseCan(raw);
  const controls = previewControls(access, ACTIONS, can);
  const { objects } = readableDetail({ access, objects: [JOB, LINE], ...(can ? { can } : {}) });
  return { ...controls, objects };
}
const role = (closed: string[]) => page({ ...RAW, job: { ...RAW.job, closed } });
const OWNER = page(undefined, "owner");
const OFF = page(undefined);
const WRITER = page(RAW);
const READER = page(NO_ROLE);
type Page = ReturnType<typeof page>;
const view = (block: string, more: object = {}) => ({ id: "v", block, object: "job", ...more }) as never;
const props = (p: Page, v: never) => (mapView(v, p) as unknown as { node: { props: { data: Record<string, unknown> } } }).node.props.data;

describe("package.can", () => {
  it("no key means the flag is off, and a bad answer gives no write", () => {
    expect(parseCan(undefined)).toBeUndefined();
    expect(parseCan("x")).toEqual({});
    expect(parseCan({ job: null })).toEqual({ job: { verbs: [], closed: [], unread: null, noNew: [] } });
    // A write with an unknown closed key can fail, so the entry gives the reads only.
    expect(parseCan({ job: { verbs: ["list", "update"] } })?.job.verbs).toEqual(["list"]);
    expect(mayWrite({ owner: false, can: parseCan(RAW) }, "constructor", "update")).toBe(false);
  });
  it("comes from the answer of a viewer only", async () => {
    const answer = (access: string) => (async () => new Response(JSON.stringify({
      package: { name: "A", access, can: RAW, manifest: { objects: [], actions: ACTIONS } }, objects: [] }))) as unknown as typeof fetch;
    const id = "11111111-1111-4111-8111-111111111111";
    expect((await getLivePackage(id, answer("viewer"))).can?.job.closed).toEqual(["cost"]);
    expect("can" in await getLivePackage(id, answer("owner"))).toBe(false);
  });
  it("the door of the page holds the reads and each write of the role, and no PDF or logic action", () => {
    expect(OWNER).toMatchObject({ owner: true, actions: ACTIONS });
    expect("can" in OWNER || "can" in OFF).toBe(false);
    const reads = ["job_list", "job_get", "job_tree", "line_list", "line_get", "line_tree"];
    expect(OFF.actions.map((a) => a.id)).toEqual(reads);
    expect(READER.actions.map((a) => a.id)).toEqual(reads);
    // `job_free` sets the closed `cost`, and `line_delete` is no verb of the role.
    expect(WRITER.actions.map((a) => a.id)).toEqual(["job_list", "job_get", "job_tree", "job_create", "job_update", "job_delete",
      "line_list", "line_get", "line_tree", "line_create", "line_update", "job_done"]);
    expect(mayRun(WRITER, { uses: "logic:poster" })).toBe(false);
    expect(mayRun(OWNER, { uses: "logic:poster" })).toBe(true);
  });
  it("the words: the owner sentence with the flag off, and the role sentences with `can`", () => {
    expect([OFF, READER, WRITER].map((who) => readOnlyWords(who))).toEqual([READ_ONLY_SENTENCE, NO_ROLE_SENTENCE, ROLE_SENTENCE]);
    // SHARE-3a-2b: no role changes a record of an app that reads outside records, so no sentence asks for a role.
    // Task 7406: another member can have the right, so the words speak of this member only. Mutation: give
    // `READ_ONLY_SENTENCE` for `core` -> "Only its owner can change it" -> red.
    const core = { owner: false, can: parseCan({ job: { verbs: ["list"], closed: [], unread: [], no_new: [], changed: null } }, true) };
    for (const said of [readOnlyWords(core), readOnlyWords(core, "job"), wordsFor(core, READ_ONLY_SENTENCE)]) expect(said).toBe(CORE_CLOSED_SENTENCE);
    expect(CORE_CLOSED_SENTENCE).toBe("You can read this app, but you cannot change its records, because it reads, or has read, records from outside the app.");
    expect(CORE_CLOSED_SENTENCE).not.toMatch(/owner|role|nobody/i);
    // With the roles off, the sentence of the door stays.
    expect([readOnlyWords(OFF), wordsFor(OFF, READ_ONLY_SENTENCE)]).toEqual([READ_ONLY_SENTENCE, READ_ONLY_SENTENCE]);
    expect(readOnlyWords({ ...core, can: { ...core.can, line: { ...core.can!.job, changed: "write" } } })).toBe("You can read this app. Ask its owner to update the app.");
    expect([OWNER, OFF, READER, WRITER].map(writesAny)).toEqual([true, false, false, true]);
  });
});

describe("each block that writes", () => {
  it("the New button", () => {
    const adds = (p: Page) => newButtons(["job", "line"], p.objects, p.actions, p.owner, p.can).map((b) => b.object);
    expect([OWNER, OFF, READER, WRITER].map(adds)).toEqual([["job", "line"], [], [], ["job", "line"]]);
    // The server drops `create` for a required closed field, so no button shows.
    const noCreate = page({ ...RAW, job: { ...RAW.job, verbs: ["list", "get", "update"] } });
    expect(adds(noCreate)).toEqual(["line"]);
    // The answer decides, also when the actions of the page hold the create.
    expect(newButtons(["job"], [JOB], ACTIONS, false, noCreate.can)).toEqual([]);
  });
  it("the record page: Edit and Delete", () => {
    const buttons = (p: Page, o: string) => recordButtons(o, p.actions, p.owner, p.can);
    expect(buttons(OWNER, "job")).toEqual({ edit: true, remove: true });
    expect(buttons(WRITER, "job")).toEqual({ edit: true, remove: true });
    expect(buttons(WRITER, "line")).toEqual({ edit: true, remove: false });
    for (const p of [OFF, READER]) expect(buttons(p, "job")).toEqual({ edit: false, remove: false });
    expect(recordButtons("line", ACTIONS, false, WRITER.can)).toEqual({ edit: true, remove: false });
  });
  it("the form of a page", () => {
    const form = view("form", { submit: "job_create" });
    expect(mapView(form, WRITER)).toMatchObject({ kind: "form", action: "job_create" });
    expect(mapView(view("form"), READER)).toEqual({ kind: "problem", reason: NO_ROLE_SENTENCE });
    expect(mapView(form, READER)).toEqual({ kind: "problem", reason: NO_ROLE_SENTENCE });
    expect(mapView(form, page({ ...RAW, job: NO_ROLE.job }))).toEqual({ kind: "problem", reason: ROLE_SENTENCE });
    // With the flag off, the words are those of before.
    expect(mapView(form, OFF)).toEqual({ kind: "problem", reason: NOT_DECLARED_SENTENCE });
    expect(mapView(view("form", { submit: "post", inputs: [{ key: "n", type: "text" }] }), WRITER)).toEqual({ kind: "problem", reason: ROLE_SENTENCE });
  });
  it("the inline edit of a table", () => {
    expect([OWNER, OFF, READER, WRITER].map((p) => props(p, view("table")).editable === true)).toEqual([true, false, false, true]);
  });
  it("the drag of a board, and a closed lane field gives no drag", () => {
    const update = (p: Page) => props(p, view("board")).update;
    expect([OWNER, OFF, READER, WRITER].map(update)).toEqual(["object:job.update", undefined, undefined, "object:job.update"]);
    expect(update(role(["status"]))).toBeUndefined();
  });
  it("the move of a tree, and a closed parent field gives no move", () => {
    const move = (p: Page) => (mapView(view("tree"), p) as { canMove: boolean }).canMove;
    expect([OWNER, OFF, READER, WRITER, role(["parent"])].map(move)).toEqual([true, false, false, true, false]);
  });
  it("the row actions and the bulk actions", () => {
    const row_actions = [
      { action: "job_delete", label: "Drop", args: { id: "row.id" } }, { action: "post", label: "Post", args: { job: "row.id" } },
      { action: "job_update", label: "Charge", args: { id: "row.id" }, fixed: { cost: 4 } },
    ] as never;
    const rows = (p: Page) => rowActionsFor({ row_actions }, p, ["title"]).map((a) => a.label);
    expect([OWNER, OFF, READER, WRITER].map(rows)).toEqual([["Drop", "Post", "Charge"], [], [], ["Drop"]]);
    const bulk = (p: Page) => bulkActionsFor(["job_done", "job_free", "job_delete"], p, "job").map((a) => a.action);
    expect([OWNER, OFF, READER, WRITER].map(bulk)).toEqual([["job_done", "job_free", "job_delete"], [], [], ["job_done", "job_delete"]]);
    // The answer decides, also when the actions of the page hold the write.
    expect(rowActionsFor({ row_actions }, { ...WRITER, actions: ACTIONS }, ["title"]).map((a) => a.label)).toEqual(["Drop"]);
    expect(bulkActionsFor(["job_free"], { ...WRITER, actions: ACTIONS }, "job")).toEqual([]);
  });
  it("a PDF stays for the owner", () => {
    const o = { ...JOB, fields: [...JOB.fields, f("pdf", "file")] } as unknown as ObjectRow;
    const pdf = (p: Page) => mapView(view("recordPdf", { fields: ["pdf"] }), { ...p, actions: ACTIONS, objects: [o] }) as { render: unknown };
    expect(pdf(OWNER).render).toBe("object:job.render");
    expect(pdf(WRITER).render).toBeNull();
  });
});

describe("a closed field leaves each write", () => {
  const specs = fieldSpecs(WRITER.objects[0]);
  const door = { scope: "t", read: vi.fn(async () => []), run: vi.fn(async () => ({ ok: true })) } as unknown as StudioDataDoor;
  it("the field keeps the mark on its way through a node, and the owner has none", () => {
    expect(parseFields(props(WRITER, view("table")).fields).filter((x) => x.closed).map((x) => x.key)).toEqual(["cost"]);
    expect(JSON.stringify([OWNER.objects, OFF.objects])).not.toContain("closed");
    expect(OFF.objects[0]).toBe(JOB);
  });
  it("no cell edits and no paste fills a closed field", async () => {
    const editor = createEditor(door, "object:job.update", specs);
    expect([editor.canEdit("title"), editor.canEdit("cost")]).toEqual([true, false]);
    await editor.commit("r1", "cost", "9", 1);
    expect(door.run).not.toHaveBeenCalled();
    const cols = sheetColumns(fieldSpecs(WRITER.objects[1]), "job", new Set(), true);
    expect(cols.map((c) => [c.field.key, c.editable])).toEqual([["text", true], ["price", false]]);
    const out = pasteInto(addRow(EMPTY_BUFFER), cols, "One", { uid: null, key: null });
    expect(out.ok && JSON.stringify(out.buf)).toContain("One");
    expect(pasteInto(addRow(EMPTY_BUFFER), cols, "One\t5", { uid: null, key: null }).ok).toBe(false);
  });
  it("the form leaves a closed field out: no control, no check, no key", () => {
    const html = renderToStaticMarkup(createElement(StudioForm, { fields: specs, door, action: "object:job.create" }));
    expect(html).toContain("Your role cannot change these fields: Cost.");
    expect(html).not.toMatch(/id="[^"]*-cost"/);
    const plain = renderToStaticMarkup(createElement(StudioForm, { fields: fieldSpecs(JOB), door, action: "object:job.create" }));
    expect(plain).toMatch(/id="[^"]*-cost"/);
    expect(plain).not.toContain("data-form-note");
    const locked = new Set(["cost"]);
    const drafts = { ...initialDrafts(specs), title: "Roof", cost: "9" };
    expect(checkForm(specs, drafts, undefined, { create: true, locked })).toEqual({ ok: true, value: { title: "Roof" } });
    expect(blurProblem(specs, { ...drafts, cost: "" }, "cost", undefined, { create: true, locked })).toBeNull();
    // Each check of the block passes the list.
    const src = readFileSync(resolve(__dirname, "../../components/studio/StudioForm.tsx"), "utf-8");
    const calls = src.slice(src.indexOf("export function StudioForm("), src.indexOf("export interface LogicFormViewProps")).match(/(checkForm|blurProblem)\(.*/g) ?? [];
    expect(calls).toHaveLength(4);
    for (const c of calls) expect(c).toMatch(/\(all, .*locked \}\)/);
  });
  it("an empty sensitive field reads as empty for a member who reads it, and as hidden for one who does not", () => {
    const of = (p: Page, key: string) => fieldSpecs(p.objects[0]).find((x) => x.key === key)!;
    expect(withheldWord(of(WRITER, "phone"), undefined)).toBeNull();
    expect(withheldWord(of(WRITER, "salary"), undefined)).toBe("Hidden");
    expect(withheldWord(of(OFF, "phone"), undefined)).toBe("Hidden");
    // A hidden field with no level reads as hidden too, and never as empty. Each other one has no word.
    const cost = page({ ...RAW, job: { ...RAW.job, unread: ["cost", "title"] } });
    expect(displayValue(of(cost, "cost"), undefined)).toBe("Hidden");
    expect(displayValue(parseFields(props(cost, view("table")).fields).find((x) => x.key === "cost")!, undefined)).toBe("Hidden");
    expect([of(WRITER, "cost"), of(OFF, "cost"), of(OWNER, "cost")].map((x) => displayValue(x, undefined))).toEqual(["", "", ""]);
    // A record with a hidden name reads as its object and the marks of its id, and one with a value reads its value.
    expect(recordName(fieldSpecs(cost.objects[0]), { id: "r-12345678" })).toBe("Job 12345678");
    expect(recordName(fieldSpecs(cost.objects[0]), { id: "r-12345678", title: "Roof" })).toBe("Roof");
    // A tree, a calendar and the subject of a row action name such a record the same way.
    const text = cost.objects[0].fields.find((x) => x.key === "title")!;
    expect(rowSubject(fieldSpecs(cost.objects[0]), { id: "r-12345678" })).toBe("Job 12345678");
    expect(rowSubject(fieldSpecs(cost.objects[0]), { id: "r-12345678", title: "Roof" })).toBe("Roof");
    // The next text field never names it: the hidden one is the name.
    expect(rowSubject([{ key: "title", type: "text", reads: false, record: "Job" }, { key: "note", type: "text" }], { id: "r-12345678", note: "x" })).toBe("Job 12345678");
    const treed = { ...cost.objects[0], fields: [text, f("up", "relation", { to: "job" }), f("day", "date")], rules: [{ kind: "hierarchy", name: "h", field: "up" }] } as unknown as ObjectRow;
    const drawn = { owner: false, can: cost.can, objects: [treed], actions: [{ id: "t", uses: "object:job.tree" }, { id: "l", uses: "object:job.list" }] };
    expect(mapView({ id: "t", block: "tree", object: "job" } as never, drawn as never)).toMatchObject({ labelField: "title", labelWithheld: { key: "title", record: "Job" } });
    expect(mapView({ id: "c", block: "calendar", object: "job", start: "day" } as never, drawn as never)).toMatchObject({ titleField: "title", titleWithheld: { key: "title", record: "Job" } });
    // A row action copies no hidden value: null would say that it is empty.
    const copy = rowActionsFor({ row_actions: [{ action: "job_update", label: "Copy", args: { id: "row.id", title: "row.cost" } }] } as never,
      { ...cost, can: { ...cost.can, job: { ...cost.can!.job, closed: [] } } }, ["title", "cost"], fieldSpecs(cost.objects[0]));
    expect(rowArgs(copy[0], { id: "r1" })).toEqual({ id: "r1" });
    // `closed` says nothing about a read, and an answer of an older gateway has no list.
    expect(withheldWord(of(role(["phone"]), "phone"), undefined)).toBeNull();
    expect(withheldWord(of(page({ job: { verbs: ["list"], closed: [] } }), "phone"), undefined)).toBe("Hidden");
  });
  it("a personal key goes out only when the member typed in it", () => {
    const stored = { id: "r1", title: "Roof" };
    const base = initialDrafts(specs, stored);
    const opts = { opened: stored, locked: new Set(["cost"]) };
    expect(checkForm(specs, { ...base, title: "Wall" }, stored, opts)).toEqual({ ok: true, value: { title: "Wall" } });
    expect(checkForm(specs, { ...base, phone: "1" }, stored, opts)).toMatchObject({ value: { phone: "1" } });
    // A later read shows the value. The form opened blank, so a save with no key press never clears it.
    const later = checkForm(specs, base, { ...stored, phone: "123" }, opts);
    expect(later.ok && "phone" in later.value).toBe(false);
  });
});

describe("a role that grows while a form is open", () => {
  // The verifier of round 2: the form opened with `vip` and `grade` closed, and the save erased both.
  const TEAM = { ...JOB, fields: [f("title"), f("vip", "checkbox"), f("grade", "number"), f("note")] } as unknown as ObjectRow;
  const of = (closed: string[]) => fieldSpecs(readableDetail({ access: "viewer" as const, objects: [TEAM],
    can: parseCan({ job: { verbs: ["update"], closed, unread: closed } }) }).objects[0]);
  it("a field that was closed or hidden at the open stays so, and the save holds no key of it", () => {
    const [then, now] = [of(["vip", "grade"]), of([])];
    const all = asOpened(now, then);
    expect(all.map((x) => [x.key, x.closed === true, x.reads])).toEqual([["title", false, true], ["vip", true, false], ["grade", true, false], ["note", false, true]]);
    expect(asOpened(now, now)).toBe(now);
    expect(asOpened(then, now)).toBe(then);
  });
  it("an edit form sends only what the member touched, also on a record that the page read before the role grew", () => {
    const now = of([]);
    const stale = { id: "r1", title: "Roof" };
    const drafts = initialDrafts(now, stale);
    expect(checkForm(now, { ...drafts, title: "Wall" }, stale, { opened: stale })).toEqual({ ok: true, value: { title: "Wall" } });
    expect(checkForm(now, { ...drafts, vip: true }, stale, { opened: stale })).toEqual({ ok: true, value: { vip: true } });
    // A new record has no stored value, so no field but a sensitive one waits for a touch. The same with a prefilled value.
    for (const initial of [undefined, { title: "Roof" }]) {
      expect(initialDrafts(now, initial, true)).toEqual(initialDrafts(fieldSpecs(TEAM), initial, true));
      expect(initialDrafts(now, initial, true).vip).toBe(false);
      expect([...leaveOut(now, { ...initialDrafts(now, initial, true), vip: "" }, initial, { create: true })]).toEqual([]);
    }
    // The owner sends the whole form, as before.
    const own = fieldSpecs(TEAM);
    expect(checkForm(own, { ...initialDrafts(own, stale), title: "Wall" }, stale, { opened: stale })).toEqual({ ok: true, value: { title: "Wall", vip: false } });
  });
});

describe("new lines", () => {
  const cols = sheetColumns(fieldSpecs(WRITER.objects[1]), "job", new Set(), true);
  const stored = { rows: [{ uid: "s:1", id: "1", base: { text: "a" }, edits: {} }], next: 1 };
  it("`no_new` takes the new line away, and a closed lines key does too", () => {
    const who = (more: object) => ({ owner: false, can: parseCan({ job: { ...RAW.job, ...more } }) });
    expect([who({}), who({ no_new: ["lines"] }), who({ closed: ["lines"] }), OWNER].map((w) => mayAddLine(w, "job", "lines"))).toEqual([true, false, false, true]);
  });
  it("a paste that makes a row says why, and one over the lines that are there runs", () => {
    const at = { uid: "s:1", key: "text" };
    expect(pasteInto(stored, cols, "b\nc", at, false)).toEqual({ ok: false, message: NO_NEW_LINES });
    expect(pasteInto(stored, cols, "b", { uid: null, key: null }, false)).toEqual({ ok: false, message: NO_NEW_LINES });
    expect(pasteInto(stored, cols, "b\n", at, false)).toMatchObject({ ok: true, rows: 1 });
    expect(pasteInto(stored, cols, "b\nc", at)).toMatchObject({ ok: true, rows: 2 });
  });
});

describe("the rail", () => {
  it("shows an object with access that the member reads, and hides one that no role reads", () => {
    const rail = railFor([{ id: "job" }, { id: "line" }]);
    const objects = new Map([["job", [{ role: "a" }]], ["line", [{ role: "a" }]]]);
    const shown = (p: Page) => visibleRail(rail, { owner: p.owner, objects, objectOf: (x) => x,
      ...(p.can ? { reads: (n: string) => mayRead(p, n, ["text"]) } : {}) }).flatMap((s) => s.rows.map((r) => r.page));
    expect([OWNER, OFF, READER, WRITER].map(shown)).toEqual([["job", "line"], [], ["job"], ["job", "line"]]);
  });
  it("an app that declares only a sum of an object still shows its page", () => {
    const can: MemberCan = { a: { verbs: [], closed: [], unread: ["x"], noNew: [] } };
    expect(mayRead({ owner: false, can }, "a", ["x", "y"])).toBe(true);
    expect(mayRead({ owner: false, can }, "a", ["x"])).toBe(false);
  });
});

describe("a code screen of a member with no app of their own", () => {
  const LEFT = { method: "door.changes", args: [] };
  const run = (action: string) => ({ method: "door.run", args: [action, { title: "a" }] });
  /** One frame of `who`. `live` is the activation of the page. */
  function frame(who: Rights, live: boolean, clickWrites = true, ask = vi.fn(async (..._a: unknown[]) => ({ ok: true }) as unknown)) {
    const gate = { live, stamp: () => undefined, take() { const was = this.live; this.live = false; return was; } };
    const upload = vi.fn(async () => { throw Object.assign(new Error("Your roles in this app cannot set `photo` of `job`."), { name: "DoorReadError", status: 422 }); });
    const pick = vi.fn(async () => new File(["x"], "a.png", { type: "image/png" }));
    const d = screenDispatcher({
      door: { scope: "t", read: vi.fn(), run: vi.fn(), upload } as unknown as StudioDataDoor, navigate: () => undefined, ask,
      clickWrites, clickGate: gate as never, rights: () => who, picker: { pick } as never, thumbnail: async () => null,
    });
    return { d, ask, pick, gate };
  }
  const pickFile = { method: "door.pickFile", args: [{ object: "job", field: "photo" }] };
  const why = async (p: Promise<unknown>) => p.then(() => "ran", (e: { code: string; reason?: string }) => e.reason ?? e.code);

  // BRAIN-8c. Mutation: use `viewer()` for a core write in `door.run` -> red.
  it("a CRM deal and a project task take the card, with a role that writes and with one that only reads", async () => {
    for (const page of [WRITER, READER]) {
      for (const action of CORE_WRITES) {
        const f = frame(page, true);
        expect(await why(f.d(run(action)))).toBe("ran");
        expect(f.ask).toHaveBeenCalledTimes(1);
        // The card, and never a click write.
        expect(f.ask.mock.calls[0][3]).toBeUndefined();
      }
    }
  });
  it("counts the cards of an app that declares a core write, and of no other app", async () => {
    const core = [...ACTIONS, { id: "move", uses: "crm.update_deal" }];
    const who = previewControls("viewer", core, parseCan(NO_ROLE));
    expect(who.actions.map((x) => x.id)).toContain("move");
    const left = async (w: Rights) => ((await frame(w, false).d(LEFT)) as { left: number }).left;
    expect(await left(who)).toBe(SCREEN_CALL_LIMITS.asks_per_mount);
    expect(await left(READER)).toBe(0);
  });

  it("a save with a live click runs, and one whose click ended says to press Save again, with no ask", async () => {
    const live = frame(WRITER, true);
    expect(await why(live.d(run("object:job.update")))).toBe("ran");
    expect(live.ask.mock.calls[0][3]).toBe(true);
    const ended = frame(WRITER, false);
    expect(await why(ended.d(run("object:job.update")))).toBe(PRESS_AGAIN_REASON);
    expect(PRESS_AGAIN_REASON).toContain("Press Save again");
    // A delete needs a card, and so does each write of an org with no click writes. No card opens for a viewer.
    expect(await why(ended.d(run("object:job.delete")))).toBe(NO_DELETE_REASON);
    expect(await why(frame(WRITER, true, false).d(run("object:job.update")))).toBe(NO_CARD_REASON);
    expect(await why(ended.d(run("object:line.delete")))).toBe(ROLE_SENTENCE);
    expect(await why(frame(READER, true).d(run("object:job.update")))).toBe(NO_ROLE_SENTENCE);
    expect(ended.ask).not.toHaveBeenCalled();
  });
  it("a refusal never says `you can read` to a member who reads nothing, and asks for an update when that helps (SHARE-1g-2)", async () => {
    const shut = (changed: string | null) => ({ verbs: [], closed: [], no_new: [], changed });
    const all = (job: string | null) => page({ job: { ...shut(job), unread: JOB.fields!.map((x) => x.key) }, line: { ...shut(null), unread: ["job", "text", "price"] } });
    for (const [who, words] of [[all(null), NO_RECORDS_SENTENCE], [all("read"), APP_UPDATE_SENTENCE],
      // This member writes lines, so only the object of the call tells that an update helps.
      [page({ ...RAW, job: { ...NO_ROLE.job, changed: "write" } }), APP_UPDATE_SENTENCE],
      // Another object changed, and this one did not.
      [page({ job: { ...NO_ROLE.job, changed: null }, line: { ...NO_ROLE.line, changed: "read" } }), NO_ROLE_SENTENCE]] as const) {
      expect(isMemberReason(words)).toBe(true);
      expect(await why(frame(who, true).d(run("object:job.update")))).toBe(words);
      expect(await why(frame(who, true).d(pickFile))).toBe(words);
    }
  });
  it("a second write of one press says what was saved, and a first one that failed says to press again", async () => {
    for (const [first, words] of [[{ ok: true }, SECOND_WRITE_REASON], [{ ok: false, message: "No." }, PRESS_AGAIN_REASON]] as const) {
      let end: (v: unknown) => void = () => undefined;
      const one = frame(WRITER, true, true, vi.fn(() => new Promise<unknown>((ok) => { end = ok; })));
      const [a, b] = [why(one.d(run("object:job.update"))), why(one.d(run("object:job.update")))];
      await Promise.resolve();
      end(first);
      expect([await a, await b, one.ask.mock.calls.length]).toEqual(["ran", words, 1]);
      // The first one ended a moment ago, and its press still counts.
      expect(await why(one.d(run("object:job.update")))).toBe(words);
    }
  });
  const save = (data: object, verb = "update") => ({ method: "door.run", args: [`object:job.${verb}`, verb === "update" ? { id: "r1", data } : { data }] });
  /** `salary` is closed and hidden, and `cost` is closed and readable. */
  const BLIND = role(["cost", "salary"]);
  it("refuses an update that names a hidden closed key, and the door decides each other closed key", async () => {
    const one = frame(BLIND, true);
    // `salary` is closed and hidden. `cost` is closed, and the member reads it: the door takes it when it is unchanged.
    expect(await why(one.d(save({ title: "a", salary: 1 })))).toBe(closedKeyReason("salary"));
    expect(await why(one.d(save({ title: "a", salary: null })))).toBe(closedKeyReason("salary"));
    expect(one.ask).not.toHaveBeenCalled();
    expect(await why(one.d(save({ title: "a", cost: 1200 })))).toBe("ran");
    expect(one.ask.mock.calls[0][1]).toEqual({ id: "r1", data: { title: "a", cost: 1200 } });
    // An undefined value never leaves the page, so it stops nothing.
    expect(await why(frame(BLIND, true).d(save({ title: "a", salary: undefined })))).toBe("ran");
    // A gateway with no `unread` list: each closed key counts as hidden.
    const old: Rights = { owner: false, can: parseCan({ job: { verbs: ["update"], closed: ["cost"] } }) };
    expect(await why(frame(old, true).d(save({ cost: 1200 })))).toBe(closedKeyReason("cost"));
    const pick = frame(role(["photo"]), true);
    expect([await why(pick.d(pickFile)), pick.pick.mock.calls.length]).toEqual([closedKeyReason("photo"), 0]);
    // The owner and the flag off send each key, as before.
    for (const p of [OWNER, OFF]) expect(await why(frame(p, false).d(save({ salary: 1 })))).toBe("ran");
  });
  it("a create takes a blank closed value, and refuses one with a value", async () => {
    for (const blank of [null, "", "  "]) expect(await why(frame(BLIND, true).d(save({ title: "a", salary: blank, cost: blank }, "create")))).toBe("ran");
    // An empty list of a closed key leaves the body, also in a bare row, and each other key stays.
    for (const args of [{ data: { title: "a", cost: [], tags: [] } }, { title: "a", cost: [], tags: [] }]) {
      const one = frame(BLIND, true);
      expect(await why(one.d({ method: "door.run", args: ["object:job.create", args] }))).toBe("ran");
      expect(one.ask.mock.calls[0][1]).toEqual({ data: { title: "a", tags: [] } });
    }
    for (const key of ["salary", "cost"]) expect(await why(frame(BLIND, true).d(save({ title: "a", [key]: 5 }, "create")))).toBe(closedKeyReason(key));
    expect(await why(frame(BLIND, true).d({ method: "door.run", args: ["object:job.create", { title: "a", cost: 5 }] }))).toBe(closedKeyReason("cost"));
  });
  it("a role that grows while the screen is open: an update sends no key that the screen could not show", async () => {
    const LINES = linesOf(WRITER.objects);
    expect(LINES).toEqual({ "job.lines": "line" });
    const RIGHTS = (closed: string[]): Rights => ({ owner: false, childOf: LINES, can: parseCan({
      job: { verbs: ["create", "update"], closed: [...closed, ...(closed.length ? ["title"] : [])], unread: closed },
      line: { verbs: [], closed: closed.length ? ["price"] : [], unread: closed.length ? ["price"] : [] } }) });
    const grown = (then = RIGHTS(["cost"])) => {
      const who = { now: then };
      const ask = vi.fn(async (..._a: unknown[]) => ({ ok: true }) as unknown);
      const d = screenDispatcher({ door: { scope: "t", read: async () => [] } as never, navigate: () => undefined, ask, clickWrites: true,
        clickGate: { take: () => true, stamp: () => undefined }, rights: () => who.now });
      return { d, ask, who };
    };
    const send = async (args: unknown[]) => { const g = grown(); g.who.now = RIGHTS([]); return why(g.d({ method: "door.run", args })); };
    const update = "object:job.update";
    expect(await send([update, { id: "r1", data: { note: "a", cost: null } }])).toBe(OLD_SCREEN_REASON);
    // A bare row, which the door wraps later. And the line of a save.
    expect(await send([update, { id: "r1", note: "a", cost: null }])).toBe(OLD_SCREEN_REASON);
    expect(await send([update, { id: "r1", data: { lines: [{ data: { price: 1 } }, { id: "l1", data: { price: null } }] } }])).toBe(OLD_SCREEN_REASON);
    expect(await send([update, { id: "r1", data: { note: "a", cost: undefined, lines: [{ id: undefined, data: { price: 2 } }] } }])).toBe("ran");
    // A new line and a new record have nothing to lose. `title` was closed and the member read it, so the screen shows it.
    expect(await send([update, { id: "r1", data: { title: "a", lines: [{ data: { price: 1 } }] } }])).toBe("ran");
    expect(await send(["object:job.create", { note: "a", cost: null }])).toBe("ran");
    expect(await send(["object:job.create", { data: { note: "a", cost: 4 } }])).toBe("ran");
    // The line of a role that did not grow.
    const same = grown();
    expect(await why(same.d({ method: "door.run", args: [update, { id: "r1", data: { lines: [{ id: "l1", data: { price: null } }] } }] }))).toBe(closedKeyReason("price"));
    // A role that shrinks and grows between two writes: the read of the screen in between counts.
    const g = grown(RIGHTS([]));
    g.who.now = RIGHTS(["cost"]);
    await g.d({ method: "door.read", args: [{ action: "job_list" }] });
    g.who.now = RIGHTS([]);
    expect(await why(g.d({ method: "door.run", args: [update, { id: "r1", cost: null }] }))).toBe(OLD_SCREEN_REASON);
    expect(g.ask).not.toHaveBeenCalled();
  });
  it("each reason is one that a screen shows", () => {
    for (const r of [PRESS_AGAIN_REASON, SECOND_WRITE_REASON, NO_CARD_REASON, NO_DELETE_REASON, NO_ROLE_SENTENCE, ROLE_SENTENCE, closedKeyReason("cost"), OLD_SCREEN_REASON]) {
      expect(isMemberReason(r), r).toBe(true);
    }
  });
  it("a `read_only` of the upload has the words of the member", async () => {
    const refused = Object.assign(new Error(READ_ONLY_SENTENCE), { name: "DoorReadError", status: 403 });
    const d = (who: Rights) => screenDispatcher({ door: { scope: "t", upload: async () => { throw refused; } } as never, navigate: () => undefined,
      ask: vi.fn(), rights: () => who, picker: { pick: async () => new File(["x"], "a.png") } as never, thumbnail: async () => null });
    expect(await why(d(WRITER)(pickFile))).toBe(ROLE_SENTENCE);
    expect(await why(d(OFF)(pickFile))).toBe(READ_ONLY_SENTENCE);
  });
  it("counts no card, and nothing at all for a member who writes nothing", async () => {
    const clicks = SCREEN_CALL_LIMITS.click_writes_per_mount;
    expect(await frame(WRITER, true).d(LEFT)).toEqual({ left: clicks, card: false });
    expect(await frame(WRITER, true, false).d(LEFT)).toEqual({ left: 0, card: false });
    expect(await frame(READER, true).d(LEFT)).toEqual({ left: 0, card: false });
    for (const p of [OWNER, OFF]) expect(await frame(p, true).d(LEFT)).toEqual({ left: clicks + SCREEN_CALL_LIMITS.asks_per_mount, card: false });
  });
  it("the owner and the flag off ask as before", async () => {
    for (const p of [OWNER, OFF]) {
      const one = frame(p, false);
      expect(await why(one.d(run("object:job.delete")))).toBe("ran");
      expect(one.ask.mock.calls[0].slice(0, 2)).toEqual(["object:job.delete", { title: "a" }]);
    }
  });
  it("a refusal of the server shows its words, with no backtick that hides them", async () => {
    expect(await why(frame(WRITER, true).d(pickFile))).toBe("Your roles in this app cannot set photo of job.");
    const none = frame(READER, true);
    expect(await why(none.d(pickFile))).toBe(NO_ROLE_SENTENCE);
    expect(none.pick).not.toHaveBeenCalled();
  });
  it("each refusal of an upload has plain words", () => {
    const words = (status: number, code: string, message?: string) => uploadRefusal(status, { detail: { code, message } });
    expect(words(403, "read_only")).toBe(READ_ONLY_SENTENCE);
    for (const [status, code] of [[422, "access_denied"], [422, "field_invalid"], [409, "app_changed"], [429, "storage_quota_exhausted"]] as const) {
      expect(words(status, code, "Plain words of the gateway.")).toBe("Plain words of the gateway.");
    }
  });
});

/**
 * THE fence: each line of the Studio that names the owner is transport, or it is in this list with its reason. A new
 * test of the owner turns this red, in each file and in each form (`x && owner`, `if (owner)`, `editable: owner`).
 * ⚠️ A limit: the scan reads these three folders. It does not see a helper in another folder that tests the owner and
 * gives the answer under another name. A review must find that.
 * A write asks `memberCan.ts`. Add a line here only when it decides no create, no update and no delete of a record.
 */
describe("no block reads the owner for a write", () => {
  const ROOT = resolve(__dirname, "../..");
  /**
   * Demo pages and their sample data. They write to a door in memory. `sampleRecordPdf.ts` and `blocks-preview` take the
   * member as an input of the demo, to show both states of a block. The others have a field or a column named `owner`.
   */
  const DEMO = new Set(["lib/studio/kitGalleryFixture.tsx", "lib/studio/sampleDoor.ts", "lib/studio/sampleRecordPdf.ts", "lib/studio/sampleRows.ts",
    "lib/studio/kit/renderCases.tsx", "app/studio/blocks-preview/page.tsx", "app/studio/page-preview/page.tsx"]);
  /** The prop on its way with `can`, and the types. */
  const TRANSPORT = [/controls\.owner, controls\.can\b/g, /\bowner: controls\.owner, can: controls\.can\b/g, /owner=\{(controls\.)?owner\} can=\{(controls\.)?can\}/g,
    /(?<=[({,]\s*)owner, can\b/g, /\bowner: boolean[;,)]/g, /"owner" \| "viewer"/g, /"owner" \| "can"/g];
  /** The code of a file: a string gives `""`, and a comment goes. One pass, so a `"image/*"` opens no comment. */
  const PARTS = /"(?:[^"\\\n]|\\.)*"|\/\*[\s\S]*?\*\/|(?<=^|\s)\/\/[^\n]*/gm;
  const RULE = "memberCan.ts is the rule itself";
  const DOOR = "the package read: it picks the version and the manifest, and writes nothing";
  const BAR = "the bar of the owner: install, share, connect and delete the app";
  const NEXT = "a sentence: what helps, and who can do it (task 7409)";
  const VIEWS = "a saved view: the server lets each member save one, and only the owner shares one";
  const PDF = "a PDF stays for the owner";
  /** `times` is the count of such lines in the file. Default: 1. */
  const ALLOWED: readonly [file: string, line: string, reason: string, times?: number][] = [
    ["components/studio/CodeScreenCell.tsx", 'author={access === "owner"}', "the author reads the fault of the code", 2],
    ["components/studio/DraftScreenChecker.tsx", 'const owner = detail.data?.access === "owner";', "it reads the draft files, and only the owner has a draft"],
    ["components/studio/DraftScreenChecker.tsx", "useCachedResource(owner ?", "it reads the draft files"],
    ["components/studio/DraftScreenChecker.tsx", "const polling = owner &&", "it reads the draft files"],
    ["components/studio/StudioRecordPdf.tsx", "owner: model.owner, render: model.render", PDF],
    ["components/studio/StudioSavedViews.tsx", "allLabel, state, owner, update", VIEWS],
    ["components/studio/StudioSavedViews.tsx", "droppedNote(active.dropped, !owner)", VIEWS],
    ["components/studio/StudioSavedViews.tsx", "isAdmin={owner}", VIEWS],
    ["components/studio/StudioSavedViews.tsx", "shared: owner && shared", VIEWS],
    ["lib/studio/bulkEdit.ts", "bulkActionsFor(ids, { actions, owner: true }, object)", "the builder checks the list, and no member runs it"],
    ["lib/studio/draftFrame.ts", 'draftName(manifest), "owner", manifest', "a draft has its owner only"],
    ["lib/studio/draftFrame.ts", "return { owner: true, actions:", "a draft has its owner only"],
    ["lib/studio/draftScreens.ts", '!pkg.failed && pkg.access === "owner"', "a draft has its owner only"],
    ["lib/studio/draftScreens.ts", 'if (pkg.access === "viewer") return { kind: "viewer" };', "a draft has its owner only"],
    ["lib/studio/fieldLevel.ts", 'if (access === "owner") return sensitive ? true : undefined;', "a read: the owner reads each field"],
    ["lib/studio/memberCan.ts", "return who.owner || !!entry(who, object)?.verbs", RULE],
    ["lib/studio/memberCan.ts", "who.owner || !entry(who, object)?.closed", RULE],
    ["lib/studio/memberCan.ts", "(who.owner || !entry(who, object)?.noNew", RULE],
    ["lib/studio/memberCan.ts", "if (who.owner) return true;", RULE],
    ["lib/studio/memberCan.ts", "who.owner || Object.keys(who.can ?? {})", RULE],
    ["lib/studio/memberCan.ts", "return who.owner || !!one &&", RULE],
    ["lib/studio/memberCan.ts", "const who: Rights = { owner: false, can };", RULE],
    ["lib/studio/appAccessModel.ts", "const who: { owner: false; can: MemberCan }", "a question about a role, to say in words what it reads. No person writes with it"],
    ["lib/studio/appAccessModel.ts", 'owner: ["This is you. You own the app', "the words for the reason `owner` of the server"],
    ["lib/studio/installConsent.ts", "const owner = isObject(found) ? text(found.owner) : null;", "the address of the owner of another app, on the install card"],
    ["lib/studio/installConsent.ts", "return name && owner ?", "the address of the owner of another app, on the install card"],
    ["lib/studio/packageDraft.ts", 'if (packageAccess(pkg) !== "owner") throw', "a draft has its owner only"],
    ["lib/studio/packageLibrary.ts", "owner: string;", "the address in the gallery"],
    ["lib/studio/packageLibrary.ts", "owner: p.owner_email,", "the address in the gallery"],
    ["lib/studio/packageLibrary.ts", '(owner ? "Ask Mira to add the list', NEXT],
    ["lib/studio/packagePreview.ts", '(owner ? "Ask Mira to add such a list', NEXT],
    ["lib/studio/packagePreview.ts", 'if (access === "owner") return { owner: true, actions:', "the controls: the owner has each declared action"],
    ["lib/studio/packagePreview.ts", "if (!can) return { owner: false, actions: held };", "the controls: the flag is off"],
    ["lib/studio/packagePreview.ts", "const who = { owner: false, can };", "the controls: `mayRun` filters the actions"],
    ["lib/studio/railModel.ts", "if (owner) return true;", "a read: the rail"],
    ["lib/studio/railModel.ts", "objectReadable(ctx.objects.get(name), ctx.owner)", "a read: the rail"],
    ["lib/studio/realDoor.ts", 'pkg.access === "owner" ? "owner" : "viewer"', DOOR],
    ["lib/studio/realDoor.ts", 'const can = access === "viewer" ? parseCan(pkg.can, pkg.core === true) : undefined;', DOOR],
    ["lib/studio/realDoor.ts", 'if (detail.access === "owner" && detail.liveVersion', DOOR],
    ["lib/studio/realDoor.ts", 'if (access === "owner" && pkg.live === true', DOOR],
    ["lib/studio/realDoor.ts", 'const hash = access === "owner"', DOOR],
    ["lib/studio/realDoor.ts", 'const version = access === "owner" ?', DOOR],
    ["lib/studio/realDoor.ts", 'const withDraft = access === "owner"', DOOR],
    ["lib/studio/realDoor.ts", 'return access === "owner" && pkg.manifest', DOOR],
    ["lib/studio/recordPdfModel.ts", "if (!input.owner) return", PDF],
    ["lib/studio/viewBlocks.ts", "if (!ctx.owner) return problem(READ_ONLY_SENTENCE);", "a logic form stays for the owner"],
    ["lib/studio/viewBlocks.ts", "boardNext(ctx.owner)", NEXT],
    ["lib/studio/viewBlocks.ts", "render: ctx.owner && verbs[render]", PDF],
    ["app/studio/components/AppsGallery.tsx", '{app.role === "own" ? "owner" : "editor"}', "a word in the gallery"],
    ["app/studio/components/AppsGallery.tsx", "Every Studio app of the org, with its owner.", "a sentence of the gallery"],
    ["app/studio/components/AppsGallery.tsx", "title={card.owner}", "the address in the gallery"],
    ["app/studio/package-preview/AppFrame.tsx", "{ owner: controls.owner, objects, objectOf,", "a read: the rail"],
    ["app/studio/package-preview/AppFrame.tsx", "const ownerBar = !parts.ownerBar ? null : controls.owner ? (", BAR],
    ["app/studio/package-preview/AppFrame.tsx", "{lifetimeBar && controls.owner && !SHARE_ON ? <InstallConsent", BAR],
    ["app/studio/package-preview/AppFrame.tsx", "state={state} owner={controls.owner} update={update}", VIEWS],
    ["app/studio/package-preview/page.tsx", 'found.access === "owner" ? { ...found, draft: true }', DOOR],
    ["app/studio/package-preview/page.tsx", 'previewControls(detail.data?.access ?? "owner"', "the controls, before the package read ends"],
    ["app/studio/package-preview/page.tsx", 'look && d.access === "owner" ? draftDoorFor', "a draft has its owner only"],
    ["app/studio/package-preview/page.tsx", "const ownerBar = controls.owner ? (", BAR],
    ["app/studio/package-preview/page.tsx", "above={controls.owner || RUN_AS_LINE", BAR],
    ["app/studio/package-preview/page.tsx", "{controls.owner ? <AppConnectCard", BAR, 3],
    ["app/studio/package-preview/page.tsx", "INSTALL_WORDS_ON || SHARE_ON ? null : controls.owner ? <InstallConsent", BAR, 2],
    ["app/studio/package-preview/page.tsx", '<EmptyState icon="PackageOpen" message={controls.owner', "the words of an app with no object"],
    ["app/studio/package-preview/page.tsx", "noListLine(object.label ?? object.name, controls.owner)", NEXT],
    ["app/studio/package-preview/page.tsx", "{noBoardReason(fields)} {boardNext(controls.owner)}", NEXT],
    ["app/studio/workflows/[id]/page.tsx", 'studioWriteOffered={studioRole === "owner"}', "a workflow node of the owner (SHARE-1e)"],
  ];
  /** The lines of `src` that test or use the owner. A comment, a sentence and the text between two tags are no code. */
  function ownerLines(src: string): string[] {
    let code = src.replace(/'(owner|viewer)'/g, '"$1"');
    for (const re of TRANSPORT) code = code.replace(re, "");
    code = code.replace(PARTS, (m) => (m === '"owner"' || m === '"viewer"' ? m : m[0] === '"' ? '""' : m.replace(/[^\n]/g, "")));
    const raw = src.split("\n");
    return code.split("\n").flatMap((line, i) => (
      /\b(owner|isOwner)\b|[!=]==?\s*["`]viewer["`]|["`]viewer["`]\s*[!=]==?/.test(line.replace(/>[A-Za-z][A-Za-z ,.']* [A-Za-z ,.']*</g, "><")) ? [raw[i].trim()] : []));
  }
  /** The lines of a file that have no reason, and the reasons with a wrong count of lines. */
  function judge(p: string, src: string): { open: string[]; left: string[] } {
    const mine = ALLOWED.filter(([file]) => file === p).map(([, text, , times]) => ({ text, left: times ?? 1 }));
    const open = ownerLines(src).filter((line) => {
      const at = mine.find((x) => x.left > 0 && line.includes(x.text));
      if (at) at.left -= 1;
      return !at;
    });
    return { open: open.map((line) => `${p}: ${line}`), left: mine.filter((x) => x.left > 0).map((x) => `${p}: ${x.text}`) };
  }
  const files = ["components/studio", "lib/studio", "app/studio"].flatMap((dir) => readdirSync(resolve(ROOT, dir), { recursive: true })
    .map((p) => `${dir}/${String(p).replace(/\\/g, "/")}`).filter((p) => /\.tsx?$/.test(p) && !/\.test\.tsx?$/.test(p) && !DEMO.has(p)));
  it("each line is transport or has a reason, and the list holds no old line", () => {
    const all = files.map((p) => judge(p, readFileSync(resolve(ROOT, p), "utf-8").replace(/\r\n/g, "\n")));
    expect(all.flatMap((x) => x.open)).toEqual([]);
    expect(all.flatMap((x) => x.left)).toEqual([]);
    expect(ALLOWED.filter(([file]) => !files.includes(file))).toEqual([]);
    expect(files.length).toBeGreaterThan(200);
  });
  it("the scan sees each form", () => {
    for (const line of ["if (!ctx.owner) return;", "const canWrite = updateDeclared && owner;", "if (owner) save();", "x = { editable: owner };",
      "editable={isOwner}", 'const may = access === "owner";', "edit={controls.owner}", "{controls.owner ? <Edit /> : null}", "f(a && owner, can)",
      'if (d.access !== "viewer") save();', "if (d.access === 'viewer') return;", "const may = access === 'owner';", 'const may = "viewer" === access;', "const may = n > 0 && owner && n < 9;", 'pick("image/*") || owner; /* all */',
      'const url = "https://x"; if (owner) save();', "if (d.access !== `viewer`) save();", "const may = `viewer` === access;", "const may = access === `owner`;"]) {
      expect(ownerLines(line), line).toEqual([line]);
    }
    for (const line of ["// the owner writes", 'const s = "Only its owner can change it.";', "mayWrite({ owner, can }, n)", "owner: boolean;", "<p>Tell the owner of the app.</p>"]) {
      expect(ownerLines(line), line).toEqual([]);
    }
  });
  it("a test of the viewer in the real tree block is open, with each quote", () => {
    const p = "components/studio/StudioTree.tsx";
    const at = "export default function StudioTree({ model, door }: { model: ViewTree; door: StudioDataDoor }) {\n";
    const src = readFileSync(resolve(ROOT, p), "utf-8").replace(/\r\n/g, "\n");
    expect(src.split(at)).toHaveLength(2);
    for (const q of ["`", '"', "'"]) {
      const line = `if (d.access === ${q}viewer${q}) return null;`;
      expect(judge(p, src.replace(at, `${at}  ${line}\n`)).open).toEqual([`${p}: ${line}`]);
    }
  });
  it("one reason covers one line, so a copy of an allowed line in the same file is open", () => {
    const line = "if (owner) return true;";
    expect(judge("lib/studio/railModel.ts", line).open).toEqual([]);
    expect(judge("lib/studio/railModel.ts", `${line}\n${line}`).open).toEqual([`lib/studio/railModel.ts: ${line}`]);
  });
  it("the page puts each write control behind `may`, and the frame gives `can` to each block", () => {
    const src = (p: string) => readFileSync(resolve(ROOT, p), "utf-8").replace(/\r\n/g, "\n");
    const at = src("app/studio/package-preview/page.tsx");
    for (const [verb, marker] of [["create", '<section aria-label="Form"'], ["update", '"Edit in form"'], ["delete", "<DeleteRecordButton door"],
      ["update", "Click a cell to edit it."], ["update", "Drag a card to another lane"]]) {
      const before = at.slice(0, at.indexOf(marker));
      expect(before.slice(before.lastIndexOf("? (") - 30), marker).toContain(`may.${verb} ? (`);
    }
    const frame = src("app/studio/package-preview/AppFrame.tsx");
    expect(frame.match(/can: controls\.can/g)).toHaveLength(2);
    expect(frame).toContain("controls.actions, controls.owner, controls.can),");
    expect(frame).toContain("owner={controls.owner} can={controls.can} tab=");
    expect(frame).toContain("rights={screenRights}");
    expect(frame).toContain("({ ...controls, childOf: linesOf(detail.objects), objects: detail.objects })");
    expect(frame).toContain("writesAny(controls) || said ? null");
    expect(src("components/studio/StudioRecord.tsx").match(/owner=\{owner\} can=\{can\}/g)).toHaveLength(3);
  });
});
