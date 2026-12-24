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
 * Mutation 5: read `ctx.owner` in the table case of `mapView`. The source fence turns red.
 * Mutation 6: count the cards of a viewer in `door.changes`. "counts no card" turns red.
 * Mutation 7: answer `false` for each viewer in `readsFor`. "an empty sensitive field" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { NO_CARD_REASON, PRESS_AGAIN_REASON, SCREEN_CALL_LIMITS, screenDispatcher } from "@/app/build/apps/lib/ccBridge";
import StudioForm from "@/components/studio/StudioForm";

import { parseFields } from "./blocks";
import { bulkActionsFor } from "./bulkAction";
import type { StudioDataDoor } from "./dataDoor";
import { newButtons, recordButtons } from "./dialogModel";
import { withheldWord } from "./fieldLevel";
import { blurProblem, checkForm, initialDrafts } from "./formModel";
import { createEditor } from "./inlineEdit";
import { type MemberCan, type Rights, ROLE_SENTENCE, mayRead, mayRun, mayWrite, parseCan, readOnlyWords, writesAny } from "./memberCan";
import { fieldSpecs, previewControls, readableDetail } from "./packagePreview";
import { railFor, visibleRail } from "./railModel";
import { type DeclaredAction, NOT_DECLARED_SENTENCE, READ_ONLY_SENTENCE, type ObjectRow, getLivePackage, uploadRefusal } from "./realDoor";
import { rowActionsFor } from "./rowAction";
import { EMPTY_BUFFER, addRow, sheetColumns } from "./sheetModel";
import { pasteInto } from "./sheetPaste";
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
    expect(parseCan({ job: null })).toEqual({ job: { verbs: [], closed: [], unread: null } });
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
  it("the words: the owner sentence with no write role, and the role sentence with one", () => {
    expect([OFF, READER, WRITER].map(readOnlyWords)).toEqual([READ_ONLY_SENTENCE, READ_ONLY_SENTENCE, ROLE_SENTENCE]);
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
    expect(mapView(view("form"), READER)).toEqual({ kind: "problem", reason: READ_ONLY_SENTENCE });
    expect(mapView(form, READER)).toEqual({ kind: "problem", reason: READ_ONLY_SENTENCE });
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
    expect(calls).toHaveLength(3);
    for (const c of calls) expect(c).toMatch(/\(all, .*locked \}\)/);
  });
  it("an empty sensitive field reads as empty for a member who reads it, and as hidden for one who does not", () => {
    const of = (p: Page, key: string) => fieldSpecs(p.objects[0]).find((x) => x.key === key)!;
    expect(withheldWord(of(WRITER, "phone"), undefined)).toBeNull();
    expect(withheldWord(of(WRITER, "salary"), undefined)).toBe("Hidden");
    expect(withheldWord(of(OFF, "phone"), undefined)).toBe("Hidden");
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

describe("the rail", () => {
  it("shows an object with access that the member reads, and hides one that no role reads", () => {
    const rail = railFor([{ id: "job" }, { id: "line" }]);
    const objects = new Map([["job", [{ role: "a" }]], ["line", [{ role: "a" }]]]);
    const shown = (p: Page) => visibleRail(rail, { owner: p.owner, objects, objectOf: (x) => x,
      ...(p.can ? { reads: (n: string) => mayRead(p, n, ["text"]) } : {}) }).flatMap((s) => s.rows.map((r) => r.page));
    expect([OWNER, OFF, READER, WRITER].map(shown)).toEqual([["job", "line"], [], ["job"], ["job", "line"]]);
  });
  it("an app that declares only a sum of an object still shows its page", () => {
    const can: MemberCan = { a: { verbs: [], closed: [], unread: ["x"] } };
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
  const why = async (p: Promise<unknown>) => p.then(() => "ran", (e: { code: string; reason?: string }) => e.reason ?? e.code);

  it("a save with a live click runs, and one whose click ended says to press Save again, with no ask", async () => {
    const live = frame(WRITER, true);
    expect(await why(live.d(run("object:job.update")))).toBe("ran");
    expect(live.ask.mock.calls[0][3]).toBe(true);
    const ended = frame(WRITER, false);
    expect(await why(ended.d(run("object:job.update")))).toBe(PRESS_AGAIN_REASON);
    expect(PRESS_AGAIN_REASON).toContain("Press Save again");
    // A delete needs a card, and so does each write of an org with no click writes. No card opens for a viewer.
    expect(await why(ended.d(run("object:job.delete")))).toBe(NO_CARD_REASON);
    expect(await why(frame(WRITER, true, false).d(run("object:job.update")))).toBe(NO_CARD_REASON);
    expect(await why(ended.d(run("object:line.delete")))).toBe(ROLE_SENTENCE);
    expect(await why(frame(READER, true).d(run("object:job.update")))).toBe(READ_ONLY_SENTENCE);
    expect(ended.ask).not.toHaveBeenCalled();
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
    const pickFile = { method: "door.pickFile", args: [{ object: "job", field: "photo" }] };
    expect(await why(frame(WRITER, true).d(pickFile))).toBe("Your roles in this app cannot set photo of job.");
    const none = frame(READER, true);
    expect(await why(none.d(pickFile))).toBe(READ_ONLY_SENTENCE);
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
 * THE fence: no block reads `owner` for a create, an update or a delete. Each line of a writing block that still
 * names the owner is in this list, with its reason. A new line turns this red.
 */
describe("no block reads the owner for a write", () => {
  const src = (p: string) => readFileSync(resolve(__dirname, p), "utf-8").replace(/\r\n/g, "\n");
  const code = (s: string) => s.split("\n").filter((l) => !/^\s*(\*|\/\/|\/\*)/.test(l));
  const lines = (p: string, re: RegExp) => code(src(p)).filter((l) => re.test(l)).map((l) => l.trim());
  it("the mapper reads it for a logic form and a PDF only", () => {
    const found = lines("viewBlocks.ts", /\.owner\b/);
    expect(found).toHaveLength(2);
    expect(found[0]).toBe("if (!ctx.owner) return problem(READ_ONLY_SENTENCE);");
    expect(found[1]).toContain("render: ctx.owner &&");
    const at = src("viewBlocks.ts").indexOf("if (!ctx.owner)");
    expect(src("viewBlocks.ts").slice(at - 200, at)).toContain("LOGIC_USES.test(submitUses)");
  });
  it.each(["rowAction.ts", "bulkAction.ts", "dialogModel.ts", "recordPageModel.ts", "sheetModel.ts", "boardModel.ts", "inlineEdit.ts"])(
    "%s has no test of the owner", (p) => {
      expect(lines(p, /(\.owner\b|!\s*owner\b|\bowner\s*(\?|&&|\|\|))/)).toEqual([]);
    });
  it.each(["StudioRecord.tsx", "StudioSheet.tsx", "StudioNewButton.tsx", "StudioTable.tsx", "StudioBoard.tsx"])(
    "%s has no test of the owner", (p) => {
      expect(lines(`../../components/studio/${p}`, /(\.owner\b|!\s*owner\b|\bowner\s*(\?|&&|\|\|))/)).toEqual([]);
    });
  it("the page puts each write control behind `may`, and the frame gives `can` to each block", () => {
    const at = src("../../app/studio/package-preview/page.tsx");
    for (const [verb, marker] of [["create", '<section aria-label="Form"'], ["update", '"Edit in form"'], ["delete", "<DeleteRecordButton door"],
      ["update", "Click a cell to edit it."], ["update", "Drag a card to another lane"]]) {
      const before = at.slice(0, at.indexOf(marker));
      expect(before.slice(before.lastIndexOf("? (") - 30), marker).toContain(`may.${verb} ? (`);
    }
    const frame = src("../../app/studio/package-preview/AppFrame.tsx");
    expect(frame.match(/can: controls\.can/g)).toHaveLength(2);
    expect(frame).toContain("controls.actions, controls.owner, controls.can),");
    expect(frame).toContain("owner={controls.owner} can={controls.can} tab=");
    expect(frame).toContain("rights={controls}");
    expect(src("../../components/studio/StudioRecord.tsx").match(/owner=\{owner\} can=\{can\}/g)).toHaveLength(3);
  });
});
