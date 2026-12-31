/**
 * The guards of a rich text editor in a screen (task 7378). The vendor file of `@tiptap/react` runs this first.
 *
 * A screen builds its own editor, so it cannot be trusted to add a guard. This file adds two extensions to EACH
 * editor of the frame, in the constructor. `useEditor`, `EditorProvider` and `new Editor` all pass there.
 *
 *  1. `PasteGuard`, for the nodes and marks of the starter kit only. It never touches a node of the app.
 *  2. The load guard. Tiptap turns content that it cannot load into an EMPTY document, and a save then writes that
 *     over the record. So an editor whose content did not load is read-only, it says {@link LOCKED_TEXT}, and
 *     `getJSON` and `getHTML` throw. A save cannot read it. `isEmpty` and `getText` are safe to read in a render:
 *     they give `false` and the words of the stored text. A later text that loads AND holds something opens the
 *     editor. A clear or an empty document does not, so an autosave cannot write over the record.
 *
 *     A failed `insertContent` of one node locks nothing when the schema knows its `type`, or when it is a leaf of
 *     an unknown type: the member's text stays. It DOES lock for anything else that does not load: a whole document,
 *     a value with no `type`, or an unknown `type` with `content` or `children`.
 *
 * The relative import makes the build put the guards and the one Tiptap core in the same file.
 */
import { Editor, Extension, commands } from "@tiptap/core";
import type { Node, Schema } from "@tiptap/pm/model";
import { Plugin, PluginKey } from "@tiptap/pm/state";

import { PasteGuard } from "../../editor/pasteGuard";

export const LOCKED_TEXT = "This text cannot be shown here. Nothing was changed.";

const locked = new WeakSet<Editor>();
/** The reads that a save of the whole text uses. */
const READS = ["getJSON", "getHTML"] as const;

/** The words of a stored text that did not load, as far as it has any. */
function words(node: unknown): string {
  if (!node || typeof node !== "object") return "";
  if (Array.isArray(node)) {
    const inline = node.every((child) => typeof (child as Stored & { text?: unknown })?.text === "string");
    return node.map(words).filter(Boolean).join(inline ? "" : "\n\n");
  }
  const { text, content, children } = node as { text?: unknown; content?: unknown; children?: unknown };
  return typeof text === "string" ? text : words(content ?? children);
}

/** True when a document holds a word or a leaf. An empty paragraph is no content. */
function holds(doc: Node): boolean {
  let found = false;
  doc.descendants((node) => {
    if (node.isText ? node.text?.trim() : node.isAtom && node.type.name !== "hardBreak") found = true;
  });
  return found;
}

function lock(editor: Editor, stored: unknown): void {
  locked.add(editor);
  for (const read of READS) {
    Object.defineProperty(editor, read, { configurable: true, value: () => { throw new Error(LOCKED_TEXT); } });
  }
  // A screen reads these two in a render, and a throw there takes the whole screen down. Neither says "empty", so
  // `isEmpty ? "" : ...` goes on to `getJSON`, which throws. A summary from `getText` keeps the stored words.
  const text = words(stored) || LOCKED_TEXT;
  Object.defineProperty(editor, "getText", { configurable: true, value: () => text });
  Object.defineProperty(editor, "isEmpty", { configurable: true, get: () => false });
  // `useEditor` writes `isEditable` back into the options on each render. So `isEditable` stays the wish of the
  // screen, or the editor would stay read-only after a good document loads. The plugin alone holds the lock.
  Object.defineProperty(editor, "isEditable", { configurable: true, get: () => editor.options.editable });
}

function unlock(editor: Editor): void {
  locked.delete(editor);
  for (const read of [...READS, "getText", "isEmpty", "isEditable"]) Reflect.deleteProperty(editor, read);
}

type Stored = { type?: unknown; content?: unknown[]; children?: unknown } | null | undefined;
type Loader = Schema & { nodeFromJSON: (json: unknown) => Node };

/**
 * True for one node that a screen inserts, and not a stored text. A stored text of another format has another
 * `type` with `content` or `children`, so it counts as a stored text.
 */
function isPart(schema: Schema, json: unknown): boolean {
  const { type, content, children } = (json ?? {}) as NonNullable<Stored>;
  if (typeof type !== "string" || type === schema.topNodeType.name) return false;
  return Object.hasOwn(schema.nodes, type) || (content === undefined && children === undefined);
}

/** An array content is a whole text too. Tiptap loads it item by item, so the guard looks at it as one. */
function checkArray(editor: Editor, content: unknown): void {
  if (!Array.isArray(content) || content.length === 0) return;
  const schema = editor.schema as Loader;
  try {
    const nodes = content.map((item) => schema.nodeFromJSON(item));
    for (const node of nodes) node.check();
    if (nodes.some((node) => node.isText || node.isAtom || holds(node))) unlock(editor);
  } catch {
    lock(editor, content);
  }
}

const LoadGuard = Extension.create({
  name: "studioLoadGuard",
  onBeforeCreate() {
    const editor = this.editor;
    // Each JSON content goes through here: the first content, `setContent` and `insertContent`.
    const schema = editor.schema as Loader;
    const load = schema.nodeFromJSON;
    // The load of a node calls this again for each child. Only the outer call decides.
    let depth = 0;
    schema.nodeFromJSON = (json: unknown) => {
      // `[]` is no content, and it is not a damaged document.
      if (depth > 0 || (Array.isArray(json) && json.length === 0)) return load.call(schema, json);
      const part = isPart(schema, json);
      depth += 1;
      try {
        const node = load.call(schema, json);
        const whole = node.type === schema.topNodeType;
        // An empty document is a new record. `check` would refuse it, because a document needs a block.
        if (!part && !(whole && !(json as Stored)?.content?.length)) node.check();
        if (whole && holds(node)) unlock(editor);
        return node;
      } catch (error) {
        if (!part) lock(editor, json);
        throw error;
      } finally {
        depth -= 1;
      }
    };
    checkArray(editor, editor.options.content);
  },
  addCommands() {
    return {
      setContent: (content, options) => (props) => {
        checkArray(props.editor, content);
        const done = commands.setContent(content, options)(props);
        // HTML does not go through `nodeFromJSON`. A plain string can be the raw bad record, so it opens nothing.
        const html = typeof content === "string" && content.trimStart().startsWith("<");
        if (done && html && props.dispatch && holds(props.tr.doc)) unlock(props.editor);
        return done;
      },
    };
  },
  addProseMirrorPlugins() {
    const editor = this.editor;
    return [new Plugin({
      key: new PluginKey("studioLoadGuard"),
      props: {
        // A plugin that says no wins over the `editable` option of the screen.
        editable: () => !locked.has(editor),
        attributes: (): Record<string, string> => (locked.has(editor) ? { "data-cc-locked": LOCKED_TEXT } : {}),
      },
    })];
  },
});

type Internals = { createExtensionManager(): void; options: { extensions: unknown[] } };

const proto = Editor.prototype as unknown as Internals;
const make = proto.createExtensionManager;
proto.createExtensionManager = function (this: Internals) {
  const own = this.options.extensions;
  this.options.extensions = [...own, PasteGuard.configure({ starterOnly: true }), LoadGuard];
  make.call(this);
  // The options of the screen stay as written, so `useEditor` sees no change on the next render.
  this.options.extensions = own;
};
