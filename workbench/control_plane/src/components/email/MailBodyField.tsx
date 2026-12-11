"use client";

/**
 * The body of a chat email card (task 5536, task 5909).
 *
 * Task 5909 (owner 2026-12-10): the email is on the card ONCE. The member
 * clicks the words and types, and each key is the edit. There is no "Edit
 * text" button and no second copy.
 *
 * - A text with no Markdown mark, and each held card, is one text box in the
 *   app's own type. It grows with its text, and a hover shows a soft border.
 * - A text with marks shows the formatted mail (`POST /email/markdown/preview`).
 *   A click, a tap or Tab on it opens the text box in its place, with a small
 *   toolbar, and the preview comes back when the focus leaves. It never shows
 *   both.
 * - PR 2 of task 5909: a formatted text that SURVIVES (`lib/mailRich.ts`:
 *   parse and write give the source back, and the converter draws it as the
 *   editor does) opens in a rich editor. The member types in the formatted
 *   mail, and a click on a word puts the cursor there. A text that does not
 *   survive (`__init__`, `<`, `&`, a star in prose) takes the path above. The
 *   editor is loaded on demand, so the chat bundle has no Tiptap.
 *
 * The body stays Markdown, the format of the card's answer and of the send
 * (`body_markdown`). The toolbar adds marks to the text (`lib/mailBody.ts`),
 * and an edit never parses and writes the whole body again, so it changes
 * only what the member changed.
 */

import DOMPurify from "dompurify";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import MailLinkField from "@/components/email/MailLinkField";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import {
  LINK_SCHEMES,
  PREVIEW_TAGS,
  STYLE_THAT_LOADS,
  hasMailMarks,
  insertLink,
  toggleInline,
  toggleList,
  shownFor,
  type BodyEdit,
  type PreviewOf,
} from "@/lib/mailBody";

/** The rich editor, loaded on demand (`MailRichEditor.tsx` holds Tiptap). */
type RichModule = typeof import("./MailRichEditor");

/** The two parts of the mail, as the gateway answers them. */
export interface MailPreview {
  text: string;
  html: string | null;
}

/** The wait after the last key before the preview asks again. */
const PREVIEW_WAIT_MS = 250;

/** The preview of `body` from the gateway's converter. */
export async function fetchMailPreview(body: string, held: boolean): Promise<MailPreview> {
  const res = await fetch("/api/email/markdown/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ body, held }),
  });
  if (!res.ok) throw new Error(`preview ${res.status}`);
  const out = (await res.json()) as Partial<MailPreview>;
  return {
    text: typeof out.text === "string" ? out.text : body,
    html: typeof out.html === "string" ? out.html : null,
  };
}

/**
 * The HTML of the preview, through DOMPurify with the converter's own tags.
 * The gateway sanitized it already (`clean_signature_html`). This is the
 * second gate, in the browser. A style that loads anything drops every style.
 */
export function previewHtml(html: string): string {
  if (typeof window === "undefined") return "";
  const config = {
    ALLOWED_TAGS: PREVIEW_TAGS,
    ALLOWED_ATTR: ["href", "style"],
    ALLOWED_URI_REGEXP: LINK_SCHEMES,
  };
  const clean = DOMPurify.sanitize(html, config);
  return STYLE_THAT_LOADS.test(clean)
    ? DOMPurify.sanitize(html, { ...config, ALLOWED_ATTR: ["href"] })
    : clean;
}

