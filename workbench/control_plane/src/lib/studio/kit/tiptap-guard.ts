/**
 * The guards of a rich text editor in a screen (task 7378). The vendor file of `@tiptap/react` runs this first.
 *
 * A screen builds its own editor, so it cannot be trusted to add a guard. This file adds two extensions to EACH
 * editor of the frame, in the constructor. `useEditor`, `EditorProvider` and `new Editor` all pass there.
 *
 *  1. `PasteGuard`, for the nodes and marks of the starter kit only. It never touches a node of the app.
 *  2. The load guard. Tiptap turns content that it cannot load into an EMPTY document, and a save then writes that
 *     over the record. So an editor whose content did not load is read-only, it says {@link LOCKED_TEXT}, and
 *     `getJSON`, `getHTML`, `getText` and `isEmpty` throw. A save cannot read it. A later whole document that loads
 *     opens it. A part that does not insert (`insertContent`) locks nothing: the member's text stays.
 *
 * The relative import makes the build put the guards and the one Tiptap core in the same file.
 */
import { Editor, Extension, commands } from "@tiptap/core";
import type { Node, Schema } from "@tiptap/pm/model";
import { Plugin, PluginKey } from "@tiptap/pm/state";

import { PasteGuard } from "../../editor/pasteGuard";

export const LOCKED_TEXT = "This text cannot be shown here. Nothing was changed.";

const locked = new WeakSet<Editor>();
/** The reads that a save uses. */
const READS = ["getJSON", "getHTML", "getText"] as const;

function lock(editor: Editor): void {
  locked.add(editor);
  for (const read of READS) {
    Object.defineProperty(editor, read, { configurable: true, value: () => { throw new Error(LOCKED_TEXT); } });
  }
  // A save can ask `isEmpty` first, and write an empty text.
  Object.defineProperty(editor, "isEmpty", { configurable: true, get: () => { throw new Error(LOCKED_TEXT); } });
  // `useEditor` writes `isEditable` back into the options on each render. So `isEditable` stays the wish of the
  // screen, or the editor would stay read-only after a good document loads. The plugin alone holds the lock.
  Object.defineProperty(editor, "isEditable", { configurable: true, get: () => editor.options.editable });
}

function unlock(editor: Editor): void {
  locked.delete(editor);
  for (const read of [...READS, "isEmpty", "isEditable"]) Reflect.deleteProperty(editor, read);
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
    for (const item of content) schema.nodeFromJSON(item).check();
    unlock(editor);
  } catch {
    lock(editor);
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
        if (whole) unlock(editor);
        return node;
      } catch (error) {
        if (!part) lock(editor);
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
        return commands.setContent(content, options)(props);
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
