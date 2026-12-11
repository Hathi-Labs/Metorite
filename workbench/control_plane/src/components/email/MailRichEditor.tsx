"use client";

/**
 * The rich editor of a chat email card (task 5909, PR 2).
 *
 * The member types in the formatted email itself, and bold reads as bold. The
 * state stays the Markdown string. `lib/mailRich.ts` holds the rules: this
 * editor opens only for a text that survives, and each edit writes back only
 * the blocks that changed. When an edit makes a text that does not survive
 * (`<`, `&`, a star in prose, a mark inside a word), the card hands the text
 * to the text box of PR 1 and loses no key.
 *
 * This file is loaded on demand (`import()` in `MailBodyField`), so Tiptap is
 * not in the chat bundle.
 */

import DOMPurify from "dompurify";
import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import type { Node as PMNode } from "@tiptap/pm/model";
import { useCallback, useEffect, useRef, useState } from "react";

import MailLinkField from "@/components/email/MailLinkField";
import Button from "@/components/ui/Button";
import { LINK_SCHEMES } from "@/lib/mailBody";
import {
  baseOf, canon, docOf, isBlank, mailExtensions, mailMarkdown, survives, textOf, writeBack, type Base,
} from "@/lib/mailRich";

export { survives };

/** What an edit tells the card besides the new text. */
export interface RichEdit {
  /** Where the changed blocks end in the new text. */
  caret: number;
  /** True when the new text does not survive: the card gives it to the text box. */
  leave: boolean;
}

/** The tags that a paste may bring in. The editor drops the rest. */
const PASTE_TAGS = ["p", "br", "strong", "b", "em", "i", "ul", "ol", "li", "a", "div", "span"];

/** The formatted mail, in the app's own type, as the preview of PR 1 draws it. */
const EDITOR_CLASS =
  "mail-rich min-w-0 break-words rounded-lg border border-transparent px-2.5 py-2 text-xs leading-relaxed " +
  "text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-text transition-[border-color] hover:border-border focus:border-primary/50 " +
  "[&_p]:my-0 [&_p+p]:mt-2 [&_ul]:my-1 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-1 [&_ol]:list-decimal [&_ol]:pl-5 " +
  "[&_li]:my-0.5 [&_a]:text-primary [&_a]:underline [&_a]:cursor-pointer";

/** The nodes of the document that hold text. A new empty line has no Markdown yet. */
function keptNodes(editor: Editor): PMNode[] {
  const out: PMNode[] = [];
  editor.state.doc.forEach((n) => {
    if (!isBlank(n.toJSON())) out.push(n);
  });
  return out;
}

/** The node of the text that holds the cursor, and the offset of the cursor in it. */
function cursorAt(editor: Editor): { index: number; offset: number } | undefined {
  const head = editor.state.selection.head;
  let at: { index: number; offset: number } | undefined;
  let kept = 0;
  editor.state.doc.forEach((n, start) => {
    if (isBlank(n.toJSON())) return;
    if (head >= start && head <= start + n.nodeSize) at = { index: kept, offset: head - start - 1 };
    kept += 1;
  });
  return at;
}

/** Opens a link in a new tab, with a safe rel, for the allowed schemes only. */
function openApart(href: string) {
  if (LINK_SCHEMES.test(href)) window.open(href, "_blank", "noopener,noreferrer");
}

const keep = (e: React.MouseEvent) => e.preventDefault();