/** The preview of `body`, asked again a short time after each edit. */
function useMailPreview(
  body: string, held: boolean, enabled: boolean,
): { preview: PreviewOf | null; failed: boolean } {
  const [preview, setPreview] = useState<PreviewOf | null>(null);
  const [failed, setFailed] = useState(false);
  const asked = useRef(false);
  useEffect(() => {
    // A text with no mark has no preview to ask for.
    if (!enabled) return;
    let live = true;
    // The first ask goes at once. Each later ask waits for a pause in typing.
    const wait = asked.current ? PREVIEW_WAIT_MS : 0;
    asked.current = true;
    const timer = setTimeout(() => {
      fetchMailPreview(body, held)
        .then((p) => {
          if (!live) return;
          setPreview({ body, ...p });
          setFailed(false);
        })
        .catch(() => {
          if (live) setFailed(true);
        });
    }, wait);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [body, held, enabled]);
  return { preview, failed };
}

/**
 * A click on a link of the preview opens it in a new tab, so the chat and
 * its waiting card stay where they are.
 */
function openLinkApart(e: React.MouseEvent<HTMLElement>) {
  const a = (e.target as HTMLElement).closest("a");
  if (!a) return;
  e.preventDefault();
  const href = a.getAttribute("href") ?? "";
  if (LINK_SCHEMES.test(href)) window.open(href, "_blank", "noopener,noreferrer");
}

/** The look of the preview: the tags of the converter, in the app's type. */
const PREVIEW_CLASS =
  "min-w-0 break-words text-xs leading-relaxed text-foreground " +
  "[&_p]:my-0 [&_p+p]:mt-2 [&_ul]:my-1 [&_ul]:list-disc [&_ul]:pl-5 " +
  "[&_ol]:my-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-0.5 " +
  "[&_h1]:text-sm [&_h1]:font-semibold [&_h2]:text-sm [&_h2]:font-semibold " +
  "[&_h3]:text-xs [&_h3]:font-semibold [&_a]:text-primary [&_a]:underline " +
  "[&_table]:my-1 [&_th]:text-left";

export default function MailBodyField({
  value,
  onChange,
  disabled,
  maxLength,
  held,
  label,
}: {
  value: string;
  onChange: (body: string) => void;
  disabled?: boolean;
  maxLength: number;
  /** True for a held card: the send has no HTML, so the preview has none. */
  held: boolean;
  /** The name of the text box ("Email text", "Reply text"). */
  label: string;
}) {
  // Task 5909: a text with no mark, a held card and an empty body are the
  // text box itself. A text with marks shows its preview until it has focus,
  // or the rich editor when the text survives (`lib/mailRich.ts`).
  const marks = hasMailMarks(value);
  const [focusIn, setFocusIn] = useState<null | "box" | "rich">(null);
  const [rich, setRich] = useState<RichModule | null>(null);
  useEffect(() => {
    if (held || disabled || rich || (!marks && focusIn !== "box")) return;
    let live = true;
    void import("./MailRichEditor").then((m) => { if (live) setRich(m); });
    return () => { live = false; };
  }, [held, disabled, rich, marks, focusIn]);
  const richOK = useMemo(() => !held && !disabled && rich !== null && rich.survives(value), [held, disabled, rich, value]);
  // The editor takes the text unless the member types in the text box. It also
  // stays while the member removes the last mark, so the cursor does not move.
  // The height of the view that the editor replaces, so the card does not jump.
  const view = useRef<HTMLDivElement>(null);
  const [viewHeight, setViewHeight] = useState<number | undefined>(undefined);
  useLayoutEffect(() => {
    const h = view.current?.offsetHeight;
    if (h && h !== viewHeight) setViewHeight(h);
  });
  const useRich = richOK && focusIn !== "box" && (marks || focusIn === "rich");
  const plain = held || (!marks && !useRich);
  const box = useRef<HTMLTextAreaElement>(null);
  const pending = useRef<BodyEdit | null>(null);
  const focusBox = useRef(false);
  const { preview, failed } = useMailPreview(value, held, !plain && !useRich);

  // The link field keeps the field open while it has focus.
  const [link, setLink] = useState<{ start: number; end: number } | null>(null);
  const showBox = !useRich && (plain || focusIn !== null || link !== null || !value.trim());

  // The box is as tall as its text, so no line hides under an inner scroll.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + 2}px`;
    // A click on the preview puts the cursor in the box that replaces it.
    if (focusBox.current) {
      focusBox.current = false;
      el.focus();
    }
    // After a toolbar edit, the selection goes where the edit left it.
    const p = pending.current;
    if (p) {
      pending.current = null;
      el.focus();
      el.setSelectionRange(p.start, p.end);
    }
  }, [value, showBox]);

  const apply = useCallback(
    (edit: (text: string, s: number, e: number) => BodyEdit | null) => {
      const el = box.current;
      if (!el || disabled) return;
      const out = edit(value, el.selectionStart, el.selectionEnd);
      if (!out || out.text.length > maxLength) return;
      pending.current = out;
      onChange(out.text);
    },
    [value, onChange, disabled, maxLength],
  );

  // The Link button opens a field in the card, never a browser dialog. The
  // selection of the text box is kept for the link.
  const openLink = () => {
    const el = box.current;
    if (!el || disabled) return;
    setLink({ start: el.selectionStart, end: el.selectionEnd });
  };
  // Escape, Cancel and Add link give focus back to the text box, with the
  // kept selection, so a keyboard member goes on where they were (review P2-c).
  const closeLink = () => {
    const kept = link;
    setLink(null);
    requestAnimationFrame(() => {
      const el = box.current;
      if (!el) return;
      el.focus();
      if (kept) el.setSelectionRange(kept.start, kept.end);
    });
  };
  const addLink = (href: string): string | null => {
    if (!link) return null;
    const out = insertLink(value, link.start, link.end, href);
    if (out.text.length > maxLength) return "The link does not fit in the text limit of this email.";
    pending.current = out;
    onChange(out.text);
    setLink(null);
    return null;
  };

  // The rich editor wrote an edit. A text that does not survive goes to the
  // text box at once, with the cursor where the edit ended, so no key is lost.
  const onRichEdit = (text: string, edit: { caret: number; leave: boolean }) => {
    if (edit.leave || !rich?.survives(text)) {
      pending.current = { text, start: edit.caret, end: edit.caret };
      setFocusIn("box");
    }
    onChange(text);
  };

  // A click, a tap or Tab on the preview opens the box in its place.
  const onLink = (t: EventTarget | null) => t instanceof Element && t.closest("a") !== null;
  const openBox = () => {
    if (disabled) return;
    focusBox.current = true;
    setFocusIn("box");
  };

  const state = shownFor(value, preview, failed);
  const asText = (text: string, kind: string) => (
    <p className="min-w-0 whitespace-pre-wrap break-words text-xs leading-relaxed text-foreground" data-mail-preview={kind}>
      {text}
    </p>
  );
  let shown: React.ReactNode;
  if (state.kind === "as-written" || state.kind === "loading") shown = asText(value, state.kind);
  else if (state.kind === "html" && preview?.html)
    shown = (
      <div
        className={PREVIEW_CLASS}
        data-mail-preview="html"
        dangerouslySetInnerHTML={{ __html: previewHtml(preview.html) }}
      />
    );
  else shown = asText(preview?.text ?? value, "text");
  const stale = (state.kind === "html" || state.kind === "text") && state.stale;

  return (
    <div
      className="space-y-1.5"
      data-mail-body=""
      data-max-length={maxLength}
      data-mail-held={held ? "" : undefined}
      // A link of the preview takes the focus on a mouse press. That focus
      // must not open the box, or the preview unmounts before the click
      // reaches the link (verify of #4235).
      onFocus={(e) => {
        const t = e.target as HTMLElement;
        if (onLink(t)) return;
        if (t.closest("[data-mail-rich]")) setFocusIn("rich");
        else if (t.tagName === "TEXTAREA") setFocusIn("box");
        else setFocusIn((was) => was ?? "box");
      }}
      onBlur={(e) => {
        // The focus left the whole field: the formatted view comes back.
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocusIn(null);
      }}
    >
      {useRich && rich ? (
        <rich.default
          value={value}
          onChange={onRichEdit}
          disabled={disabled}
          maxLength={maxLength}
          label={label}
          active={focusIn !== null}
          holdHeight={viewHeight}
        />
      ) : showBox ? (
        <Textarea
          ref={box}
          aria-label={label}
          rows={plain ? 1 : 4}
          value={value}
          maxLength={maxLength}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          // The link field keeps the selection by its offsets, so the text
          // must not change while it is open (review P2-b).
          readOnly={link !== null}
          data-mail-text=""
          className="w-full resize-none! overflow-hidden px-2.5 py-2 text-xs leading-relaxed cursor-text border-transparent! hover:border-border! focus:border-primary/50!"
        />
      ) : (
        // The formatted mail, in the place of the text box. It is the text
        // box for a keyboard and a screen reader, and a click on a link
        // still opens the link.
        <div
          ref={view}
          role="textbox"
          aria-label={label}
          aria-multiline="true"
          aria-readonly={disabled ? "true" : undefined}
          tabIndex={disabled ? -1 : 0}
          className={`cursor-text rounded-lg border border-transparent px-2.5 py-2 transition-[opacity,border-color] hover:border-border ${stale ? "opacity-60" : ""}`}
          aria-busy={stale || state.kind === "loading"}
          data-mail-shown={state.kind}
          onClick={(e) => {
            if ((e.target as HTMLElement).closest("a")) openLinkApart(e);
            else openBox();
          }}
          onFocus={(e) => { if (!onLink(e.target)) openBox(); }}
        >
          {shown}
        </div>
      )}
      {!useRich && showBox && !held && (
        // A held card sends plain text, so it has no toolbar. The toolbar
        // never comes and goes with the focus, so the card does not move
        // under the next click.
        <div className="flex flex-wrap items-center gap-0.5" role="toolbar" aria-label="Format the text">
          <Button variant="ghost" size="icon-xs" icon="Bold" aria-label="Bold" title="Bold" disabled={disabled || link !== null}
            onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleInline(t, s, e, "bold"))} />
          <Button variant="ghost" size="icon-xs" icon="Italic" aria-label="Italic" title="Italic" disabled={disabled || link !== null}
            onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleInline(t, s, e, "italic"))} />
          <Button variant="ghost" size="icon-xs" icon="List" aria-label="Bulleted list" title="Bulleted list" disabled={disabled || link !== null}
            onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleList(t, s, e, "bullet"))} />
          <Button variant="ghost" size="icon-xs" icon="ListOrdered" aria-label="Numbered list" title="Numbered list" disabled={disabled || link !== null}
            onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleList(t, s, e, "number"))} />
          <Button variant="ghost" size="icon-xs" icon="Link2" aria-label="Link" title="Link" disabled={disabled || link !== null}
            onMouseDown={(e) => e.preventDefault()} onClick={openLink} />
        </div>
      )}
      {link && <MailLinkField onAdd={addLink} onCancel={closeLink} />}
      {held && <p className="text-[10px] text-muted-foreground">The email goes as plain text.</p>}
      {!useRich && !showBox && stale && (
        <p className="text-[10px] text-muted-foreground" data-mail-preview-stale="">
          Updating the formatted view…
        </p>
      )}
      {!useRich && !showBox && state.kind === "as-written" && (
        <p className="text-[10px] text-muted-foreground" data-mail-preview-failed="" role="status">
          The formatted view did not load. The text shows as you wrote it.
        </p>
      )}
    </div>
  );
}
