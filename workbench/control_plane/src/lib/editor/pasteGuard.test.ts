/**
 * The fence of `pasteGuard.ts` (task 7378, GHSA-c8x8-7fp4-3x9w). It walks the
 * schema of each editor of this app, so a new attribute with no type rule fails
 * here and not in a pasted document.
 */
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import { Editor, getSchema, type AnyExtension } from "@tiptap/core";
import { Fragment, Slice, type Node, type Schema } from "@tiptap/pm/model";
import { EditorState, TextSelection } from "@tiptap/pm/state";
import { describe, expect, it, vi } from "vitest";
import { endHandleDrag } from "./dragHandle";

import { signatureExtensions } from "@/app/email/components/SignatureEditor";
import { parseBody, writeBody } from "@/app/knowledge/lib/editor/markdown";
import { knowledgeExtensions } from "@/app/knowledge/lib/editor/schema";
import { mailExtensions, mailMarkdown } from "@/lib/mailRich";

import { checked, guardSchema, pasteGuardKey, pasteGuardPlugin } from "./pasteGuard";

const build = (extensions: AnyExtension[]): Schema => {
  const schema = getSchema(extensions);
  guardSchema(schema);
  return schema;
};
const SCHEMAS = {
  knowledge: build(knowledgeExtensions()),
  signature: build(signatureExtensions()),
  mail: build(mailExtensions()),
};
type Attrs = Record<string, { default?: unknown; validate?: (v: unknown) => void }>;
const typesOf = (schema: Schema) => [...Object.values(schema.nodes), ...Object.values(schema.marks)]
  .map((type) => ({ type, attrs: (type as unknown as { attrs: Attrs }).attrs }));

const SRC = path.resolve(__dirname, "../..");
const sources = () => (readdirSync(SRC, { recursive: true }) as string[])
  .map((f) => f.replace(/\\/g, "/"))
  .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f));

describe.each(Object.entries(SCHEMAS))("the %s editor", (_name, schema) => {
  it("gives each node and mark attribute a type rule", () => {
    const bare = typesOf(schema).flatMap(({ type, attrs }) =>
      Object.keys(attrs).filter((a) => !attrs[a].validate).map((a) => `${type.name}.${a}`));
    expect(bare).toEqual([]);
  });

  it("refuses a forged value of each attribute, and takes its own default", () => {
    const forged = [{ onerror: "x" }, ["img", { src: "x" }], JSON.parse('{"__proto__":{"src":"x"}}')];
    for (const { type, attrs } of typesOf(schema)) {
      for (const [name, attr] of Object.entries(attrs)) {
        for (const value of forged) {
          // `colwidth` is a list of numbers, so a list of other things fails too.
          expect(() => attr.validate!(value), `${type.name}.${name}`).toThrow(RangeError);
        }
        expect(() => attr.validate!(attr.default ?? null), `${type.name}.${name}`).not.toThrow();
      }
    }
  });

  it("takes the context that a copy from our own editor writes", () => {
    // ProseMirror writes `null` for a node with only default attributes, and
    // an old page can hold `null` or no value at all.
    for (const type of Object.values(schema.nodes)) {
      expect(() => checked(type).checkAttrs(null), type.name).not.toThrow();
      expect(() => checked(type).checkAttrs({}), type.name).not.toThrow();
      const nulls = Object.fromEntries(Object.keys((type as unknown as { attrs: Attrs }).attrs).map((a) => [a, null]));
      expect(() => checked(type).checkAttrs(nulls), type.name).not.toThrow();
    }
  });
});

describe("a number attribute", () => {
  it("refuses words, so a forged list start is no script address", () => {
    const list = SCHEMAS.mail.nodes.orderedList;
    expect(() => checked(list).checkAttrs({ start: "javascript:1" })).toThrow(RangeError);
    expect(() => checked(list).checkAttrs({ start: 3 })).not.toThrow();
    expect(() => checked(list).checkAttrs({ start: "3" })).not.toThrow();
  });
});

describe("a copy from another editor of this app", () => {
  it("takes the context when it names an attribute that this schema does not declare", () => {
    for (const schema of [SCHEMAS.mail, SCHEMAS.signature]) {
      expect(() => checked(schema.nodes.bulletList).checkAttrs({ bullet: "-", loose: false })).not.toThrow();
      expect(() => checked(schema.nodes.listItem).checkAttrs({ loose: true, nope: {} })).not.toThrow();
    }
    // A declared attribute is still checked.
    expect(() => checked(SCHEMAS.mail.nodes.orderedList).checkAttrs({ start: "javascript:1", bullet: "-" })).toThrow(RangeError);
  });
});

