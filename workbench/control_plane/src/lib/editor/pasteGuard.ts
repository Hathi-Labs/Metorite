// ── What a pasted slice can set (task 7378, GHSA-c8x8-7fp4-3x9w) ───────────
//
// A copy from a ProseMirror editor writes `data-pm-slice` into the HTML. Its
// context names wrapper nodes and their attributes, and a paste builds those
// nodes without the paste rules of the schema. Anybody can write that HTML.
//
// prosemirror-view 1.42.3 checks those attributes, but only an attribute that
// declares a `validate`. No extension here or in Tiptap declares one. So this
// file gives each attribute of each built schema a type rule, by name.
// `pasteGuard.test.ts` fails when a new attribute has no rule.
//
// ⚠️ A rule checks the TYPE and never the meaning. A rule that refuses a value
// of a stored page would open that page as empty, because Tiptap drops content
// that fails. So each rule takes null, and a text rule takes each plain value
// (Tiptap reads `alt="2024"` as the number 2024).
//
// Pure: no DOM at import.

import { Extension } from "@tiptap/core";
import { Fragment, Slice, type Node, type Schema } from "@tiptap/pm/model";
import { Plugin, PluginKey, type EditorState, type Transaction } from "@tiptap/pm/state";

type Rule = (value: unknown) => void;

const rule = (kind: string, ok: (v: unknown) => boolean): Rule => (value) => {
  if (value === undefined || value === null || ok(value)) return;
  throw new RangeError(`Expected ${kind}`);
};

const text = rule("a text value", (v) => ["string", "number", "boolean"].includes(typeof v));
const num = rule("a number", (v) => typeof v === "number" || (typeof v === "string" && /^-?\d+$/.test(v)));
const flag = rule("a yes or no value", (v) => typeof v === "boolean" || v === "true" || v === "false" || v === "");
const widths = rule("a list of widths", (v) =>
  Array.isArray(v) && v.every((w) => w === null || typeof w === "number"));

/** The rule of each attribute name of the editors of this app. */
export const ATTRIBUTE_RULES: Record<string, Rule> = {
  align: text, alt: text, background: text, backgroundColor: text, bullet: text, class: text,
  color: text, date: text, delimiter: text, fontFamily: text, fontSize: text, height: text,
  href: text, label: text, language: text, lineHeight: text, marker: text, order: text,
  raw: text, rel: text, src: text, target: text, text, textAlign: text, title: text,
  tone: text, type: text, width: text,
  colspan: num, level: num, rowspan: num, start: num,
  checked: flag, loose: flag, open: flag,
  colwidth: widths,
};

/**
 * The attributes of the Studio starter kit, by node or mark name. A screen of a Studio app builds its own nodes, and
 * a rule by attribute name alone refused their stored values (`level: "warning"`), so the document did not load.
 * `tiptapGuard.test.ts` fails when the starter kit gets an attribute with no row.
 */
export const STARTER_KIT_ATTRS: Record<string, readonly string[]> = {
  heading: ["level"],
  orderedList: ["start", "type"],
  codeBlock: ["language"],
  link: ["href", "target", "rel", "class", "title"],
};

type Checked = { checkAttrs: (values: unknown) => void };

/** `checkAttrs` is what a paste and `fromJSON` call. The types leave it out. */
export const checked = (type: unknown): Checked => type as Checked;

/**
 * Give each attribute of this schema its rule. With `starterOnly` (a Studio screen), only the attributes of
 * {@link STARTER_KIT_ATTRS} get one, and a rule that the schema declares stays.
 */
export function guardSchema(schema: Schema, starterOnly = false): void {
  for (const type of [...Object.values(schema.nodes), ...Object.values(schema.marks)]) {
    const attrs = (type as unknown as { attrs?: Record<string, { validate?: Rule }> }).attrs ?? {};
    for (const [name, attr] of Object.entries(attrs)) {
      if (starterOnly) {
        if (Object.hasOwn(STARTER_KIT_ATTRS, type.name) && STARTER_KIT_ATTRS[type.name].includes(name)) {
          attr.validate ??= ATTRIBUTE_RULES[name];
        }
      } else if (Object.hasOwn(ATTRIBUTE_RULES, name)) attr.validate = ATTRIBUTE_RULES[name];
    }
  }
  // A copy of a node with only default attributes writes `null` for them in the
  // context. ProseMirror 1.42.3 reads `null[name]` when a rule exists, fails,
  // and drops the wrapper. So a copy from our own list would lose its list.
  // A copy from another of our editors can name an attribute that this schema does not declare (`bullet`, `loose`).
  // 1.42.3 refuses the whole wrapper for it, so a list item lost its list. `create` ignores such a name, so the
  // check ignores it too.
  for (const node of Object.values(schema.nodes)) {
    const type = checked(node);
    const check = type.checkAttrs.bind(type);
    const declared = (node as unknown as { attrs: object }).attrs;
    type.checkAttrs = (values) =>
      check(Object.fromEntries(Object.entries(values ?? {}).filter(([name]) => Object.hasOwn(declared, name))));
  }
}

