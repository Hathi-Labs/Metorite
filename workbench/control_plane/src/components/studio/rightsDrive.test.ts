/**
 * SHARE-1f-2 round 2 (task 6600): the sheet, the comment box and the open form, driven through their handlers for the
 * owner, a writer, a member with no role and the flag off. There is no DOM here. So the hooks of React are a small list
 * of slots, and a render calls the real component and gives its elements.
 *
 * Mutation A: `const canWrite = updateDeclared && owner` in StudioSheet. "a writer" of the sheet turns red.
 * Mutation B: drop `maySet` of the lines key there. "a closed lines key" turns red.
 * Mutation C: give `found` with no gate in StudioRecord. "the comment box" turns red.
 * Mutation D: `const all = now` in StudioForm. "a role that grows" turns red.
 */
import type { ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";

const hooks = vi.hoisted(() => ({ slots: [] as unknown[], at: 0, rows: undefined as unknown }));
vi.mock("react", async (real) => {
  const React = await real<typeof import("react")>();
  const slot = (make: () => unknown) => {
    const i = hooks.at++;
    if (!(i in hooks.slots)) hooks.slots[i] = make();
    return i;
  };
  return {
    ...React,
    useState: (init: unknown) => {
      const i = slot(() => (typeof init === "function" ? init() : init));
      return [hooks.slots[i], (v: unknown) => { hooks.slots[i] = typeof v === "function" ? v(hooks.slots[i]) : v; }];
    },
    useRef: (init: unknown) => hooks.slots[slot(() => ({ current: init }))],
    useMemo: (make: () => unknown) => make(),
    useCallback: (fn: unknown) => fn,
    useEffect: () => undefined,
    useId: () => "x",
  };
});
vi.mock("@/lib/useCachedResource", () => ({ useCachedResource: () => ({ data: hooks.rows, error: null, loading: false, refreshing: false, refresh: () => undefined }) }));
vi.mock("@/lib/studio/useLeaveGuard", () => ({ useLeaveGuard: () => undefined }));
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: () => undefined }) }));

import StudioActivity from "@/components/studio/StudioActivity";
import { FormView, StudioForm } from "@/components/studio/StudioForm";
import StudioRecord from "@/components/studio/StudioRecord";
import StudioSheet from "@/components/studio/StudioSheet";
import { type Rights, parseCan } from "@/lib/studio/memberCan";
import { fieldSpecs, readableDetail } from "@/lib/studio/packagePreview";
import type { ObjectRow } from "@/lib/studio/realDoor";
import { NO_NEW_LINES } from "@/lib/studio/sheetPaste";

type El = ReactElement<Record<string, unknown>>;
/** Render twice, because a set in the first render changes the second one. */
function render<P>(part: (props: P) => unknown, props: P): El {
  hooks.at = 0;
  part(props);
  hooks.at = 0;
  return part(props) as El;
}
const start = () => { hooks.slots = []; hooks.rows = undefined; };
/** Each element under `node`, in order. No child component is drawn. */
function all(node: unknown): El[] {
  if (Array.isArray(node)) return node.flatMap(all);
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  return [node as El, ...all((node as El).props.children)];
}
const words = (node: unknown): string => {
  if (Array.isArray(node)) return node.map(words).join("");
  if (node && typeof node === "object" && "props" in node) return words((node as El).props.children);
  return typeof node === "string" || typeof node === "number" ? String(node) : "";
};

const f = (key: string, type = "text", more: object = {}) => ({ key, type, label: null, required: false, many: false, options: null, to: null, hot: false, ...more });
const JOB = { id: "o1", name: "job", label: "Job", rules: [], fields: [f("title"), f("lines", "relation", { to: "line", lines: "job" })] } as unknown as ObjectRow;
const LINE = { id: "o2", name: "line", label: "Line", rules: [], fields: [f("job", "relation", { to: "job" }), f("text"), f("price", "number")] } as unknown as ObjectRow;
const NOTE = { id: "o3", name: "note", label: "Note", rules: [], notes_of: "job", fields: [
  f("on", "relation", { to: "job" }), f("body", "richText"), f("by", "person", { fill: "author" }), f("at", "datetime", { fill: "created" })] } as unknown as ObjectRow;
