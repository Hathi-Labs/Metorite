/**
 * The guards of a rich text editor in a screen (task 7378). The vendor file of `@tiptap/react` runs this first.
 *
 * A screen builds its own editor, so it cannot be trusted to add a guard. This file adds two extensions to EACH
 * editor of the frame, in the constructor. `useEditor`, `EditorProvider` and `new Editor` all pass there.
 *
 *  1. `PasteGuard`, for the nodes and marks of the starter kit only. It never touches a node of the app.
 *  2. The load guard. Tiptap turns content that it cannot load into an EMPTY document, and a save then writes that
 *     over the record. So an editor whose content did not load is read-only, it says {@link LOCKED_TEXT}, and
 *     `getJSON`, `getHTML` and `getText` throw. A save cannot read it. A later whole document that loads opens it.
 *
 * The relative import makes the build put the guards and the one Tiptap core in the same file.
 */
import { Editor, Extension } from "@tiptap/core";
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
  // `useEditor` writes `isEditable` back into the options on each render. So `isEditable` stays the wish of the
  // screen, or the editor would stay read-only after a good document loads. The plugin alone holds the lock.
  Object.defineProperty(editor, "isEditable", { configurable: true, get: () => editor.options.editable });
}

function unlock(editor: Editor): void {
  locked.delete(editor);
  for (const read of [...READS, "isEditable"]) Reflect.deleteProperty(editor, read);
}

type Stored = { type?: unknown; content?: unknown[] } | null | undefined;
type Loader = Schema & { nodeFromJSON: (json: unknown) => Node };

const LoadGuard = Extension.create({
  name: "studioLoadGuard",
  onBeforeCreate() {
    const editor = this.editor;
    // Each JSON content goes through here: the first content, `setContent` and `insertContent`.
    const schema = editor.schema as Loader;
    const load = schema.nodeFromJSON;
    schema.nodeFromJSON = (json: unknown) => {
      // `[]` is no content, and it is not a damaged document.
      if (Array.isArray(json) && json.length === 0) return load.call(schema, json);
      try {
        const node = load.call(schema, json);
        const whole = node.type === schema.topNodeType;
        // An empty document is a new record. `check` would refuse it, because a document needs a block.
        if (!(whole && !(json as Stored)?.content?.length)) node.check();
        if (whole) unlock(editor);
        return node;
      } catch (error) {
        lock(editor);
        throw error;
      }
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
