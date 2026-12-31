/**
 * The rich editing of a chat email card (task 5909, PR 2).
 *
 * The body stays Markdown (`body_markdown`), and the gateway's converter
 * (`markdown_mail.mail_bodies`) decides what the recipient gets. A browser
 * parser reads Markdown by other rules: it reads `__init__` as bold, and it
 * writes `<` as `&lt;`. So the card opens the rich editor only for a text that
 * SURVIVES (`survives`): parse and write give the source back, and the document
 * holds only what the converter draws the same way. Each other text keeps the
 * text box of PR 1.
 *
 * An edit changes only what the member changed (`writeBack`). The source is
 * split in blocks, and only the blocks that changed get new text. Each other
 * block keeps its source bytes. The card never writes the whole body again.
 *
 * Pure, with no React and no DOM. `mailRich.test.ts` is the fence, and
 * `tests/unit/test_email_rich_parity.py` runs the same cases through the real
 * Python converter.
 */

import type { JSONContent } from "@tiptap/core";
import Link from "@tiptap/extension-link";
import { ListItem } from "@tiptap/extension-list";
import { MarkdownManager } from "@tiptap/markdown";
import type { Node as PMNode } from "@tiptap/pm/model";
import StarterKit from "@tiptap/starter-kit";

import { PasteGuard } from "@/lib/editor/pasteGuard";
import { LINK_SCHEMES } from "@/lib/mailBody";

/**
 * The extensions of the mail editor: paragraphs, bold, italic, links and two
 * kinds of list. Nothing else, so a heading, a quote, a hard break and a
 * table have no node, and the text that holds one does not survive.
 */
export function mailExtensions() {
  return [
    StarterKit.configure({
      heading: false,
      blockquote: false,
      codeBlock: false,
      code: false,
      horizontalRule: false,
      strike: false,
      underline: false,
      hardBreak: false,
      link: false,
      listItem: false,
      trailingNode: false,
    }),
    // Tab moves the focus. A list item never nests, so no item can leave the text.
    ListItem.extend({
      addKeyboardShortcuts() {
        const keys = { ...(this.parent?.() ?? {}) };
        delete keys.Tab;
        delete keys["Shift-Tab"];
        return keys;
      },
    }),
    Link.configure({
      openOnClick: false,
      autolink: false,
      isAllowedUri: (url: string) => LINK_SCHEMES.test(url),
      HTMLAttributes: { target: "_blank", rel: "noopener noreferrer nofollow" },
    }),
    PasteGuard,
  ];
}

let shared: MarkdownManager | null = null;

/** The one Markdown manager of the mail editor, made on first use. */
export function mailMarkdown(): MarkdownManager {
  if (!shared) shared = new MarkdownManager({ extensions: mailExtensions() });
  return shared;
}

// ── What survives ───────────────────────────────────────────────────────────

/**
 * A character that the browser parser and the converter read by other rules:
 * the marks (`*`, `_`, `` ` ``, `~`), a link bracket, a backslash, `<` and
 * `&`. The writer escapes some of them (`&lt;`, `\*`), and the converter keeps
 * the escape as typed, so the recipient would not get what the member saw.
 */
