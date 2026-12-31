/**
 * The fence of `tiptap-guard.ts` (task 7378). The import patches the Tiptap editor, so each editor here is the
 * editor that a screen of a Studio app gets. No view mounts: `editable` and the text are proven in the frame spec.
 */
import { Editor, Node, getSchema, type JSONContent } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import { STARTER_KIT_ATTRS, checked, pasteGuardKey } from "../../editor/pasteGuard";

import { LOCKED_TEXT } from "./tiptap-guard";

beforeAll(() => {
  // Tiptap asks for a window and a navigator. Node 20 has no `navigator`.
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("navigator", { platform: "", userAgent: "" });
  // Content that does not load becomes the string "", and Tiptap parses a string with the DOM. An empty body does.
  vi.stubGlobal("DOMParser", class {
    parseFromString = () => ({ body: { nodeType: 1, nodeName: "BODY", childNodes: [], firstChild: null } });
  });
  vi.spyOn(console, "warn").mockImplementation(() => {});
});
afterAll(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** A node of an app, with attribute names that the starter kit or the app editors also use. */
const Card = Node.create({
  name: "card",
  group: "block",
  atom: true,
  addAttributes() {
    return {
      tag: { default: null }, level: { default: null }, start: { default: null }, open: { default: null },
      items: { default: [] }, meta: { default: null },
      colspan: { default: null }, language: { default: null },
      info: { default: null, validate: (v: unknown) => { if (v !== null && typeof v !== "object") throw new RangeError("Expected an object"); } },
    };
  },
  parseHTML: () => [{ tag: "div[data-card]" }],
  renderHTML: () => ["div", { "data-card": "" }],
});

const make = (content?: JSONContent) => new Editor({ element: null, extensions: [StarterKit, Card], content });
const doc = (...content: JSONContent[]): JSONContent => ({ type: "doc", content });
const words = (text: string) => doc({ type: "paragraph", content: [{ type: "text", text }] });
const BAD = doc({ type: "orderedList", attrs: { start: "javascript:1" }, content: [{ type: "listItem", content: [{ type: "paragraph" }] }] });
const reads = (e: Editor) => [() => e.getJSON(), () => e.getHTML()];

describe("the node of an app", () => {
  it.each([
    ["tag", "b"], ["level", "warning"], ["start", "2026-01-05"], ["open", "yes"], ["items", []],
    ["meta", { a: 1 }], ["info", { a: 1 }],
  ])("loads with %s = %j", (name, value) => {
    const stored = doc({ type: "card", attrs: { [name]: value } });
    const editor = make(stored);
    expect(editor.getJSON().content![0].attrs![name]).toEqual(value);
    editor.commands.setContent(words("other"));
    editor.commands.setContent(stored);
    expect(editor.getJSON().content![0].attrs![name]).toEqual(value);
  });

  it("keeps its values in a paste", () => {
    const editor = make(doc({ type: "card", attrs: { colspan: "full", language: "plain words" } }));
    const plugin = editor.extensionManager.plugins.find((p) => p.spec.key === pasteGuardKey)!;
    const slice = editor.state.doc.slice(0, editor.state.doc.content.size);
    const out = plugin.props.transformPasted!.call(plugin, slice, null as never, false);
    expect(out.content.firstChild!.attrs).toMatchObject({ colspan: "full", language: "plain words" });
  });

  it("keeps the rule that it declares", () => {
    const editor = make(doc({ type: "card", attrs: { info: "no" } }));
    for (const read of reads(editor)) expect(read).toThrow(LOCKED_TEXT);
  });
});

describe("the starter kit in a screen", () => {
  it("has a row for each attribute that it declares", () => {
    const schema = getSchema([StarterKit]);
    const found: Record<string, string[]> = {};
    for (const type of [...Object.values(schema.nodes), ...Object.values(schema.marks)]) {
      const names = Object.keys((type as unknown as { attrs: object }).attrs);
      if (names.length) found[type.name] = names;
    }
    expect(found).toEqual(STARTER_KIT_ATTRS);
  });

  it("has the paste rules on", () => {
    const list = make().schema.nodes.orderedList;
    expect(() => checked(list).checkAttrs({ start: "javascript:1" })).toThrow(RangeError);
  });
});

describe("a render after a bad load", () => {
  const bad = doc(
    { type: "paragraph", content: [{ type: "text", text: "Pump is " }, { type: "text", text: "fixed" }] },
    { type: "orderedList", attrs: { start: "javascript:1" }, content: [{ type: "listItem", content: [{ type: "paragraph", content: [{ type: "text", text: "two" }] }] }] },
  );

  it("reads isEmpty and getText, and neither says empty", () => {
    const editor = make(bad);
    expect(editor.isEmpty).toBe(false);
    expect(editor.getText()).toBe("Pump is fixed\n\ntwo");
  });

  it("says why when the stored text has no words", () => {
    const editor = make({ ops: [{ insert: "x" }] } as JSONContent);
    expect(editor.isEmpty).toBe(false);
    expect(editor.getText()).toBe(LOCKED_TEXT);
  });
});

describe("an editor that a record switch destroyed", () => {
  it("throws on getText, so the selector of the hint asks first", () => {
    const editor = make(words("kept"));
    // `isDestroyed` is also true before the editor mounts, so the hint asks for the schema.
    const selector = (e: Editor) => (e.schema ? e.getText() : "");
    expect(selector(editor)).toBe("kept");
    editor.destroy();
    expect(() => editor.getText()).toThrow();
    expect(selector(editor)).toBe("");
  });
});

describe("a locked editor and a new content", () => {
  it.each([
    ["clearContent", (e: Editor) => e.commands.clearContent()],
    ["an empty string", (e: Editor) => e.commands.setContent("")],
    ["an empty document", (e: Editor) => e.commands.setContent(doc())],
    ["an empty paragraph", (e: Editor) => e.commands.setContent(doc({ type: "paragraph" }))],
    ["an empty array item", (e: Editor) => e.commands.setContent([{ type: "paragraph" }])],
    ["a plain string", (e: Editor) => e.commands.setContent("{\"type\":\"doc\"}")],
  ])("stays locked after %s, so no autosave writes over the record", (_name, act) => {
    const editor = make(BAD);
    act(editor);
    for (const read of reads(editor)) expect(read).toThrow(LOCKED_TEXT);
    editor.commands.setContent(words("good"));
    expect(editor.getJSON()).toMatchObject(words("good"));
  });
});

describe("a rule that the app declares on a starter kit name", () => {
  const Level = Node.create({
    name: "heading", group: "block", atom: true,
    addAttributes: () => ({ level: { default: null, validate: "string|null" } }),
    parseHTML: () => [{ tag: "h6" }],
    renderHTML: () => ["h6"],
  });

  it("wins over the rule of the guard", () => {
    const stored = doc({ type: "heading", attrs: { level: "warning" } });
    const editor = new Editor({ element: null, extensions: [StarterKit.configure({ heading: false }), Level], content: stored });
    expect(editor.getJSON().content![0].attrs!.level).toBe("warning");
  });
});

describe("content that does not load", () => {
  it.each([
    ["a refused value", BAD],
    ["an unknown node", doc({ type: "table" })],
    ["a node in the wrong place", doc({ type: "listItem", content: [{ type: "paragraph" }] })],
    ["another format", { ops: [{ insert: "x" }] } as JSONContent],
  ])("refuses each read after %s, at the start and on setContent", (_name, bad) => {
    for (const editor of [make(bad), make(words("kept"))]) {
      editor.commands.setContent(bad);
      for (const read of reads(editor)) expect(read).toThrow(LOCKED_TEXT);
    }
    for (const read of reads(make(bad))) expect(read).toThrow(LOCKED_TEXT);
  });

  it("opens again when a whole document loads", () => {
    const editor = make(BAD);
    // What `useEditor` does on a render.
    editor.setOptions({ editable: editor.isEditable });
    expect(editor.options.editable).toBe(true);
    editor.commands.setContent(words("good"));
    expect(editor.getText()).toBe("good");
    expect(editor.getJSON()).toMatchObject(words("good"));
  });

  it.each([
    ["an unknown leaf", { type: "image" }],
    ["an empty known node", { type: "blockquote" }],
    // Only the outer node decides. A child of another format is no stored text.
    ["a bad child", { type: "blockquote", content: [{ type: "root", content: [] }] }],
    ["a refused value", { type: "orderedList", attrs: { start: "javascript:1" } }],
  ])("keeps the text and stays open after insertContent of %s", (_name, part) => {
    const editor = make(words("kept"));
    // Tiptap itself throws for some of these.
    try { editor.commands.insertContent(part); } catch { /* the text stays */ }
    expect(JSON.stringify(editor.getJSON())).toContain("kept");
  });

  it("refuses each read after an array content that does not load", () => {
    const start = make([{ type: "table" }] as unknown as JSONContent);
    const later = make(words("kept"));
    later.commands.setContent([{ type: "table" }]);
    for (const editor of [start, later]) for (const read of reads(editor)) expect(read).toThrow(LOCKED_TEXT);
    later.commands.setContent(words("good").content!);
    expect(later.getText()).toBe("good");
  });

  it.each([["an empty document", doc()], ["a bare doc", { type: "doc" }], ["no blocks", [] as unknown as JSONContent], ["nothing", undefined]])(
    "takes %s as a new record", (_name, empty) => {
      expect(() => make(empty).getJSON()).not.toThrow();
    });
});
