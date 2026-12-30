/**
 * The paste guard of a rich text editor in a screen (task 7378). The vendor file of `@tiptap/react` runs this first.
 *
 * A screen builds its own editor, so it cannot be trusted to add the guard. This file adds `PasteGuard` to EACH
 * editor of the frame, in the constructor. `useEditor`, `EditorProvider` and `new Editor` all pass there.
 * The relative import makes the build put the guard and the one Tiptap core in the same file.
 */
import { Editor } from "@tiptap/core";

import { PasteGuard } from "../../editor/pasteGuard";

type Internals = { createExtensionManager(): void; options: { extensions: unknown[] } };

const proto = Editor.prototype as unknown as Internals;
const make = proto.createExtensionManager;
proto.createExtensionManager = function (this: Internals) {
  const own = this.options.extensions;
  // `plain`: an attribute of the app's own node gets the rule for a plain value, unless it declares a `validate`.
  this.options.extensions = [...own, PasteGuard.configure({ plain: true })];
  make.call(this);
  // The options of the screen stay as written, so `useEditor` sees no change on the next render.
  this.options.extensions = own;
};