describe("an odd value of a web page", () => {
  const schema = SCHEMAS.knowledge;
  const tidied = (name: string, attrs: object) => {
    const node = schema.nodes[name].create(attrs);
    const plugin = pasteGuardPlugin();
    return plugin.props.transformPasted!.call(plugin, new Slice(Fragment.from(node), 0, 0), null as never, false).content.firstChild!.attrs;
  };

  it.each([["100%", 1], ["50%", 1], ["", 1], ["2px", 2], ["x", 1], ["-3", 1], ["999999", 1000], [3, 3]])(
    "reads a span of %j as %i", (from, to) => {
      expect(tidied("tableCell", { colspan: from, rowspan: from })).toMatchObject({ colspan: to, rowspan: to });
    });

});

describe("a code language", () => {
  const schema = SCHEMAS.knowledge;
  const code = (language: string) => ({ type: "codeBlock", attrs: { language }, content: [{ type: "text", text: "code" }] });
  const page = (block: object) => ({ type: "doc", content: [block] });
  /** What a drag (`drag` true) and a cut and paste (false) do to a block, then the save. */
  const moved = (block: object, drag: boolean) => {
    const doc = schema.nodeFromJSON(page(block));
    const plugin = pasteGuardPlugin();
    const slice = doc.slice(0, doc.content.size);
    const view = { dragging: drag ? { slice } : null };
    const out = plugin.props.transformPasted!.call(plugin, slice, view as never, false);
    return writeBody(schema.topNodeType.create(null, out.content).toJSON());
  };

  it.each(['js title="a"', "js:app.js", "{r}", "ts {1,3}", "python linenos", "diff/js", "a".repeat(41), "\u043f\u0438\u0442\u043e\u043d"])(
    "stays %j through a drag and through a cut and paste", (language) => {
      for (const drag of [true, false]) expect(moved(code(language), drag)).toBe(`\`\`\`${language}\ncode\n\`\`\``);
    });

  const item = (content: object) => ({ type: "bulletList", content: [{ type: "listItem", content: [{ type: "paragraph" }, content] }] });
  const callout = (content: object) => ({ type: "callout", content: [content] });

  it.each([["alone", (b: object) => b], ["in a list", item], ["in a callout", callout]])(
    "cannot leave the fence when a forged one is pasted %s", (_name, wrap) => {
      for (const forged of ["js\n```\n# out", "js\r# out", "```", "js`\n\n<img src=x>"]) {
        for (const drag of [true, false]) {
          const back = schema.nodeFromJSON(parseBody(moved(wrap(code(forged)), drag)));
          const blocks: string[] = [];
          let headings = 0;
          back.descendants((node) => {
            if (node.type.name === "codeBlock") blocks.push(node.textContent);
            if (node.type.name === "heading") headings += 1;
          });
          expect([blocks, headings], JSON.stringify(forged)).toEqual([["code"], 0]);
        }
      }
    });

  it("stays in a stored page, and a stored page loads", () => {
    for (const body of ['```js title="a"\ncode\n```', "```c++\ncode\n```"]) expect(writeBody(parseBody(body))).toBe(body);
  });
});

describe("an odd span inside other nodes", () => {
  const cell = { type: "tableCell", attrs: { colspan: "2px" }, content: [{ type: "paragraph" }] };
  const nested = { type: "callout", content: [{ type: "table", content: [{ type: "tableRow", content: [cell] }] }] };
  const spanAfter = (drag: "this" | "cancelled" | "none") => {
    // `create` checks nothing, as the parse of a web page or of a stored signature does.
    const make = (json: { type: string; attrs?: object; content?: object[] }): Node => SCHEMAS.knowledge.nodes[json.type]
      .create(json.attrs, (json.content as (typeof json)[] | undefined)?.map(make));
    const doc = make({ type: "doc", content: [nested] });
    const plugin = pasteGuardPlugin();
    const slice = doc.slice(0, doc.content.size);
    const other = doc.slice(0, doc.content.size);
    const view = { dragging: { this: { slice }, cancelled: { slice: other }, none: null }[drag] };
    const out = plugin.props.transformPasted!.call(plugin, slice, view as never, false);
    let span: unknown;
    out.content.descendants((node) => { if (node.type.name === "tableCell") span = node.attrs.colspan; });
    return span;
  };

  it("is repaired by a paste, and kept by a drop of a drag from this editor", () => {
    expect(spanAfter("none")).toBe(2);
    expect(spanAfter("cancelled")).toBe(2);
    expect(spanAfter("this")).toBe("2px");
  });
});