const ACTIONS = ["job", "line", "note"].flatMap((o) => ["list", "get", "create", "update", "delete"].map((v) => ({ id: `${o}_${v}`, uses: `object:${o}.${v}` })));
const RAW = {
  job: { verbs: ["list", "get", "update"], closed: [] as string[], unread: [], no_new: [] as string[] },
  line: { verbs: ["list"], closed: ["price"], unread: [], no_new: [] },
  note: { verbs: ["list", "create"], closed: [] as string[], unread: [], no_new: [] },
};
const READS = { verbs: ["list", "get"], closed: [], unread: [], no_new: [] };
const OWNER: Rights = { owner: true };
const OFF: Rights = { owner: false };
const NO_ROLE: Rights = { owner: false, can: parseCan({ job: READS, line: READS, note: READS }) };
const writer = (job: object = {}, note: object = {}): Rights => ({ owner: false, can: parseCan({ ...RAW, job: { ...RAW.job, ...job }, note: { ...RAW.note, ...note } }) });
const objectsOf = (who: Rights) => readableDetail({ access: who.owner ? "owner" : "viewer", objects: [JOB, LINE, NOTE], ...(who.can ? { can: who.can } : {}) }).objects;

describe("the sheet of lines", () => {
  /** The sheet of `who` on one stored line, its words, its buttons, and a paste into the first cell. */
  function sheet(who: Rights) {
    start();
    hooks.rows = [{ id: "l1", text: "Old", price: 5 }];
    const run = vi.fn(async (..._a: unknown[]) => ({ ok: true }));
    const [parent, child] = objectsOf(who);
    const props = { parent, child, lines: { key: "lines", label: "Lines", child: "line", back: "job" } as never, recordId: "r1",
      door: { scope: "t", run, read: vi.fn() } as never, actions: ACTIONS, ...who };
    const draw = () => render(StudioSheet, props);
    const grid = () => all(draw()).find((e) => "edit" in e.props)!.props.edit as { can: (i: number) => boolean; open: (uid: string, i: number) => void } | undefined;
    const paste = (text: string) => (draw().props.onPaste as (e: unknown) => void)({ clipboardData: { getData: () => text }, target: null, preventDefault: () => undefined });
    const button = (label: string) => all(draw()).find((e) => typeof e.props.onClick === "function" && words(e).trim() === label);
    return { draw, grid, paste, button, run, text: () => words(draw()) };
  }
  it("the owner and a writer edit the cells, add a row, paste and save", async () => {
    for (const who of [OWNER, writer()]) {
      const s = sheet(who);
      expect(s.button("Add row")).toBeTruthy();
      expect(s.button("Save")).toBeTruthy();
      // The price is closed for the writer only.
      expect([0, 1].map((i) => s.grid()!.can(i))).toEqual([true, who.owner]);
      s.grid()!.open("s:l1", 0);
      s.paste("New\nMore");
      expect(s.text()).toContain("Pasted 2 rows");
      (s.button("Save")!.props.onClick as () => void)();
      await Promise.resolve();
      expect(s.run.mock.calls[0]).toEqual(["object:job.update", { id: "r1", data: { lines: [{ id: "l1", data: { text: "New" } }, { data: { text: "More" } }] } }]);
    }
  });
  it.each([
    ["no role", NO_ROLE, "Ask the owner of the app for a role"], ["the flag off", OFF, "Only the owner of the app can change them"],
    ["a closed lines key", writer({ closed: ["lines"] }), "Your role in this app does not let you change them"],
    ["no update of the parent", { owner: false, can: parseCan({ ...RAW, job: READS }) }, "Your role in this app does not let you change them"],
  ])("%s gives a read-only sheet with its sentence", (_name, who, sentence) => {
    const s = sheet(who);
    expect(s.text()).toContain(sentence);
    expect([s.button("Add row"), s.button("Save"), s.grid()]).toEqual([undefined, undefined, undefined]);
    s.paste("New\nMore");
    expect(s.text()).not.toContain("Pasted");
  });
  it("a lines key that takes no new line has no Add row, and a paste that makes one says why", () => {
    const s = sheet(writer({ no_new: ["lines"] }));
    expect([s.button("Add row"), !!s.button("Save"), s.grid()!.can(0)]).toEqual([undefined, true, true]);
    expect(s.text()).toContain("Your role cannot add a line here.");
    s.paste("New");
    expect(s.text()).toContain(NO_NEW_LINES);
    s.grid()!.open("s:l1", 0);
    s.paste("New");
    expect(s.text()).toContain("Pasted 1 row.");
  });
});