const SPECIAL = /[*_<&\\`~[\]]/;

/** The address of a link as the converter compares it with its words. */
function addressKey(value: string): string {
  let v = value.trim().toLowerCase();
  try {
    v = decodeURIComponent(v);
  } catch {
    /* the converter reads each percent escape it can */
  }
  v = v.replace(/^(?:https?:\/\/|mailto:|tel:)/, "");
  if (v.startsWith("www.")) v = v.slice(4);
  return v.replace(/\/+$/, "");
}

const LIST_LINE = /^\s*(?:[-+*]|\d+[.)])(?:\s|$)/;

/** A line with a space, a tab or a no-break space at an end. */
const PADDED = /^\s|\s$/;

/** A control or a line separator (U+2028): the converter ends a line at some
 *  of them, and it drops each mark of text direction (U+202E). */
const UNSEEN = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u2028\u2029\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/;

const ALNUM = /[\p{L}\p{N}]/u;

type Run = { text: string; bold: boolean; italic: boolean; href: string | null };

/** The text nodes of an inline list as runs, or null when one is not mail. */
function runsOf(content: JSONContent[]): Run[] | null {
  const out: Run[] = [];
  for (const t of content) {
    if (t.type !== "text" || typeof t.text !== "string" || !t.text) return null;
    let bold = false;
    let italic = false;
    let href: string | null = null;
    for (const m of t.marks ?? []) {
      if (m.type === "bold") bold = true;
      else if (m.type === "italic") italic = true;
      else if (m.type === "link") {
        const a = String(m.attrs?.href ?? "");
        if (!LINK_SCHEMES.test(a) || /[\s()<>]/.test(a) || SPECIAL.test(a)) return null;
        href = a;
      } else return null;
    }
    out.push({ text: t.text, bold, italic, href });
  }
  return out;
}

/** True when a paragraph reads the same in the editor and in the converter. */
function inlineOk(content: JSONContent[]): boolean {
  const runs = runsOf(content);
  if (!runs || !runs.length) return false;
  if (runs.some((r) => SPECIAL.test(r.text))) return false;
  const flat = runs.map((r) => r.text).join("");
  // A line that starts like a list marker is a list for the converter, and an
  // item or a paragraph holds none (the real marker is not part of its text).
  if (flat.split("\n").some((l) => LIST_LINE.test(l))) return false;
  // The converter trims the space at each end of a line, and the editor shows it.
  if (flat.split("\n").some((l) => PADDED.test(l))) return false;
  // The converter draws a mark inside a word as typed, so a mark must sit at a
  // word edge. A link must have words that differ from its address.
  let at = 0;
  let i = 0;
  while (i < runs.length) {
    const r = runs[i];
    for (const kind of ["bold", "italic", "href"] as const) {
      if (!r[kind] || (i > 0 && runs[i - 1][kind] === r[kind])) continue;
      let j = i;
      let len = 0;
      while (j < runs.length && runs[j][kind] === r[kind]) len += runs[j++].text.length;
      if (ALNUM.test(flat[at - 1] ?? "") || ALNUM.test(flat[at + len] ?? "")) return false;
      if (kind === "href") {
        const words = flat.slice(at, at + len);
        if (!words.trim() || addressKey(words) === addressKey(r.href ?? "")) return false;
      }
    }
    at += r.text.length;
    i += 1;
  }
  return true;
}

/** True when one top-level node is a paragraph or a flat list of mail. */
export function blockOk(n: JSONContent): boolean {
  if (n.type === "paragraph") return inlineOk(n.content ?? []);
  if (n.type !== "bulletList" && n.type !== "orderedList") return false;
  const start = n.attrs?.start;
  if (n.type === "orderedList" && start != null && start !== 1) return false;
  // `a. x` is a lettered list for the editor, and plain words for the converter.
  const kind = n.attrs?.type;
  if (n.type === "orderedList" && kind != null && kind !== "1") return false;
  const items = n.content ?? [];
  return items.length > 0 && items.every((li) => {
    const p = li.content ?? [];
    return li.type === "listItem" && p.length === 1 && p[0].type === "paragraph" && inlineOk(p[0].content ?? []);
  });
}

/** True when each block of the document is mail that the converter draws the same. */
export function docOk(doc: JSONContent): boolean {
  return doc.type === "doc" && !!doc.content?.length && doc.content.every(blockOk);
}

/** The source as blocks, each with its own bytes. Blocks end at a blank line. */
export function splitBlocks(md: string): { blocks: string[]; tail: string } {
  const tail = /\n*$/.exec(md)?.[0] ?? "";
  const body = md.slice(0, md.length - tail.length);
  return { blocks: body ? body.split(/\n[ \t]*\n(?:[ \t]*\n)*/) : [], tail };
}

/**
 * True when the text opens in the rich editor: it parses, the document is
 * only mail that the converter draws the same, and writing it gives the
 * source back exactly. Only a trailing newline may differ. Each text that
 * fails is edited as PR 1 does.
 */
export function survives(md: string): boolean {
  if (!md.trim() || UNSEEN.test(md) || md.split("\n").some((l) => PADDED.test(l))) return false;
  try {
    const m = mailMarkdown();
    const doc = m.parse(md);
    if (!docOk(doc)) return false;
    if (m.serialize(doc) !== md.replace(/\n$/, "")) return false;
    return splitBlocks(md).blocks.length === doc.content?.length;
  } catch {
    return false;
  }
}

// ── The same text as the member sees it ─────────────────────────────────────

/** A document as its runs, so two documents compare by what they show. */
export function canon(doc: JSONContent): string {
  const inline = (content: JSONContent[] | undefined) => {
    const out: Run[] = [];
    for (const t of content ?? []) {
      const marks = t.marks ?? [];
      const run: Run = {
        text: t.text ?? "",
        bold: marks.some((m) => m.type === "bold"),
        italic: marks.some((m) => m.type === "italic"),
        href: String(marks.find((m) => m.type === "link")?.attrs?.href ?? "") || null,
      };
      const last = out[out.length - 1];
      if (last && last.bold === run.bold && last.italic === run.italic && last.href === run.href) last.text += run.text;
      else out.push(run);
    }
    return out;
  };
  return JSON.stringify((doc.content ?? []).map((n) =>
    n.type === "paragraph"
      ? { p: inline(n.content) }
      : { list: n.type, items: (n.content ?? []).map((li) => inline(li.content?.[0]?.content)) }));
}

// ── Writing an edit back ────────────────────────────────────────────────────

/** The source as it was at the last write: its blocks and the document nodes. */
export interface Base {
  nodes: PMNode[];
  blocks: string[];
  tail: string;
}

/** The base of a text that survives, with the nodes of its document. */
export function baseOf(md: string, nodes: PMNode[]): Base {
  const { blocks, tail } = splitBlocks(md);
  return { nodes, blocks, tail };
}

/** The text of a base. Its blocks end at a blank line, as the writer ends them. */
export function textOf(b: Base): string {
  return b.blocks.join("\n\n") + b.tail;
}

/** True when a node, or any node under it, holds text. */
function hasText(n: JSONContent): boolean {
  return !!n.text || (n.content ?? []).some(hasText);
}

/** True when a node has no text: an empty paragraph, or a list of empty items. */
export function isBlank(n: JSONContent): boolean {
  return !hasText(n);
}

/** A node less its empty items. A new empty line has no Markdown yet. */
function withoutBlank(n: JSONContent): JSONContent {
  if (n.type === "paragraph") return n;
  return { ...n, content: (n.content ?? []).filter(hasText) };
}

/** The runs of an inline list as Markdown typed by hand, with no escape. */
function inlineText(content: JSONContent[] | undefined): string {
  return (content ?? []).map((t) => {
    let s = t.text ?? "";
    const marks = t.marks ?? [];
    const link = marks.find((m) => m.type === "link");
    if (marks.some((m) => m.type === "italic")) s = `*${s}*`;
    if (marks.some((m) => m.type === "bold")) s = `**${s}**`;
    return link ? `[${s}](${String(link.attrs?.href ?? "")})` : s;
  }).join("");
}

/**
 * The Markdown of one node as typed, with no escape. Used for a text that does
 * not survive. It writes EVERY text of the node, whatever its shape: nested
 * lists, items with several paragraphs and any other node. Nothing is dropped.
 */
function plainText(n: JSONContent): string {
  if (n.type === "text") return inlineText([n]);
  if (n.type === "paragraph") return inlineText(n.content);
  if (n.type === "bulletList" || n.type === "orderedList") {
    const ordered = n.type === "orderedList";
    const first = Number(n.attrs?.start ?? 1) || 1;
    return (n.content ?? []).map((li, i) => {
      const marker = ordered ? `${first + i}. ` : "- ";
      const pad = " ".repeat(marker.length);
      const parts = (li.content ?? []).map(plainText).filter((x) => x !== "");
      const [head = "", ...rest] = parts;
      return marker + [head, ...rest.map((r) => r.split("\n").map((l) => pad + l).join("\n"))].join("\n");
    }).join("\n");
  }
  // Any other node: its children, one block each. A node with no child is its text.
  return (n.content ?? []).map(plainText).filter((x) => x !== "").join("\n\n");
}

/** The Markdown of one node: the writer of the editor, or as typed when the node is not mail. */
function nodeText(n: JSONContent): { text: string; raw: boolean } {
  const clean = withoutBlank(n);
  if (blockOk(clean)) {
    return { text: mailMarkdown().serialize({ type: "doc", content: [clean] }), raw: false };
  }
  return { text: plainText(clean), raw: true };
}

/** What `writeBack` answers. */
export interface Written {
  text: string;
  base: Base;
  /** True when a changed node is not mail: its text is as typed. */
  raw: boolean;
  /** The offset in `text` where the changed blocks end. */
  caret: number;
}

/**
 * The text after an edit. `next` holds the nodes of the editor now, less the
 * blank ones. The nodes that the edit did not change keep their blocks, byte
 * for byte. The changed nodes (from the first one that differs to the last)
 * give new blocks. Nothing else is written. `at` is the cursor: the node that
 * holds it, and its offset in that node. The caret of the answer is the cursor
 * in the new text, so a text box that takes the text puts the cursor there.
 */
export function writeBack(base: Base, next: PMNode[], at?: { index: number; offset: number }): Written {
  const old = base.nodes;
  let p = 0;
  while (p < old.length && p < next.length && old[p].eq(next[p])) p++;
  let s = 0;
  while (s < old.length - p && s < next.length - p && old[old.length - 1 - s].eq(next[next.length - 1 - s])) s++;
  const dropped = old.length - p - s;
  const added = next.slice(p, next.length - s);
  let raw = false;
  const fresh = added.map((n) => {
    const w = nodeText(n.toJSON() as JSONContent);
    raw ||= w.raw;
    return w.text;
  });
  const blocks = [...base.blocks.slice(0, p), ...fresh, ...base.blocks.slice(p + dropped)];
  const out: Base = { nodes: next, blocks, tail: base.tail };
  const head = base.blocks.slice(0, p).map((b) => b.length + 2).reduce((a, b) => a + b, 0);
  let caret = blocks.length ? head + fresh.join("\n\n").length : 0;
  if (at && at.index >= p && at.index < next.length - s) {
    // The cursor sits in a changed node: the text of that node up to the cursor.
    const start = blocks.slice(0, at.index).map((b) => b.length + 2).reduce((a, b) => a + b, 0);
    const upTo = plainText(withoutBlank(next[at.index].cut(0, at.offset).toJSON() as JSONContent)).length;
    caret = start + Math.min(upTo, blocks[at.index].length);
  }
  return { text: textOf(out), base: out, raw, caret };
}

/** The document of the nodes now in the editor, less the blank ones. */
export function docOf(nodes: PMNode[]): JSONContent {
  return { type: "doc", content: nodes.map((n) => withoutBlank(n.toJSON() as JSONContent)) };
}