describe("a drop", () => {
  const schema = SCHEMAS.mail;
  const paragraph = schema.node("paragraph", null, [schema.text("y")]);
  const item = (content: never) => schema.nodes.listItem.create(null, content);
  const drop = (slice: Slice, at: { pos: number } | null = { pos: 2 }) => {
    const state = EditorState.create({ schema, doc: schema.node("doc", null, [paragraph]) });
    const plugin = pasteGuardPlugin();
    return plugin.props.handleDrop!.call(plugin, { state, posAtCoords: () => at } as never, {} as never, slice, false);
  };

  it("leaves a good slice to ProseMirror, and stops one that does not fit", () => {
    expect(drop(new Slice(Fragment.from(paragraph), 1, 1))).toBe(false);
    expect(drop(new Slice(Fragment.from(item(item(paragraph as never) as never)), 0, 0))).toBe(true);
    expect(drop(new Slice(Fragment.from(paragraph), 1, 1), null)).toBe(false);
  });
});

describe("a stored document", () => {
  const PAGE = [
    "# Head", "## Two {align=center}", "Text with **bold**, `code`, ==mark== and [a link](https://example.com \"T\").",
    "![2024](https://example.com/a.png \"1\")", "3. three\n4. four", "- [x] done\n- [ ] open", "```ts\nconst a = 1;\n```",
    "> [!TIP] Extra\n> Body", "<details open>\n<summary>More</summary>\n\nIn\n\n</details>",
    "| A | B |\n| :--- | ---: |\n| 1 | 2 |", "Note[^7].\n\n[^7]: The note.", "A<br>B <span>raw</span>",
  ].join("\n\n");

  it("loads in each editor with the rules on", () => {
    const doc = SCHEMAS.knowledge.nodeFromJSON(parseBody(PAGE));
    expect(() => doc.check()).not.toThrow();
    const mail = SCHEMAS.mail.nodeFromJSON(mailMarkdown().parse("Hi **you**\n\n3. three\n\n- [a](https://example.com)"));
    expect(() => mail.check()).not.toThrow();
  });
});

describe("a paste that the schema cannot take", () => {
  const schema = SCHEMAS.mail;
  const paragraph = (words: string) => schema.node("paragraph", null, [schema.text(words)]);
  const run = (slice: Slice, plain: string) => {
    const state = EditorState.create({ schema, doc: schema.node("doc", null, [paragraph("x")]) });
    const pasted: string[] = [];
    const view = { state: state.apply(state.tr.setSelection(TextSelection.create(state.doc, 2))), pasteText: (t: string) => pasted.push(t) };
    const event = { clipboardData: { getData: () => plain } };
    const plugin = pasteGuardPlugin();
    const taken = plugin.props.handlePaste!.call(plugin, view as never, event as never, slice);
    return { taken, pasted };
  };

  it("leaves a good slice to ProseMirror", () => {
    expect(run(new Slice(Fragment.from(paragraph("y")), 1, 1), "y")).toEqual({ taken: false, pasted: [] });
  });

  // The two shapes that a refused wrapper leaves: a slice whose insert throws
  // inside prosemirror-transform (`reading 'append'`), and one that inserts a
  // document no rule allows.
  const item = (content: never) => schema.nodes.listItem.create(null, content);
  const inItem = () => item(item(paragraph("z") as never) as never);
  const throws = () => new Slice(Fragment.from(schema.nodes.orderedList.create(null, inItem())), 2, 2);
  const invalid = () => new Slice(Fragment.from(inItem()), 0, 0);

  it.each([["throws", throws], ["is not valid", invalid]])("takes the plain text when the insert %s", (_n, slice) => {
    expect(run(slice(), "z")).toEqual({ taken: true, pasted: ["z"] });
  });

  it("does nothing when there is no plain text", () => {
    expect(run(throws(), "")).toEqual({ taken: true, pasted: [] });
  });

  it("rewrites the one context that makes ProseMirror throw", () => {
    const plugin = pasteGuardPlugin();
    const to = plugin.props.transformPastedHTML!.call(plugin, "<p data-pm-slice='0 0 -1 null'>a</p>", null as never);
    expect(to).toBe("<p data-pm-slice='0 0 -1 []'>a</p>");
  });
});