describe("the lines of an app that needs an update (SHARE-1g-2)", () => {
  // Mutation: drop the `changed` test of StudioSheet. Red.
  it("say so, and ask for no role", () => {
    start();
    const who: Rights = { owner: false, can: parseCan({ ...RAW, job: { ...READS, changed: "write" } }) };
    const [parent, child] = objectsOf(who);
    const said = words(render(StudioSheet, { parent, child, lines: { key: "lines", label: "Lines", child: "line", back: "job" } as never, recordId: "r1",
      door: { scope: "t" } as never, actions: ACTIONS, ...who }));
    expect(said).toContain("Ask the owner of the app to update it.");
    expect(said).not.toContain("role");
  });
});

describe("the comment box", () => {
  const canPost = (who: Rights) => {
    start();
    const tree = render(StudioRecord, { object: objectsOf(who)[0], objects: objectsOf(who), recordId: "r1", door: { scope: "t" } as never, actions: ACTIONS,
      ...who, tab: "activity", onTab: () => undefined, recordBase: () => null } as never);
    return (all(tree).find((e) => e.type === StudioActivity)!.props.reads as { notes: { create: boolean } }).notes.create;
  };
  it("shows for the owner and for a member whose role posts, and for nobody else", () => {
    expect(canPost(OWNER)).toBe(true);
    expect(canPost(writer())).toBe(true);
    for (const who of [NO_ROLE, OFF, writer({}, { verbs: ["list"] }), writer({}, { closed: ["body"] }), writer({}, { closed: ["on"] })]) expect(canPost(who)).toBe(false);
  });
});

describe("the lists of a record whose object the member does not see (SHARE-1g-2)", () => {
  const GONE = { verbs: [], closed: [], unread: ["job", "text", "price", "on", "body", "by", "at"], no_new: [] };
  const HIDDEN: Rights = { owner: false, can: parseCan({ job: READS, line: GONE, note: GONE, remark: GONE }) };
  const SEES: Rights = { owner: false, can: parseCan({ job: READS, line: READS, note: READS, remark: READS }) };
  const REMARK = { id: "o4", name: "remark", label: "Remark", rules: [], fields: [f("job", "relation", { to: "job" }), f("text")] } as unknown as ObjectRow;
  const tab = (who: Rights, name: string) => {
    start();
    return render(StudioRecord, { object: objectsOf(who)[0], objects: [...objectsOf(who), REMARK], recordId: "r1", door: { scope: "t" } as never,
      actions: [...ACTIONS, { id: "remark_list", uses: "object:remark.list" }, { id: "job_history", uses: "object:job.history" }], ...who, tab: name, onTab: () => undefined, recordBase: () => null } as never);
  };
  const names = (tree: unknown) => all(tree).map((e) => (typeof e.type === "function" ? e.type.name : "")).filter((n) => /Hidden|Related|Sheet/.test(n));
  // Mutation: drop one `hidesRecords` of StudioRecord. The case of that tab turns red.
  it("the lines and a related table say so in the place of an empty list", () => {
    expect(names(tab(HIDDEN, "lines"))).toEqual(["HiddenList"]);
    expect(names(tab(HIDDEN, "related"))).toEqual(["HiddenList", "HiddenList"]);
    for (const who of [OWNER, OFF, SEES]) {
      expect(names(tab(who, "lines"))).toEqual(["StudioSheet"]);
      expect(names(tab(who, "related"))).toEqual(["RelatedTable", "RelatedTable"]);
    }
  });
  it("the activity names no comments", () => {
    const notes = (who: Rights) => (all(tab(who, "activity")).find((e) => e.type === StudioActivity)!.props.reads as { notes: unknown }).notes;
    expect(notes(HIDDEN)).toBeNull();
    for (const who of [OWNER, OFF, NO_ROLE]) expect(notes(who)).not.toBeNull();
  });
});