export default function MailRichEditor({
  value,
  onChange,
  disabled,
  maxLength,
  label,
  active,
  holdHeight,
}: {
  value: string;
  onChange: (text: string, edit: RichEdit) => void;
  disabled?: boolean;
  maxLength: number;
  /** The name of the text box ("Email text", "Reply text"). */
  label: string;
  /** True while the focus is in the field: the toolbar shows. */
  active: boolean;
  /** The height of the view that this editor replaces, kept until the editor draws. */
  holdHeight?: number;
}) {
  const base = useRef<Base | null>(null);
  const lastText = useRef(value);
  const wasFocused = useRef(false);
  const wrap = useRef<HTMLDivElement>(null);
  const [link, setLink] = useState<{ from: number; to: number } | null>(null);
  // While the link field is open, the editor loses the focus and the saved
  // range must not move, so no reset of the document runs then (Safari gives
  // no relatedTarget for a press on a button).
  const linkOpen = useRef(false);
  // Where the cursor was after the last key that the card took.
  const lastSel = useRef<{ from: number; to: number } | null>(null);
  const [tooLong, setTooLong] = useState(false);
  // The editor calls back later, so it reads the newest props from refs.
  const emit = useRef(onChange);
  const limit = useRef(maxLength);
  useEffect(() => {
    emit.current = onChange;
    limit.current = maxLength;
  });

  const editor = useEditor({
    extensions: mailExtensions(),
    content: mailMarkdown().parse(value),
    editable: !disabled,
    immediatelyRender: false,
    editorProps: {
      attributes: {
        role: "textbox",
        "aria-multiline": "true",
        "aria-label": label,
        "data-mail-rich": "",
        class: EDITOR_CLASS,
      },
      // A paste goes through the tag allow list, as the preview does.
      transformPastedHTML: (html) =>
        DOMPurify.sanitize(html, {
          ALLOWED_TAGS: PASTE_TAGS,
          ALLOWED_ATTR: ["href"],
          ALLOWED_URI_REGEXP: LINK_SCHEMES,
        }),
      handleDOMEvents: {
        mousedown: (view) => {
          wasFocused.current = view.hasFocus();
          return false;
        },
        // A click on a link while reading opens the link. With the focus in
        // the text, a click puts the cursor there, as in any text. A link of a
        // text under edit opens with Ctrl or Cmd.
        click: (_view, ev) => {
          const a = (ev.target as HTMLElement).closest?.("a");
          if (!a) return false;
          const m = ev as MouseEvent;
          if (wasFocused.current && !m.ctrlKey && !m.metaKey) return false;
          ev.preventDefault();
          openApart(a.getAttribute("href") ?? "");
          return true;
        },
      },
      // Ctrl or Cmd with Enter opens the link under the cursor, for a keyboard.
      handleKeyDown: (view, ev) => {
        if (ev.key !== "Enter" || !(ev.ctrlKey || ev.metaKey)) return false;
        const href = ed.current?.getAttributes("link").href;
        if (!href) return false;
        ev.preventDefault();
        openApart(String(href));
        return true;
      },
    },
    onCreate: ({ editor: e }) => {
      base.current = baseOf(value, keptNodes(e));
      lastText.current = value;
    },
    onUpdate: ({ editor: e }) => {
      const b = base.current;
      if (!b) return;
      const next = keptNodes(e);
      const w = writeBack(b, next, cursorAt(e));
      if (!w.raw && w.text === textOf(b)) {
        // Only a new empty line changed. It has no Markdown yet.
        base.current = { ...b, nodes: next };
        return;
      }
      if (w.text.length > limit.current && w.text.length > textOf(b).length) {
        // The text limit holds: the key that would pass it does not count.
        // Read the place first: `setContent` is a transaction too, and it
        // writes the place after the key over it.
        const was = lastSel.current;
        e.commands.setContent(mailMarkdown().parse(textOf(b)), { emitUpdate: false });
        if (was) {
          const max = e.state.doc.content.size;
          e.commands.setTextSelection({ from: Math.min(was.from, max), to: Math.min(was.to, max) });
        }
        setTooLong(true);
        return;
      }
      setTooLong(false);
      // What the member sees must be what the converter draws. A text that
      // does not survive, or that reads another way, goes to the text box.
      const leave = w.raw || !survives(w.text) || canon(docOf(next)) !== canon(mailMarkdown().parse(w.text));
      base.current = w.base;
      lastText.current = w.text;
      emit.current(w.text, { caret: w.caret, leave });
    },
    // The empty lines of a finished edit go, so the editor shows the mail as sent.
    onBlur: ({ editor: e, event }) => {
      const to = (event as FocusEvent).relatedTarget as Node | null;
      const b = base.current;
      if (!b || linkOpen.current || (to && wrap.current?.contains(to))) return;
      const shown = mailMarkdown().parse(textOf(b));
      if (canon(e.getJSON()) !== canon(shown)) {
        e.commands.setContent(shown, { emitUpdate: false });
        base.current = baseOf(textOf(b), keptNodes(e));
      }
    },
  });
  const ed = useRef<Editor | null>(null);
  useEffect(() => {
    ed.current = editor;
  }, [editor]);

  // A text that the card changed (a redraft, a toolbar of the text box) goes in.
  useEffect(() => {
    if (!editor || value === lastText.current) return;
    lastText.current = value;
    editor.commands.setContent(mailMarkdown().parse(value), { emitUpdate: false });
    base.current = baseOf(value, keptNodes(editor));
  }, [value, editor]);

  // The cursor before an edit, so a key or a paste that does not fit leaves it in place.
  useEffect(() => {
    if (!editor) return;
    const keep = ({ transaction }: { transaction: { docChanged: boolean } }) => {
      if (transaction.docChanged) lastSel.current = { from: editor.state.selection.from, to: editor.state.selection.to };
    };
    editor.on("beforeTransaction", keep);
    return () => { editor.off("beforeTransaction", keep); };
  }, [editor]);

  useEffect(() => {
    editor?.setEditable(!disabled);
  }, [editor, disabled]);

  const st = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: !!e?.isActive("bold"),
      italic: !!e?.isActive("italic"),
      bullet: !!e?.isActive("bulletList"),
      ordered: !!e?.isActive("orderedList"),
      link: !!e?.isActive("link"),
      href: String(e?.getAttributes("link").href ?? ""),
    }),
  });

  const run = useCallback(
    (f: (c: ReturnType<Editor["chain"]>) => ReturnType<Editor["chain"]>) => {
      if (editor && !disabled) f(editor.chain().focus()).run();
    },
    [editor, disabled],
  );

  const addLink = (href: string): string | null => {
    if (!editor || !link) return null;
    if (link.from === link.to) return "Select the words of the link first.";
    linkOpen.current = false;
    editor.chain().focus().setTextSelection({ from: link.from, to: link.to }).setLink({ href }).run();
    setLink(null);
    return null;
  };
  const closeLink = () => {
    linkOpen.current = false;
    setLink(null);
    editor?.commands.focus();
  };

  const off = disabled || link !== null;
  return (
    // The held height covers the place of the toolbar too, so the card does not
    // grow for a moment while the editor loads.
    <div ref={wrap} className="space-y-1.5" style={{ minHeight: editor ? undefined : holdHeight }}>
      <EditorContent editor={editor} />
      {tooLong && (
        <p className="text-[11px] text-muted-foreground" role="status" data-mail-too-long="">
          This email can hold {maxLength.toLocaleString("en-US")} characters of text. The last key or paste did not fit.
        </p>
      )}
      {/* The toolbar shows while the text has the focus. Its place stays, so
          the card does not move under the next click, and a press on it keeps
          the focus in the text. */}
      <div
        className={`flex flex-wrap items-center gap-0.5 ${active ? "" : "invisible"}`}
        role="toolbar"
        aria-label="Format the text"
        data-mail-rich-toolbar=""
      >
        <Button variant="ghost" size="icon-xs" icon="Bold" aria-label="Bold" title="Bold" selected={st?.bold} disabled={off}
          onMouseDown={keep} onClick={() => run((c) => c.toggleBold())} />
        <Button variant="ghost" size="icon-xs" icon="Italic" aria-label="Italic" title="Italic" selected={st?.italic} disabled={off}
          onMouseDown={keep} onClick={() => run((c) => c.toggleItalic())} />
        <Button variant="ghost" size="icon-xs" icon="List" aria-label="Bulleted list" title="Bulleted list" selected={st?.bullet} disabled={off}
          onMouseDown={keep} onClick={() => run((c) => c.toggleBulletList())} />
        <Button variant="ghost" size="icon-xs" icon="ListOrdered" aria-label="Numbered list" title="Numbered list" selected={st?.ordered} disabled={off}
          onMouseDown={keep} onClick={() => run((c) => c.toggleOrderedList())} />
        <Button
          variant="ghost" size="icon-xs" icon="Link2" disabled={off} selected={st?.link}
          aria-label={st?.link ? "Remove link" : "Link"} title={st?.link ? "Remove link" : "Link"}
          onMouseDown={keep}
          onClick={() => {
            if (!editor) return;
            if (st?.link) run((c) => c.extendMarkRange("link").unsetLink());
            else {
              linkOpen.current = true;
              setLink({ from: editor.state.selection.from, to: editor.state.selection.to });
            }
          }}
        />
        {st?.link && (
          <Button variant="ghost" size="icon-xs" icon="ExternalLink" aria-label="Open link" title="Open link (Ctrl+Enter)" disabled={off}
            onMouseDown={keep} onClick={() => openApart(st.href)} />
        )}
      </div>
      {link && <MailLinkField onAdd={addLink} onCancel={closeLink} />}
    </div>
  );
}