/**
 * A table span as a number from 1. A web page writes `colspan="100%"` or `rowspan=""`. A percent is no count of
 * cells, so it reads as 1. `100%` would make a table of 100 columns.
 */
const span = (value: unknown): number => {
  const text = String(value).trim();
  return text.endsWith("%") ? 1 : Math.min(Math.max(Number.parseInt(text, 10) || 1, 1), 1000);
};

/**
 * The attributes that a paste repairs. A code language is not one: the save keeps it inside the fence
 * (`schema.ts`), and a repair here dropped a stored language on a drag or a cut inside one page.
 */
const PASTED: Record<string, (value: unknown) => unknown> = { colspan: span, rowspan: span };

/** The pasted content with each odd span made valid, so the paste keeps its format. */
function tidy(fragment: Fragment): Fragment {
  const nodes: Node[] = [];
  fragment.forEach((node) => {
    if (node.isText) return void nodes.push(node);
    const attrs = { ...node.attrs };
    for (const [name, fix] of Object.entries(PASTED)) {
      if (Object.hasOwn(attrs, name) && attrs[name] !== null) attrs[name] = fix(attrs[name]);
    }
    nodes.push(node.type.create(attrs, tidy(node.content), node.marks));
  });
  return Fragment.fromArray(nodes);
}

/**
 * True when the insert leaves a document that the schema accepts. A refused
 * wrapper can leave a half-built slice, and the insert of it throws inside
 * prosemirror-transform, or it makes a document that no rule allows.
 */
function fits(state: EditorState, insert: (tr: Transaction) => Transaction): boolean {
  const valid = (doc: EditorState["doc"]) => {
    try { doc.check(); return true; } catch { return false; }
  };
  try {
    const next = insert(state.tr).doc;
    return valid(next) || !valid(state.doc);
  } catch {
    return false;
  }
}

/** `null` is the one context that makes ProseMirror itself throw. */
const NULL_CONTEXT = /(data-pm-slice=(["'])\d+ \d+(?: -\d+)?) null\2/g;

export const pasteGuardKey = new PluginKey("pasteGuard");

export function pasteGuardPlugin(starterOnly = false): Plugin {
  return new Plugin({
    key: pasteGuardKey,
    props: {
      transformPastedHTML: (html: string) => html.replace(NULL_CONTEXT, "$1 []$2"),
      // Runs for a paste and for a drop, after ProseMirror adds the context.
      // A drop of a drag that started in this editor passes `view.dragging.slice` itself. That content is stored
      // content, and not a web page, so it moves as it is. A paste parses a new slice. So the test is the object,
      // and not `view.dragging` alone: a cancelled drag of the block handle leaves it set, because the handle is
      // outside `view.dom`. No other plugin may have a `transformPasted`, or the object changes before this one
      // (`pasteGuard.test.ts`). A Studio screen (`starterOnly`) repairs nothing: its starter kit has no
      // table, and a node of its own keeps its values.
      transformPasted: (slice: Slice, view) =>
        starterOnly || view?.dragging?.slice === slice ? slice : new Slice(tidy(slice.content), slice.openStart, slice.openEnd),
      // A refused paste falls back to the plain text, or does nothing.
      handlePaste: (view, event, slice: Slice) => {
        if (fits(view.state, (tr) => tr.replaceSelection(slice))) return false;
        const plain = event?.clipboardData?.getData("text/plain");
        // `pasteText` comes back here with an empty event, so it cannot loop.
        if (plain) view.pasteText(plain);
        return true;
      },
      handleDrop: (view, event, slice: Slice) => {
        const at = view.posAtCoords({ left: event.clientX, top: event.clientY });
        return at ? !fits(view.state, (tr) => tr.replaceRange(at.pos, at.pos, slice)) : false;
      },
    },
  });
}

/**
 * The one extension that each editor of this app adds. Its priority is the
 * lowest, so each handler of a table, a link or an upload goes first, and this
 * one sees only the insert that ProseMirror itself would make.
 */
export const PasteGuard = Extension.create({
  name: "pasteGuard",
  priority: 1,
  addOptions() {
    return { starterOnly: false };
  },
  onBeforeCreate() {
    guardSchema(this.editor.schema, this.options.starterOnly);
  },
  addProseMirrorPlugins() {
    return [pasteGuardPlugin(this.options.starterOnly)];
  },
});