// The cases above call `guardSchema` themselves. These build a real editor, so a
// guard that an editor never runs fails here.
describe.each([
  ["knowledge", () => knowledgeExtensions()],
  ["signature", () => signatureExtensions()],
  ["mail", () => mailExtensions()],
])("a real %s editor", (_name, extensions) => {
  it("builds its schema with the rules and runs the paste plugin", () => {
    // Tiptap asks for a window and a navigator in its constructor. No view mounts
    // here. Node 20 (pr-check) has no `navigator`, and Node 21 and later have one.
    vi.stubGlobal("window", globalThis);
    vi.stubGlobal("navigator", { platform: "", userAgent: "" });
    const content = { type: "doc", content: [{ type: "paragraph" }] };
    const editor = new Editor({ element: null, extensions: extensions(), content });
    try {
      const list = editor.schema.nodes.orderedList;
      expect(() => checked(list).checkAttrs({ start: "javascript:1" })).toThrow(RangeError);
      expect(() => checked(list).checkAttrs(null)).not.toThrow();
      // Each attribute, not only the starter kit: this is the app, and not a Studio screen.
      expect(typesOf(editor.schema).flatMap(({ type, attrs }) =>
        Object.keys(attrs).filter((a) => !attrs[a].validate).map((a) => `${type.name}.${a}`))).toEqual([]);
      const plugins = editor.extensionManager.plugins;
      expect(plugins.map((p) => p.spec.key)).toContain(pasteGuardKey);
      // It goes last, so the paste and drop handlers of a table, a link or an upload run first.
      // The app editors repair a span of any table. A Studio screen keeps its own nodes (`tiptapGuard.test.ts`).
      const cell = editor.schema.nodes.tableCell;
      if (cell) {
        const guard = plugins.find((p) => p.spec.key === pasteGuardKey)!;
        const slice = new Slice(Fragment.from(cell.create({ colspan: "2px" })), 0, 0);
        const out = guard.props.transformPasted!.call(guard, slice, null as never, false);
        expect(out.content.firstChild!.attrs.colspan).toBe(2);
      }
      // The drag skip compares objects, so no plugin before the guard may give a new one.
      expect(plugins.filter((p) => p.props.transformPasted).map((p) => p.spec.key)).toEqual([pasteGuardKey]);
      const handlers = plugins.filter((p) => p.props.handlePaste || p.props.handleDrop);
      expect(handlers.at(-1)?.spec.key).toBe(pasteGuardKey);
    } finally {
      editor.destroy();
      vi.unstubAllGlobals();
    }
  });
});

describe("the end of a handle drag", () => {
  it("leaves the drag for a late drop, then clears it, and keeps a newer drag", () => {
    vi.useFakeTimers();
    try {
      const slice = {};
      const view: { dragging: unknown } = { dragging: slice };
      endHandleDrag(view);
      expect(view.dragging).toBe(slice);
      vi.advanceTimersByTime(50);
      expect(view.dragging).toBeNull();

      view.dragging = slice;
      endHandleDrag(view);
      const newer = {};
      view.dragging = newer;
      vi.advanceTimersByTime(50);
      expect(view.dragging).toBe(newer);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("each block handle of the app", () => {
  it("ends its drag, so no dragged block waits for the next drop", () => {
    const handles = sources().filter((f) => f.endsWith(".tsx") && readFileSync(path.join(SRC, f), "utf8").includes("<DragHandle "));
    expect(handles).toEqual(["app/knowledge/components/editor/KnowledgeEditor.tsx"]);
    for (const file of handles) {
      expect(readFileSync(path.join(SRC, file), "utf8")).toMatch(/<DragHandle [^\n]*onElementDragEnd=\{\(\) => endHandleDrag\(/);
    }
  });
});

describe("each editor of the app", () => {
  it("is one of the three that this file walks, and adds the guard", () => {
    const makers = sources().filter((f) => /useEditor\(|new Editor\(/.test(readFileSync(path.join(SRC, f), "utf8")));
    expect(makers.sort()).toEqual([
      "app/email/components/SignatureEditor.tsx",
      "app/knowledge/components/editor/KnowledgeEditor.tsx",
      "components/email/MailRichEditor.tsx",
    ]);
    for (const list of [knowledgeExtensions(), signatureExtensions(), mailExtensions()]) {
      expect(list.map((e) => e.name)).toContain("pasteGuard");
    }
  });
});