describe("an open form", () => {
  // Task 6781: the form gives its files in a context, so the FormView is inside it.
  const viewOf = (el: ReactElement) => all(el as never).find((e) => "onDraft" in e.props)!.props as unknown as Parameters<typeof FormView>[0];
  const TEAM = { ...JOB, fields: [f("title"), f("vip", "checkbox"), f("grade", "number")] } as unknown as ObjectRow;
  const of = (closed: string[]) => fieldSpecs(readableDetail({ access: "viewer" as const, objects: [TEAM],
    can: parseCan({ job: { verbs: ["update"], closed, unread: closed } }) }).objects[0]);
  const form = (initial?: Record<string, unknown>) => {
    start();
    const run = vi.fn(async (..._a: unknown[]) => ({ ok: true }));
    const id = initial ? { extraArgs: { id: "r1" }, initial } : {};
    const draw = (fields: ReturnType<typeof of>) => viewOf(render(StudioForm, { fields, door: { scope: "t", run } as never,
      action: `object:job.${initial ? "update" : "create"}`, ...id }) as never);
    return { run, draw };
  };
  it.each([["an edit", { id: "r1", title: "Roof" }], ["a new record", undefined]])(
    "a role that grows between the open and the save of %s sends no key that the member never saw", async (_n, initial) => {
      const { run, draw } = form(initial);
      expect(draw(of(["vip", "grade"])).fields.map((x) => x.key)).toEqual(["title"]);
      draw(of([])).onDraft("title", "Wall");
      const grown = draw(of([]));
      expect(grown.fields.map((x) => x.key)).toEqual(["title"]);
      expect(grown.note).toContain("Vip, Grade");
      grown.onSubmit();
      await Promise.resolve();
      expect((run.mock.calls[0][1] as { data: object }).data).toEqual({ title: "Wall" });
    });
  it("a new record of a member goes out as the one of the owner, less the closed keys, also with a prefilled value", async () => {
    const SEVEN = { ...JOB, fields: [f("title"), f("paid", "checkbox"), f("done", "checkbox"), f("must", "checkbox", { required: true }), f("n", "number"), f("vip", "checkbox")] } as unknown as ObjectRow;
    const specs = (who: Rights) => fieldSpecs(readableDetail({ access: who.owner ? "owner" : "viewer", objects: [SEVEN], ...(who.can ? { can: who.can } : {}) }).objects[0]);
    const save = async (who: Rights, initial?: Record<string, unknown>) => {
      start();
      const run = vi.fn(async (..._a: unknown[]) => ({ ok: true }));
      const draw = () => viewOf(render(StudioForm, { fields: specs(who), door: { scope: "t", run } as never, action: "object:job.create", initial }) as never);
      expect(draw().drafts.paid).toBe(false);
      draw().onDraft("title", "new");
      draw().onSubmit();
      await Promise.resolve();
      return (run.mock.calls[0][1] as { data: object }).data;
    };
    const who: Rights = { owner: false, can: parseCan({ job: { verbs: ["create"], closed: ["vip"], unread: ["vip"] } }) };
    expect(await save(OWNER)).toEqual({ title: "new", paid: false, done: false, must: false, vip: false });
    expect(await save(who)).toEqual({ title: "new", paid: false, done: false, must: false });
    expect(await save(OWNER, { n: 3 })).toEqual({ title: "new", paid: false, done: false, must: false, n: 3, vip: false });
    expect(await save(who, { n: 3 })).toEqual({ title: "new", paid: false, done: false, must: false, n: 3 });
  });
  it("a role that shrinks takes the field out of the save too", async () => {
    const { run, draw } = form({ id: "r1", title: "Roof" });
    draw(of([])).onDraft("grade", "4");
    draw(of([])).onDraft("title", "Wall");
    draw(of(["grade"])).onSubmit();
    await Promise.resolve();
    expect((run.mock.calls[0][1] as { data: object }).data).toEqual({ title: "Wall" });
  });
});
